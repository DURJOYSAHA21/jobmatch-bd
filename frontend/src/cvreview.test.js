import assert from "node:assert/strict";
import { test } from "node:test";

import { decideChange, rejectChange } from "./cvreview.js";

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

test("decideChange saves the restored text before it records a rejection", async () => {
  const calls = [];
  const out = await decideChange(cv(), bullet, "rejected", {
    save: async (data) => calls.push(["save", data.sections[1].items[0].bullets[0]]),
    record: async (decision) => {
      calls.push(["record", decision]);
      return [{ ...bullet, status: decision }];
    },
  });
  assert.deepEqual(calls, [["save", "Built REST APIs"], ["record", "rejected"]]);
  assert.equal(out.data.sections[1].items[0].bullets[0], "Built REST APIs");
  assert.equal(out.review[0].status, "rejected");
});

test("decideChange records nothing when the save fails", async () => {
  let recorded = false;
  const save = async () => {
    throw new Error("offline");
  };
  const record = async () => {
    recorded = true;
  };
  await assert.rejects(decideChange(cv(), bullet, "rejected", { save, record }), /offline/);
  assert.equal(recorded, false);
});

test("decideChange records nothing when the line was edited since", async () => {
  const data = cv();
  data.sections[1].items[0].bullets[0] = "Edited";
  data.sections[2].items[0].bullets[0] = "Edited too";
  const out = await decideChange(data, bullet, "rejected", {
    save: async () => assert.fail("no save"),
    record: async () => assert.fail("no record"),
  });
  assert.equal(out.edited, true);
});

test("decideChange accepts without saving", async () => {
  const out = await decideChange(cv(), bullet, "accepted", {
    save: async () => assert.fail("no save"),
    record: async (decision) => [{ ...bullet, status: decision }],
  });
  assert.equal(out.data, null);
  assert.equal(out.review[0].status, "accepted");
});
