import assert from "node:assert/strict";
import { test } from "node:test";

import { readAuthLink } from "./authlinks.js";

test("a verification link", () => {
  assert.deepEqual(readAuthLink("?verify=abc-DEF_123"), { kind: "verify", token: "abc-DEF_123" });
});

test("a password reset link", () => {
  assert.deepEqual(readAuthLink("?reset=tok"), { kind: "reset", token: "tok" });
});

test("no link, or an empty token", () => {
  assert.equal(readAuthLink(""), null);
  assert.equal(readAuthLink("?verify="), null);
  assert.equal(readAuthLink("?other=1"), null);
});
