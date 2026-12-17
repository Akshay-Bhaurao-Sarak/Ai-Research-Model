const { plants } = require("./data");
const Listing = require("../models/listing");

const indoor = new Set(["Money Plant", "Snake Plant", "Jade Plant", "Peace Lily", "Spider Plant", "Areca Palm", "Rubber Plant", "Monstera"]);
const flowers = new Set(["Hibiscus", "Rose", "Bougainvillea", "Jasmine", "Marigold", "Chrysanthemum", "Periwinkle", "Lavender", "Butterfly Pea", "Ixora", "Portulaca", "Kalanchoe"]);

function seedRecord({ id, benefits, ...plant }, index) {
  return {
    ...plant, sourceId: id, slug: id.toLowerCase(), position: index + 1,
    tagline: benefits[0], description: benefits.join(". ") + ".",
    benefits, careNote: plant.watering, badge: plant.category, background: "sage",
    categories: indoor.has(plant.name) ? ["indoor"] : flowers.has(plant.name) ? ["flowers"] : [],
    storePickup: true,
  };
}

// Each original plant keeps its ID even if the shop changes its URL or retires it.
async function ensureCatalog() {
  const records = plants.map(seedRecord);
  await Listing.init();
  return Listing.bulkWrite(records.map(record => ({
    updateOne: {
      filter: { sourceId: record.sourceId },
      update: { $setOnInsert: record },
      upsert: true,
    },
  })));
}

module.exports = { ensureCatalog, seedRecord };
