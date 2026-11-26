// Small facts shown on job cards, worked out from fields the API already sends.

const DAY_MS = 24 * 60 * 60 * 1000;

// The API sends naive UTC timestamps ("2026-10-13T13:19:28"); treat them as UTC.
function parseUtc(value) {
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(value);
  return Date.parse(hasZone ? value : `${value}Z`);
}

export function postedAgo(createdAt, now = new Date()) {
  if (!createdAt) return "";
  const time = parseUtc(createdAt);
  if (Number.isNaN(time)) return "";
  const days = Math.floor((now.getTime() - time) / DAY_MS);
  if (days < 1) return "Posted today";
  if (days === 1) return "Posted yesterday";
  if (days < 14) return `Posted ${days} days ago`;
  return `Posted ${Math.floor(days / 7)} weeks ago`;
}

const SITES = [
  ["linkedin.com", "LinkedIn"],
  ["bdjobs.com", "BDjobs"],
  ["indeed.com", "Indeed"],
  ["glassdoor.com", "Glassdoor"],
];

export function sourceName(url) {
  let host;
  try {
    host = new URL(url).hostname;
  } catch {
    return "";
  }
  const site = SITES.find(([domain]) => host === domain || host.endsWith(`.${domain}`));
  return site ? site[1] : "";
}

export function companyInitial(company) {
  const match = (company || "").match(/[\p{L}\p{N}]/u);
  return match ? match[0].toUpperCase() : "?";
}
