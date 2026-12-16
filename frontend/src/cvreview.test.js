import assert from "node:assert/strict";
import { test } from "node:test";

import { rejectChange } from "./cvreview.js";

const cv = () => ({
  header: { name: "Asha" },
  sections: [
    { id: "s1", type: "summary", items: [{ text: "Backend developer who likes APIs." }] },
    { id: "s2", type: "experience", items: [{ title: "Intern", bullets: ["Developed REST APIs", "Wrote SQL"] }] },
    { id: "s3", type: "projects", items: [{ title: "App", bullets: ["Developed REST APIs"] }] },
  ],
});
const bullet = { kind: "bullet", original: "Built REST APIs", proposed: "Developed REST APIs" };
const summary = { kind: "summary", original: "Junior developer.", proposed: "Backend developer who likes APIs." };

test("rejectChange puts a bullet's original back, first match only", () => {
  const out = rejectChange(cv(), bullet);
  assert.deepEqual(out.sections[1].items[0].bullets, ["Built REST APIs", "Wrote SQL"]);
  assert.deepEqual(out.sections[2].items[0].bullets, ["Developed REST APIs"]);
});

test("rejectChange puts the summary back", () => {
  assert.equal(rejectChange(cv(), summary).sections[0].items[0].text, "Junior developer.");
});

test("rejectChange returns null when the text was edited since", () => {
  const data = cv();
  data.sections[1].items[0].bullets[0] = "Developed REST APIs in Django";
  data.sections[2].items[0].bullets[0] = "Something else";
  assert.equal(rejectChange(data, bullet), null);
  assert.equal(rejectChange(data, { ...summary, proposed: "Other" }), null);
});

test("rejectChange does not change its input", () => {
  const data = cv();
  rejectChange(data, bullet);
  rejectChange(data, summary);
  assert.deepEqual(data, cv());
});
