import assert from "node:assert/strict";
import { test } from "node:test";

import { moveAt, newItem, newSection, removeAt, replaceAt, SECTION_TYPES } from "./cvedit.js";

test("moveAt moves within bounds and returns a new list", () => {
  const list = ["a", "b", "c"];
  assert.deepEqual(moveAt(list, 0, 1), ["b", "a", "c"]);
  assert.deepEqual(moveAt(list, 2, -1), ["a", "c", "b"]);
  assert.deepEqual(moveAt(list, 0, -1), ["a", "b", "c"]); // already first
  assert.deepEqual(moveAt(list, 2, 1), ["a", "b", "c"]); // already last
  assert.deepEqual(list, ["a", "b", "c"]); // unchanged
});

test("removeAt and replaceAt don't change the original", () => {
  const list = ["a", "b", "c"];
  assert.deepEqual(removeAt(list, 1), ["a", "c"]);
  assert.deepEqual(replaceAt(list, 1, "x"), ["a", "x", "c"]);
  assert.deepEqual(list, ["a", "b", "c"]);
});

test("newSection has an id, the type's heading and one empty item", () => {
  const a = newSection("experience");
  const b = newSection("experience");
  assert.equal(a.type, "experience");
  assert.equal(a.heading, "Experience");
  assert.equal(a.visible, true);
  assert.equal(a.items.length, 1);
  assert.notEqual(a.id, b.id);
});

test("every section type says which item fields to show", () => {
  for (const [type, spec] of Object.entries(SECTION_TYPES)) {
    assert.ok(spec.label, type);
    assert.ok(spec.fields.length > 0, type);
  }
  assert.deepEqual(Object.keys(newItem("skills")).sort(), ["bullets", "end", "location", "org", "start", "text", "title"]);
});
