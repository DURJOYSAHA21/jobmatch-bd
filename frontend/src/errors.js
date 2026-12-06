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
