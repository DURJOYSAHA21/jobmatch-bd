import assert from "node:assert/strict";
import { test } from "node:test";

import { noAINote } from "./aierrors.js";

test("a failed AI step says why", () => {
  assert.match(noAINote("ai_failed", "busy"), /busy right now/);
  assert.match(noAINote("ai_failed", "too_big"), /too long/);
  assert.match(noAINote("ai_failed", "key"), /key/);
  assert.match(noAINote("ai_failed", ""), /couldn't answer just now/);
  assert.match(noAINote("ai_failed", "busy"), /wording is all yours/);
  assert.match(noAINote("quota"), /today's 3 AI rewrites/);
  assert.match(noAINote("no_ai"), /off on this site/);
});
