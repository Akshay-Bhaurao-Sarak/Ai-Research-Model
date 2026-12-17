const mongoose = require("mongoose");

const listingSchema = new mongoose.Schema({
  sourceId: { type: String, unique: true, sparse: true },
  category: { type: String, enum: ["Plant", "Tree"], default: "Plant" },
  benefits: [String],
  watering: String,
  edible: Boolean,
  potSuitability: String,
  storePickup: { type: Boolean, default: true },
  removed: { type: Boolean, default: false },
  slug: { type: String, required: true, unique: true, trim: true },
  name: { type: String, required: true, trim: true },
  tagline: { type: String, required: true, trim: true },
  description: { type: String, required: true, trim: true },
  image: { type: String, default: "", trim: true },
  price: { type: Number, required: true, min: 0 },
  categories: [{ type: String, trim: true }],
  careNote: { type: String, required: true, trim: true },
  badge: { type: String, required: true, trim: true },
  background: { type: String, required: true, trim: true },
  position: { type: Number, required: true, min: 0 },
});

module.exports = mongoose.model("Listing", listingSchema);
