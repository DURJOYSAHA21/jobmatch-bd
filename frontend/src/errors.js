// Turn a FastAPI error body into a sentence for the user. Validation errors
// (422) come as a list of {loc, msg}; show the first one, naming the field.
const FIELD_NAMES = { bullets: "A bullet", text: "A text field", links: "A link", title: "A title" };

export function errorMessage(body, status) {
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    const { loc = [], msg = "invalid value" } = detail[0];
    const field = [...loc].reverse().find((part) => typeof part === "string" && FIELD_NAMES[part]);
    return `${field ? FIELD_NAMES[field] : "A field"}: ${msg}`;
  }
  return `Request failed: ${status}`;
}

// Render's free plan sleeps after 15 idle minutes, and waking takes up to a minute. While it
// wakes, reads fail with a network error or a 502/503/504: those are worth another try.
// Writes are never retried, because the first one may have gone through.
export const RETRY_WAITS_MS = [3000, 8000];

export function shouldRetry(method, failure, attempt) {
  if ((method || "GET").toUpperCase() !== "GET" || attempt >= RETRY_WAITS_MS.length) return false;
  return failure === "network" || [502, 503, 504].includes(failure);
}

export const WAKING_MESSAGE =
  "Can't reach the JobMatch BD server right now. It may be starting up: try again in a minute.";
