// Accept/reject of a tailored CV's AI changes (backend/app/tailor.py records them; the server stores the decision).
// Rejecting is done here, in the CV the editor autosaves, so it can't race with unsaved edits.

/**
 * The CV with `change` undone: the first bullet (or summary) whose text is exactly the proposed text gets the
 * original back. Returns null when that text is no longer in the CV (the person edited it after tailoring).
 */
export function rejectChange(data, change) {
  for (let s = 0; s < data.sections.length; s += 1) {
    const section = data.sections[s];
    if ((change.kind === "summary") !== (section.type === "summary")) continue;
    for (let i = 0; i < section.items.length; i += 1) {
      const item = section.items[i];
      if (change.kind === "summary") {
        if (item.text === change.proposed) return replaceItem(data, s, i, { ...item, text: change.original });
        continue;
      }
      const b = (item.bullets || []).indexOf(change.proposed);
      if (b !== -1) {
        const bullets = item.bullets.map((text, k) => (k === b ? change.original : text));
        return replaceItem(data, s, i, { ...item, bullets });
      }
    }
  }
  return null;
}

function replaceItem(data, s, i, item) {
  const sections = data.sections.map((section, k) =>
    k === s ? { ...section, items: section.items.map((old, j) => (j === i ? item : old)) } : section,
  );
  return { ...data, sections };
}

/**
 * One Accept or Reject. A rejection is saved (`save(data)`) before it is recorded (`record(decision)`, which
 * returns the review list), so the server never says "rejected" while the CV still has the AI's wording.
 * Returns { data: the CV to show, or null if unchanged; review: the new list; edited: true when the line
 * was changed after tailoring, in which case nothing is saved or recorded }. Save and record errors are thrown.
 */
export async function decideChange(data, change, decision, { save, record }) {
  let undone = null;
  if (decision === "rejected") {
    undone = rejectChange(data, change);
    if (!undone) return { data: null, review: null, edited: true };
    await save(undone);
  }
  return { data: undone, review: await record(decision), edited: false };
}
