// Run with node --test tests/card.test.cjs. No Home Assistant server required.
const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

function createCard() {
  const elements = new Map();
  vm.runInNewContext(
    readFileSync(join(__dirname, "../custom_components/birdnet_go/frontend/birdnet-go-card.js"), "utf8"),
    {
      HTMLElement: class { addEventListener() {} },
      customElements: { define: (name, cls) => elements.set(name, cls) },
      window: {},
    }
  );
  const card = new (elements.get("birdnet-go-card"))();
  card.setConfig({ preset: "simple", layout: "stacked" });
  card.renders = 0;
  card._render = () => {
    card.renders++;
    card.firstElementChild = {};
  };
  return card;
}

function registry() {
  return Object.fromEntries(["last_detection", "last_detection_image", "species_today"].map(role =>
    [role, { entity_id: role, translation_key: role, platform: "birdnet_go" }]
  ));
}

test("unrelated updates keep the photo and latest hass reference", () => {
  const card = createCard();
  const states = {
    last_detection: { state: "Crow" },
    last_detection_image: { state: "now", attributes: { entity_picture: "/one" } },
  };
  const hass = { entities: registry(), states };
  card.hass = hass;
  const first = card.firstElementChild;
  for (let n = 0; n < 100; n++) {
    card.hass = { ...hass, entities: registry(), states: { ...states, other: { state: n } } };
  }
  assert.equal(card.firstElementChild, first);
  assert.equal(card._hass.states.other.state, 99);
  assert.equal(card.renders, 1);
  states.last_detection.state = "Sparrow";
  card.hass = hass;
  assert.equal(card.renders, 2);
  states.last_detection_image.attributes.entity_picture = "/two";
  card.hass = hass;
  assert.equal(card.renders, 3);
  states.species_today = { state: "31" };
  card.hass = hass;
  assert.equal(card.renders, 4);
  delete states.last_detection_image;
  card.hass = hass;
  assert.equal(card.renders, 5);
});

test("late registry, language, config and missing DOM invalidate the render", () => {
  const card = createCard();
  const hass = { states: {} };
  card.hass = hass;
  card.hass = { ...hass, entities: registry() };
  assert.equal(card.renders, 2);
  hass.entities = registry();
  hass.locale = { language: "pl" };
  card.hass = hass;
  assert.equal(card.renders, 3);
  card.setConfig({ layout: "overlay" });
  card.hass = hass;
  assert.equal(card.renders, 4);
  card.firstElementChild = null;
  card.hass = hass;
  assert.equal(card.renders, 5);
});
