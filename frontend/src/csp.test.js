import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";

// vercel.json allows index.html's one inline script (the theme switch) by its hash. Edit that
// script and the hash must change too, or browsers block it and the page flashes the wrong theme.
test("the content security policy allows index.html's inline script", () => {
  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  const inline = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
  const config = JSON.parse(readFileSync(new URL("../vercel.json", import.meta.url), "utf8"));
  const csp = config.headers[0].headers.find((h) => h.key === "Content-Security-Policy").value;
  for (const script of inline) {
    const hash = createHash("sha256").update(script).digest("base64");
    assert.ok(csp.includes(`'sha256-${hash}'`), `add 'sha256-${hash}' to script-src in vercel.json`);
  }
  assert.ok(csp.includes("https://accounts.google.com/gsi/client"), "Google sign-in needs its script");
  // Cloudflare Pages serves public/_headers instead of vercel.json: same CSP.
  const cf = readFileSync(new URL("../public/_headers", import.meta.url), "utf8");
  assert.ok(cf.includes(`Content-Security-Policy: ${csp}`), "public/_headers CSP must match vercel.json");
});
