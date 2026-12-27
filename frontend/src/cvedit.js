// Pure helpers for the CV editor (components/CVEditor.jsx). Every function
// returns a new value: React state is never changed in place.

// Which item fields each section type shows. Mirrors backend/app/cvdoc.py.
export const SECTION_TYPES = {
  summary: { label: "Summary", fields: ["text"] },
  experience: { label: "Experience", fields: ["title", "org", "location", "start", "end", "bullets"] },
  education: { label: "Education", fields: ["title", "org", "location", "start", "end", "bullets"] },
  projects: { label: "Projects", fields: ["title", "org", "start", "end", "bullets"] },
  skills: { label: "Skills", fields: ["title", "text"] },
  certifications: { label: "Certifications", fields: ["title", "org", "end"] },
  languages: { label: "Languages", fields: ["title", "text"] },
  // An imported hackathon or award has a subtitle and a date too; ItemForm also shows any other filled field.
  custom: { label: "Other", fields: ["title", "org", "end", "text", "bullets"] },
};

// Field labels, per section type where the generic one would confuse.
export const FIELD_LABELS = {
  title: "Title",
  org: "Organisation",
  location: "Location",
  start: "Start",
  end: "End",
  text: "Text",
  bullets: "Bullet points",
};

export const SPECIAL_LABELS = {
  skills: { title: "Group (optional)", text: "Skills, comma separated" },
  languages: { title: "Language", text: "Level" },
  education: { title: "Degree", org: "School / university", text: "Extra line (optional)" },
  experience: { text: "Extra line (optional)" },
  projects: { org: "Link or tech", text: "Links or extra line, e.g. Live Demo: myapp.vercel.app" },
  custom: { org: "Subtitle (optional)", end: "Date" },
  certifications: { org: "Issuer", end: "Date" },
};

export function moveAt(list, index, delta) {
  const target = index + delta;
  if (target < 0 || target >= list.length) return list.slice();
  const copy = list.slice();
  [copy[index], copy[target]] = [copy[target], copy[index]];
  return copy;
}

export function removeAt(list, index) {
  return list.filter((_, i) => i !== index);
}

export function replaceAt(list, index, value) {
  return list.map((v, i) => (i === index ? value : v));
}

export function newItem() {
  return { title: "", org: "", location: "", start: "", end: "", text: "", bullets: [] };
}

function newId() {
  return Math.random().toString(16).slice(2, 10);
}

export function newSection(type) {
  return { id: newId(), type, heading: SECTION_TYPES[type].label, visible: true, items: [newItem()] };
}

/** Add a skill the user confirmed (a "missing keyword") to the CV, unless it's there already. */
export function addSkill(data, skill) {
  const index = data.sections.findIndex((s) => s.type === "skills");
  if (index === -1) {
    const section = newSection("skills");
    section.items[0].text = skill;
    return { ...data, sections: [...data.sections, section] };
  }
  const section = data.sections[index];
  const item = section.items[0] ?? newItem();
  const names = item.text.split(",").map((s) => s.trim()).filter(Boolean);
  if (names.some((n) => n.toLowerCase() === skill.toLowerCase())) return data;
  const items = section.items.length ? replaceAt(section.items, 0, { ...item, text: [...names, skill].join(", ") })
    : [{ ...item, text: skill }];
  return { ...data, sections: replaceAt(data.sections, index, { ...section, items }) };
}

function cvLines(data) {
  return data.sections
    .filter((s) => s.visible)
    .flatMap((s) => [s.heading, ...s.items.flatMap((i) => [i.title, i.org, i.text, ...i.bullets])])
    .map((l) => (l ?? "").trim())
    .filter(Boolean);
}

/** Two columns for "compare with my CV": every line, with `changed` on lines the other CV doesn't have. */
export function lineDiff(base, tailored) {
  const a = cvLines(base);
  const b = cvLines(tailored);
  const inA = new Set(a);
  const inB = new Set(b);
  return {
    before: a.map((text) => ({ text, changed: !inB.has(text) })),
    after: b.map((text) => ({ text, changed: !inA.has(text) })),
  };
}

/**
 * Save an imported or blank draft as the base CV: create it the first time, otherwise replace the existing one
 * in place (a profile has one base CV; a second is refused), keeping the template the person picked.
 */
export async function saveBase(doc, data, { create, update }) {
  if (!doc) return create({ title: "My CV", data, template: "classic" });
  return update(doc.id, { data, template: doc.template });
}

/** A CV still as the fallback import left it: one section of plain text (backend cvparse.is_raw). */
export function isRawCV(data) {
  const sections = data?.sections || [];
  if (sections.length !== 1 || sections[0].type !== "custom" || !sections[0].items?.length) return false;
  return sections[0].items.every(
    (i) => i.text && !(i.title || i.org || i.location || i.start || i.end || i.bullets?.length),
  );
}

/**
 * The CV list's labels: copies made before the backend numbered them can share a title, so
 * later ones (by id) read "… (2)", "… (3)" and the list can tell them apart.
 */
export function docLabels(docs) {
  const seen = {};
  const labels = {};
  [...docs].sort((a, b) => a.id - b.id).forEach((d) => {
    if (d.kind === "base") {
      labels[d.id] = "My CV (used for matching)";
      return;
    }
    seen[d.title] = (seen[d.title] || 0) + 1;
    labels[d.id] = seen[d.title] === 1 ? d.title : `${d.title} (${seen[d.title]})`;
  });
  return labels;
}
