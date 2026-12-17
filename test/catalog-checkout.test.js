const test = require("node:test");
const assert = require("node:assert/strict");
const { randomUUID, createHmac } = require("node:crypto");
const { once } = require("node:events");
const mongoose = require("mongoose");
const Listing = require("../models/listing");
const Order = require("../models/order");
const { ensureCatalog } = require("../init/catalog");

test("Seed, Python search, current prices and Razorpay checkout", async t => {
  const database = "hirvagaar_test_" + randomUUID();
  const port = Number(process.env.HIRVAGAAR_TEST_PORT || 27017);
  await mongoose.connect("mongodb://127.0.0.1:" + port + "/" + database);
  const server = require("../app").listen(0, "127.0.0.1");
  t.after(async () => {
    server.close();
    if (mongoose.connection.name === database) await mongoose.connection.dropDatabase();
    await mongoose.disconnect();
  });
  await once(server, "listening");
  const base = "http://127.0.0.1:" + server.address().port;
  await ensureCatalog();
  const plant = await Listing.findOne({ name: "Mango Tree" });
  plant.price = 250;
  await plant.save();
  await ensureCatalog();
  assert.equal((await Listing.findById(plant.id)).price, 250);
  const hits = await fetch(base + "/ai-model-search?q=mango");
  assert.match(await hits.text(), /Shop Mango Tree · ₹250/);
  const post = (path, body) => fetch(base + path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const item = { id: plant.id, quantity: 2, price: 250, fulfillment: "pickup" };
  const data = { items: [item], paymentMethod: "online", guestName: "Guest", guestPhone: "1234567890" };
  const secret = process.env.HIRVAGAAR_RAZORPAY_KEY_SECRET = randomUUID();
  delete process.env.HIRVAGAAR_RAZORPAY_KEY_ID;
  assert.equal((await post("/orders", data)).status, 503);
  process.env.HIRVAGAAR_RAZORPAY_KEY_ID = "rzp_test_example";
  const original = global.fetch;
  t.mock.method(global, "fetch", (url, options) => {
    if (url instanceof URL) return Response.json({ features: [{ properties: { name: "Pune", countrycode: "IN" }, geometry: { coordinates: [73.85, 18.52] } }] });
    if (url.startsWith(base + "/")) return original(url, options);
    if (url === "https://api.razorpay.com/v1/orders") {
      const request = JSON.parse(options.body);
      assert.equal(request.amount, 50000);
      assert.equal(request.currency, "INR");
      return Response.json({ ...request, id: "order_test" });
    }
    assert.equal(url, "https://api.razorpay.com/v1/payments/pay_test");
    return Response.json({ id: "pay_test", order_id: "order_test", status: "captured", amount: 50000, currency: "INR" });
  });
  assert.equal((await post("/orders", { ...data, items: [{ ...item, price: 1 }] })).status, 409);
  const result = await post("/orders", data);
  assert.equal(result.status, 201);
  const order = await result.json();
  assert.equal(order.total, 500);
  assert.equal(JSON.stringify(order).includes(secret), false);
  const read = () => Order.findOne({ reference: order.reference });
  assert.equal((await read()).status, "pending");
  const verify = razorpaySignature => post("/orders/razorpay/verify", {
    razorpayOrderId: order.razorpayOrderId, razorpayPaymentId: "pay_test", razorpaySignature,
  });
  assert.equal((await verify("invalid")).status, 400);
  const signature = createHmac("sha256", secret).update("order_test|pay_test").digest("hex");
  assert.equal((await verify(signature)).status, 200);
  assert.equal((await read()).status, "placed");
  for (const [quantity, total] of [[1,330],[4,1000]]) {
    const response = await post("/orders", {
      ...data, paymentMethod: "cod", location: "Pune", address: "Test street",
      items: [{ ...item, fulfillment: "delivery", quantity }],
    });
    assert.equal((await response.json()).total, total);
  }
});
