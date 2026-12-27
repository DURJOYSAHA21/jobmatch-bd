import assert from "node:assert/strict";
import { test } from "node:test";

import { errorMessage } from "./errors.js";

test("a plain detail string is shown as is", () => {
  assert.equal(errorMessage({ detail: "CV not found" }, 404), "CV not found");
});

test("validation errors (a list) become readable text, not [object Object]", () => {
  const body = {
    detail: [
      { loc: ["body", "data", "sections", 1, "items", 0, "bullets", 0], msg: "String should have at most 300 characters" },
    ],
  };
  assert.equal(errorMessage(body, 422), "A bullet: String should have at most 300 characters");
});

test("no body falls back to the status", () => {
  assert.equal(errorMessage({}, 500), "Request failed: 500");
});


test("only reads are tried again, and only while the server may be waking", async () => {
  const { shouldRetry } = await import("./errors.js");
  assert.equal(shouldRetry(undefined, "network", 0), true);
  assert.equal(shouldRetry("GET", 503, 1), true);
  assert.equal(shouldRetry("GET", 503, 2), false);
  assert.equal(shouldRetry("POST", "network", 0), false);
  assert.equal(shouldRetry("GET", 500, 0), false);
});
