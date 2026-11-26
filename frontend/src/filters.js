// Job filters (sent to GET /jobs and GET /match) and application hints.

export const FILTER_KEYS = ["q", "location", "work_mode", "job_type", "max_years", "posted_within_days", "min_score"];

export const WORK_MODE_LABEL = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" };
export const JOB_TYPE_LABEL = {
  full_time: "Full-time",
  part_time: "Part-time",
  contract: "Contract",
  internship: "Internship",
};

const isSet = (value) => value !== "" && value !== null && value !== undefined;

export function filterQuery(filters, { withScore = true } = {}) {
  const params = new URLSearchParams();
  for (const key of FILTER_KEYS) {
    if (key === "min_score" && !withScore) continue;
    const value = typeof filters[key] === "string" ? filters[key].trim() : filters[key];
    if (isSet(value)) params.set(key, value);
  }
  return params.toString();
}

export function activeCount(filters) {
  return FILTER_KEYS.filter((key) => isSet(filters[key])).length;
}

// The profile's saved set, with blanks as "" so form controls stay controlled.
export function savedFilters(profile) {
  const saved = profile?.job_filters || {};
  return Object.fromEntries(FILTER_KEYS.map((key) => [key, isSet(saved[key]) ? saved[key] : ""]));
}

// ── Application hints (the in-app side of the reminder emails) ──

const DAY_MS = 24 * 60 * 60 * 1000;
const FINISHED = new Set(["rejected", "not_interested"]);
const FOLLOW_UP_DAYS = 14;

function daysBetween(fromIso, toIso) {
  return Math.round((Date.parse(toIso) - Date.parse(fromIso)) / DAY_MS);
}

// applied_at is naive UTC; Bangladesh is UTC+6 with no daylight saving.
function bdDate(utcNaive) {
  return new Date(Date.parse(`${utcNaive}Z`) + 6 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

export function applicationHint(entry, today) {
  if (FINISHED.has(entry.status)) return null;
  const step = entry.next_step || "next step";
  if (entry.next_step_date) {
    const days = daysBetween(today, entry.next_step_date);
    if (days === 0) return { text: `Today: ${step}`, tone: "urgent" };
    if (days === 1) return { text: `Tomorrow: ${step}`, tone: "urgent" };
    if (days > 1) return { text: `${capitalize(step)} in ${days} days`, tone: "normal" };
    return { text: `${capitalize(step)} was ${-days} day${days === -1 ? "" : "s"} ago: update it?`, tone: "soon" };
  }
  if (entry.status === "applied" && entry.applied_at) {
    const days = daysBetween(bdDate(entry.applied_at), today);
    if (days >= FOLLOW_UP_DAYS) return { text: `Applied ${days} days ago, no news: follow up?`, tone: "soon" };
  }
  return null;
}

function capitalize(text) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
