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
  custom: { label: "Other", fields: ["title", "text", "bullets"] },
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
  education: { title: "Degree", org: "School / university" },
  projects: { org: "Link or tech" },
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
