const mongoose = require("mongoose");
const { ensureCatalog } = require("./catalog");
const MONGO_URL = process.env.MONGODB_URI || "mongodb://127.0.0.1:27017/hirvagaar";

async function seedPlants() {
  await mongoose.connect(MONGO_URL);
  const result = await ensureCatalog();
  console.log("Added", result.upsertedCount, "new plants.");
}

seedPlants()
  .catch((error) => {
    console.error("Could not seed the Hirvagaar plant catalog:", error);
    process.exitCode = 1;
  })
  .finally(async () => {
    if (mongoose.connection.readyState !== 0) await mongoose.disconnect();
  });
