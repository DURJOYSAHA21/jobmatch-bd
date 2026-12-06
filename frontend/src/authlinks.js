// Links in account emails open the site as /?verify=<token> or /?reset=<token>
// (no client-side router needed). Returns which one this page load is, or null.
export function readAuthLink(search) {
  const params = new URLSearchParams(search);
  for (const kind of ["verify", "reset"]) {
    const token = params.get(kind);
    if (token) return { kind, token };
  }
  return null;
}
