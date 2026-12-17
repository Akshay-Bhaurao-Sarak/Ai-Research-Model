const express = require("express");
const mongoose = require("mongoose");
const crypto = require("node:crypto");
const Account = require("../models/account");
const Order = require("../models/order");
const Listing = require("../models/listing");
const { outside, resolveLocation, checkoutAddress, formatAddress } = require("../utils/location");
const razorpay = require("./razorpay");
const app = express.Router();
const DELIVERY_FEE = 80;
const freeAbove = 999;

app.get("/cart", async (req, res) => {
    // Upgrade name-only bags saved by the earlier storefront.
    const catalog = await Listing.find({ removed: { $ne: true } }).select("name price image").lean();
    res.render("listing/cart", {
        title: "Your bag", deliveryFee: DELIVERY_FEE, freeAbove, catalog,
        onlineReady: Boolean(process.env.HIRVAGAAR_RAZORPAY_KEY_ID && process.env.HIRVAGAAR_RAZORPAY_KEY_SECRET),
    });
});
// Check the current catalog so an old cart still shows the right pickup options.
app.post("/cart/pickup-availability", async (req, res, next) => {
    try {
        const { ids } = req.body || {};
        if (!Array.isArray(ids)) return res.sendStatus(400);
        const validIds = ids.filter(id => typeof id === "string" && mongoose.isObjectIdOrHexString(id));
        const listings = await Listing.find({ _id: { $in: validIds }, storePickup: { $ne: false }, removed: { $ne: true } }).select("_id").lean();
        res.json(listings.map(listing => String(listing._id)));
    } catch (error) { next(error); }
});
app.get("/outside-delivery-area", (req, res) => res.render("outside", { message: outside }));
app.post("/locations", async (req, res) => {
    res.json(await resolveLocation(req.body?.location));
});
app.post("/cart/address", async (req, res) => {
    const place = await checkoutAddress(req.body || {}, res.locals.member);
    res.json({ address: formatAddress(place) });
});
// Only clear the temporary address that was active when this order was submitted.
async function finishDrop(order) {
    if (!order.temporaryDrop) return;
    await Account.updateOne(
        { _id: order.account, "drop._id": order.temporaryDrop }, { $unset: { drop: 1 } }
    ).catch(error => console.error("Could not clear the temporary address", error.message));
}
app.post("/orders", async (req, res, next) => {
    try {
        const { items, fulfillment: defaultFulfillment, paymentMethod } = req.body || {};
        if (!Array.isArray(items) || !items.length || items.length > 50) return res.status(400).json({ error: "Your cart is empty or too large." });
        const { member } = res.locals;
        const customerName = member?.name || String(req.body.guestName || "").trim().slice(0, 70);
        const customerPhone = member ? member.phone || "" : String(req.body.guestPhone || "").trim();
        if (!member && (!customerName || !/^[+0-9 ()-]{7,20}$/.test(customerPhone) || customerPhone.replace(/\D/g, "").length < 7)) {
            return res.status(400).json({ error: "Add your name and a valid phone number." });
        }
        const customerEmail = member?.email || "";

        // Recalculate item prices from the catalog because the cart is stored in the browser.
        let subtotal = 0;
        const orderItems = [];
        for (const item of items) {
            // Older carts sent one fulfillment choice for the whole order.
            const itemFulfillment = item?.fulfillment ?? defaultFulfillment;
            if (!item || !["delivery", "pickup"].includes(itemFulfillment)) return res.status(400).json({ error: "Choose delivery or store pickup for each item." });
            const quantity = Number(item.quantity);
            if (!Number.isInteger(quantity) || quantity < 1 || quantity > 99) return res.status(400).json({ error: "Check the quantity for each item." });
            const listing = typeof item.id === "string" && mongoose.isObjectIdOrHexString(item.id) && await Listing.findOne({ _id: item.id, removed: { $ne: true } });
            if (!listing) return res.status(400).json({ error: "A product in your cart is no longer available." });
            if (itemFulfillment === "pickup" && listing.storePickup === false) return res.status(400).json({ error: `${listing.name} is available for delivery only.` });
            const unitPrice = listing.price;
            if (!Number.isFinite(unitPrice) || unitPrice < 0) return res.status(400).json({ error: "A product has an invalid price." });
            if (Number(item.price) !== unitPrice) return res.status(409).json({ error: "The price of " + listing.name + " changed. Remove it and add it again." });
            subtotal += unitPrice * quantity;
            orderItems.push({ listing: listing._id, title: listing.name, image: listing.image, quantity, unitPrice, fulfillment: itemFulfillment });
        }
        subtotal = Math.round(subtotal * 100) / 100;
        // Any delivery item means the order needs an address and one delivery fee.
        const hasDelivery = orderItems.some(item => item.fulfillment === "delivery");
        const hasPickup = orderItems.some(item => item.fulfillment === "pickup");
        const fulfillment = hasDelivery && hasPickup ? "mixed" : hasDelivery ? "delivery" : "pickup";
        const paymentMethods = hasDelivery ? ["cod", "online"] : ["pay-at-store", "online"];
        if (!paymentMethods.includes(paymentMethod)) return res.status(400).json({ error: "Choose a payment method." });
        const place = hasDelivery ? await checkoutAddress(req.body, member) : null;
        const deliveryAddress = formatAddress(place);
        const shipping = hasDelivery && subtotal <= freeAbove ? DELIVERY_FEE : 0;
        let reference;
        let order;
        // Retry if the generated reference collides with an existing order.
        for (let attempt = 0; attempt < 3; attempt++) {
            reference = `REF${crypto.randomBytes(8).toString("hex").toUpperCase()}`;
            try {
                const total = Math.round((subtotal + shipping) * 100) / 100;
                const orderData = {
                    account: member?._id, reference, items: orderItems,
                    customer: { name: customerName, phone: customerPhone, email: customerEmail },
                    fulfillment, address: deliveryAddress,
                    temporaryDrop: hasDelivery && req.body.destination === "drop" ? member?.drop?._id : undefined,
                    deliveryPoint: place ? { lat: place.lat, lng: place.lng } : undefined,
                    paymentMethod, subtotal, shipping, total,
                    status: paymentMethod === "online" ? "pending" : "placed",
                };
                // Save online orders as pending until Razorpay confirms the payment.
                if (paymentMethod === "online") {
                    const keyId = process.env.HIRVAGAAR_RAZORPAY_KEY_ID;
                    const keySecret = process.env.HIRVAGAAR_RAZORPAY_KEY_SECRET;
                    if (!keyId || !keySecret) return res.status(503).json({ error: "Online payment is not ready yet. Add the Razorpay keys to the server environment." });
                    const razorpayResponse = await fetch("https://api.razorpay.com/v1/orders", {
                        method: "POST", signal: AbortSignal.timeout(15000),
                        headers: { "Authorization": `Basic ${Buffer.from(`${keyId}:${keySecret}`).toString("base64")}`, "Content-Type": "application/json" },
                        // Razorpay expects amounts in paise.
                        body: JSON.stringify({ amount: Math.round(total * 100), currency: "INR", receipt: reference, notes: { hirvagaar_reference: reference } }),
                    });
                    const razorpayOrder = await razorpayResponse.json();
                    if (!razorpayResponse.ok) return res.status(502).json({ error: razorpayOrder.error?.description || "Could not start online payment. Please try again." });
                    if (!razorpayOrder.id || razorpayOrder.amount !== Math.round(total * 100) || razorpayOrder.currency !== "INR") {
                        return res.status(502).json({ error: "The online order details could not be confirmed." });
                    }
                    orderData.razorpayOrderId = razorpayOrder.id;
                    order = await Order.create(orderData);
                    return res.status(201).json({ online: true, keyId, razorpayOrderId: razorpayOrder.id, reference, total, customer: order.customer });
                }
                order = await Order.create(orderData);
                break;
            } catch (error) { if (error.code !== 11000) throw error; }
        }
        if (!order) return res.status(500).json({ error: "Could not create an order reference. Please try again." });
        await finishDrop(order);
        res.status(201).json({ reference: order.reference, total: order.total, fulfillment: order.fulfillment });
    } catch (error) { next(error); }
});
// Verify the checkout signature and confirm capture with Razorpay before placing the order.
app.post("/orders/razorpay/verify", async (req, res, next) => {
    try {
        const { razorpayOrderId, razorpayPaymentId, razorpaySignature } = req.body || {};
        const secret = process.env.HIRVAGAAR_RAZORPAY_KEY_SECRET;
        if (!process.env.HIRVAGAAR_RAZORPAY_KEY_ID || !secret || typeof razorpayOrderId !== "string" || !razorpayOrderId || typeof razorpayPaymentId !== "string" || !razorpayPaymentId || !razorpaySignature) return res.status(400).json({ error: "Payment details are incomplete." });
        if (!razorpay.validSignature(`${razorpayOrderId}|${razorpayPaymentId}`, razorpaySignature, secret)) {
            return res.status(400).json({ error: "Payment verification failed." });
        }
        const order = await Order.findOne({ razorpayOrderId, paymentMethod: "online" });
        if (!order) return res.status(404).json({ error: "The pending order could not be found." });
        const keyId = process.env.HIRVAGAAR_RAZORPAY_KEY_ID;
        const paymentResponse = await fetch(`https://api.razorpay.com/v1/payments/${encodeURIComponent(razorpayPaymentId)}`, {
            signal: AbortSignal.timeout(15000),
            headers: { "Authorization": `Basic ${Buffer.from(`${keyId}:${secret}`).toString("base64")}` },
        });
        const payment = await paymentResponse.json();
        if (!paymentResponse.ok || payment.id !== razorpayPaymentId || payment.order_id !== razorpayOrderId || payment.status !== "captured" || payment.amount !== Math.round(order.total * 100) || payment.currency !== "INR") return res.status(400).json({ error: "Payment is not confirmed as captured yet." });
        const result = await razorpay.confirmCapture(order, razorpayPaymentId);
        if (result === "conflict") return res.status(409).json({ error: "Payment does not match this order." });
        if (result === "placed") await finishDrop(order);
        res.json({ reference: order.reference, total: order.total, fulfillment: order.fulfillment });
    } catch (error) { next(error); }
});
app.get("/checkout/online", (req, res) => res.redirect("/cart"));

module.exports = { router: app, webhook: razorpay.webhook(() => mongoose.connection.asPromise(), finishDrop) };
