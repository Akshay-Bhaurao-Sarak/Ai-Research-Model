const test = require("node:test");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const fs = require("node:fs");
const profile = require("../utils/plant-profile");

function search(query, page = 1) {
  return JSON.parse(execFileSync("python3", [path.join(__dirname, "../search_plants.py"), query, String(page)]));
}

test("Apple records distinguish fertility and keep generic photos labelled", () => {
  const { hits } = search("apple");
  const get = name => profile(hits.find(hit => hit.common_name === name + " Apple"));
  assert.match(get("Ambrosia").facts.Pollination, /Needs pollen/);
  assert.match(get("Braeburn").facts.Pollination, /fruit alone/);
  assert.match(get("Belle de Boskoop").facts.Pollination, /Triploid/);
  assert.match(get("Chehalis").photos[0].label, /Example/);
  assert.match(get("Ambrosia").photos[0].src, /ambrosia.jpg/);
  assert.match(get("Ambrosia").facts["Weekly water"], /25 mm/);
  assert.ok(hits.every(row => !("recommended_npk" in row)));
  assert.ok(!search("apple", 3).hits.some(row => row.common_name === "pineapple guava"));
  assert.equal(profile(search("pineapple guava").hits[0]).facts.Pollination, undefined);
});

test("Harvest profiles distinguish roots, stem tubers, stalks and leaves", () => {
  for (const [query, part] of [["carrot", /taproot/], ["potato", /tubers/], ["sugarcane", /stems/], ["tea plant", /leaves/]]) {
    assert.match(profile(search(query).hits[0]).facts.Harvest, part);
  }
});

test("Local plant illustrations have files and attribution", () => {
  for (const [key, credit] of Object.entries(require("../utils/plant-media.json"))) {
    assert.ok(credit.author && credit.source && credit.license && credit.url);
    assert.ok(fs.statSync(path.join(__dirname, "../public/images/library", key + ".jpg")).size);
  }
});

