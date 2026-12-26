import assert from "node:assert/strict";
import test from "node:test";

import { linkTarget, linksWithoutAddress } from "./cvlinks.js";

test("emails and bare addresses become links, other text doesn't", () => {
  assert.equal(linkTarget("asha@example.com"), "mailto:asha@example.com");
  assert.equal(linkTarget("github.com/asha"), "https://github.com/asha");
  assert.equal(linkTarget("https://asha.dev/cv"), "https://asha.dev/cv");
  assert.equal(linkTarget("Dhaka, Bangladesh"), null);
  assert.equal(linkTarget("+880 1700 000000"), null);
  assert.equal(linkTarget("javascript:alert(1)"), null);
  assert.equal(linkTarget("LinkedIn"), null);
});

test("link words with no address are spotted", () => {
  assert.deepEqual(linksWithoutAddress({ links: ["LinkedIn", "github.com/asha", "Portfolio", ""] }), [
    "LinkedIn",
    "Portfolio",
  ]);
  assert.deepEqual(linksWithoutAddress({}), []);
});
