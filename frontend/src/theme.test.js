import assert from "node:assert/strict";
import { test } from "node:test";

import { initialTheme, nextTheme } from "./theme.js";

test("a saved choice wins over the device setting", () => {
  assert.equal(initialTheme("light", true), "light");
  assert.equal(initialTheme("dark", false), "dark");
});

test("first visit follows the device setting", () => {
  assert.equal(initialTheme(null, true), "dark");
  assert.equal(initialTheme(null, false), "light");
});

test("junk in storage is ignored", () => {
  assert.equal(initialTheme("purple", true), "dark");
  assert.equal(initialTheme("", false), "light");
});

test("the switch flips between the two themes", () => {
  assert.equal(nextTheme("light"), "dark");
  assert.equal(nextTheme("dark"), "light");
});
