import assert from "node:assert/strict";
import { test } from "node:test";

import { addSkill, isRawCV, lineDiff, moveAt, newItem, newSection, removeAt, replaceAt, saveBase, SECTION_TYPES } from "./cvedit.js";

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

const cv = (sections) => ({ header: { name: "A" }, sections });

test("addSkill appends to the first skills item, once", () => {
  const data = cv([{ id: "s", type: "skills", heading: "Skills", visible: true, items: [{ ...newItem(), text: "Python, SQL" }] }]);
  const out = addSkill(data, "Docker");
  assert.equal(out.sections[0].items[0].text, "Python, SQL, Docker");
  assert.equal(addSkill(out, "docker"), out); // already there (any case): unchanged
  assert.equal(data.sections[0].items[0].text, "Python, SQL"); // input not changed
});

test("addSkill makes a skills section when there is none", () => {
  const out = addSkill(cv([]), "Docker");
  assert.equal(out.sections[0].type, "skills");
  assert.equal(out.sections[0].items[0].text, "Docker");
});

test("lineDiff marks lines only in one CV", () => {
  const base = cv([{ id: "e", type: "experience", heading: "Experience", visible: true,
    items: [{ ...newItem(), title: "Intern", bullets: ["Built APIs", "Wrote SQL"] }] }]);
  const tailored = cv([{ id: "e", type: "experience", heading: "Experience", visible: true,
    items: [{ ...newItem(), title: "Intern", bullets: ["Wrote SQL reports", "Built APIs"] }] }]);
  const { before, after } = lineDiff(base, tailored);
  assert.deepEqual(before.filter((l) => l.changed).map((l) => l.text), ["Wrote SQL"]);
  assert.deepEqual(after.filter((l) => l.changed).map((l) => l.text), ["Wrote SQL reports"]);
  assert.ok(after.some((l) => l.text === "Intern" && !l.changed));
});

test("saveBase creates the first CV", async () => {
  const calls = [];
  const out = await saveBase(null, { sections: [] }, {
    create: async (body) => calls.push(["create", body]) && { id: 1 },
    update: async () => assert.fail("no update"),
  });
  assert.deepEqual(calls, [["create", { title: "My CV", data: { sections: [] }, template: "classic" }]]);
  assert.deepEqual(out, { id: 1 });
});

test("saveBase replaces an existing CV in place and keeps its template", async () => {
  const calls = [];
  await saveBase({ id: 7, template: "modern" }, { sections: [] }, {
    create: async () => assert.fail("a second base CV is refused (409)"),
    update: async (id, body) => calls.push(["update", id, body]),
  });
  assert.deepEqual(calls, [["update", 7, { data: { sections: [] }, template: "modern" }]]);
});


test("a CV still in one block of text is spotted", () => {
  const raw = { sections: [{ type: "custom", items: [{ text: "Asha\nSUMMARY\n..." }] }] };
  assert.equal(isRawCV(raw), true);
  assert.equal(isRawCV({ sections: [{ type: "custom", items: [{ text: "x", bullets: ["y"] }] }] }), false);
  assert.equal(isRawCV({ sections: [{ type: "summary", items: [{ text: "x" }] }] }), false);
  assert.equal(isRawCV({ sections: [] }), false);
});

test("tailored CVs with the same title get numbers in the list", async () => {
  const { docLabels } = await import("./cvedit.js");
  const docs = [
    { id: 9, kind: "tailored", title: "CV for X at Y" },
    { id: 1, kind: "base", title: "Base" },
    { id: 4, kind: "tailored", title: "CV for X at Y" },
    { id: 5, kind: "tailored", title: "CV for Z" },
  ];
  assert.deepEqual(docLabels(docs), {
    1: "My CV (used for matching)", 4: "CV for X at Y", 9: "CV for X at Y (2)", 5: "CV for Z",
  });
});
