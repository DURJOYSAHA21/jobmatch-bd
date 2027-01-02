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

/** Only http(s) links may be rendered as hrefs; anything else becomes "". */
export function safeHttpUrl(url) {
  const trimmed = (url || "").trim();
  try {
    const parsed = new URL(trimmed);
    // Return the original, not parsed.href: attribution links must stay unchanged.
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? trimmed : "";
  } catch {
    return "";
  }
}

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
  if (named) return { name: named[0], url: safeHttpUrl(job.source_attribution_url) || named[1] };
  if (/^(greenhouse|lever|ashby):/.test(job.source || "") && job.source_attribution_url) {
    const url = safeHttpUrl(job.source_attribution_url);
    return url ? { name: `${job.company} careers`, url } : null;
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

/** A stable hue (0–359) for a company's badge, so each employer keeps its colour. */
export function companyHue(company) {
  const text = (company || "").trim().toLowerCase();
  let hash = 0;
  for (const ch of text) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
  return HUES[hash % HUES.length];
}
// Blue, teal, green, amber, orange, rose, violet, indigo: apart enough to tell side by side.
const HUES = [212, 174, 142, 38, 22, 346, 268, 232];

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/**
 * The strip above Matches: the best match, matches posted in the last 7 days, and tracked
 * applications with something to do (`needsAction(entry)` says which).
 */
export function feedSummary(matches, entries, needsAction, now = new Date()) {
  const best = matches.reduce((top, m) => (!top || m.overall_score > top.overall_score ? m : top), null);
  const fresh = matches.filter((m) => {
    const posted = Date.parse(`${(m.job.created_at || "").replace(/Z$/, "")}Z`);
    return !Number.isNaN(posted) && now - posted <= WEEK_MS;
  }).length;
  return { best, fresh, toDo: entries.filter(needsAction).length };
}

/** A posting's text with each "•" bullet on its own line (feeds often send one long line). */
export function readableDescription(text) {
  return (text || "").replace(/\s*[•●▪]\s*/g, (match, offset) => (offset === 0 ? "• " : "\n• ")).trim();
}
