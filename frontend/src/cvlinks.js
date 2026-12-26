// Which CV text is a link, and where it goes; mirrors as-link in backend/app/render/templates/cv.typ.
const URL_RE = /^(https?:\/\/)?([A-Za-z0-9-]+\.)+[A-Za-z]{2,}(\/\S*)?$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/;

/** The href for an email or a bare address, else null. Only mailto, http and https. */
export function linkTarget(text) {
  const value = (text || "").trim();
  if (EMAIL_RE.test(value)) return `mailto:${value}`;
  if (URL_RE.test(value)) return /^https?:\/\//i.test(value) ? value : `https://${value}`;
  return null;
}

/** Header links that are only a word ("LinkedIn") with no address behind it. */
export function linksWithoutAddress(header) {
  return (header?.links || []).filter((l) => l.trim() && !linkTarget(l));
}
