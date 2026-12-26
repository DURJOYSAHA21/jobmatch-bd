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

// "via <source>" links, as each source's terms require (backend/app/fetchers/feeds.py).
const NAMED_SOURCES = {
  himalayas: ["Himalayas", "https://himalayas.app"],
  remoteok: ["Remote OK", "https://remoteok.com"],
};

export function attribution(job) {
  const named = NAMED_SOURCES[job.source];
  if (named) return { name: named[0], url: job.source_attribution_url || named[1] };
  if (/^(greenhouse|lever|ashby):/.test(job.source || "") && job.source_attribution_url) {
    return { name: `${job.company} careers`, url: job.source_attribution_url };
  }
  return null;
}

/** "Remote (Albania, Algeria, … 60 more)" as "Remote (62 countries)", "BD" as "Bangladesh"; other places as they are. */
export function shortLocation(location) {
  const text = (location || "").trim();
  if (text.toUpperCase() === "BD") return "Bangladesh";
  const list = text.match(/^([^(]+)\((.*)\)?$/);
  if (!list) return text;
  const places = list[2].replace(/\)$/, "").split(",").filter((p) => p.trim());
  return places.length > 3 ? `${list[1].trim()} (${places.length} countries)` : text;
}
