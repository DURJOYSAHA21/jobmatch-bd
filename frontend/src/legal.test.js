import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

// The privacy policy has to name where the site really runs and what it keeps in the browser.
const policy = readFileSync(new URL("./components/LegalPage.jsx", import.meta.url), "utf8");
const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

test("the privacy policy names the hosts the site really uses", () => {
  assert.match(read("../vercel.json"), /headers/); // the site is deployed on Vercel
  assert.match(policy, /Vercel \(the website\)/);
  assert.doesNotMatch(policy, /Cloudflare \(the website\)/);
  if (read("../index.html").includes("fonts.googleapis.com")) assert.match(policy, /Google Fonts/);
});

test("the privacy policy names everything the site keeps in local storage", () => {
  for (const [file, what] of [
    ["./api.js", "sign-in token"],
    ["./theme.js", "theme choice"],
    ["./components/ViewToggle.jsx", "list or cards"],
  ]) {
    assert.match(read(file), /localStorage\.setItem/);
    assert.ok(policy.includes(what), `the policy should mention the ${what}`);
  }
});
