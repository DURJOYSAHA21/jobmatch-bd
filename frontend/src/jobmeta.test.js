import assert from "node:assert/strict";
import { test } from "node:test";

import { attribution, companyInitial, postedAgo, safeHttpUrl, shortLocation, sourceName } from "./jobmeta.js";

const NOW = new Date("2026-11-26T12:00:00Z");

test("posted time reads like a person would say it", () => {
  // The API sends naive UTC timestamps (no "Z").
  assert.equal(postedAgo("2026-11-26T03:00:00.123456", NOW), "Posted today");
  assert.equal(postedAgo("2026-11-25T10:00:00", NOW), "Posted yesterday");
  assert.equal(postedAgo("2026-11-21T12:00:00", NOW), "Posted 5 days ago");
  assert.equal(postedAgo("2026-11-12T12:00:00", NOW), "Posted 2 weeks ago");
  assert.equal(postedAgo("2026-10-13T13:19:28", NOW), "Posted 6 weeks ago");
});

test("timestamps that already carry a zone are respected", () => {
  assert.equal(postedAgo("2026-11-25T23:00:00+00:00", NOW), "Posted today");
});

test("missing or broken dates show nothing", () => {
  assert.equal(postedAgo(null, NOW), "");
  assert.equal(postedAgo("not a date", NOW), "");
  assert.equal(postedAgo("2026-12-01T00:00:00", NOW), "Posted today"); // clock skew
});

test("known job sites get their name", () => {
  assert.equal(sourceName("https://bd.linkedin.com/jobs/view/123"), "LinkedIn");
  assert.equal(sourceName("https://jobs.bdjobs.com/details.asp?id=1"), "BDjobs");
  assert.equal(sourceName("https://www.indeed.com/viewjob?jk=1"), "Indeed");
  assert.equal(sourceName("https://www.glassdoor.com/job/1"), "Glassdoor");
});

test("unknown or broken links get no name", () => {
  assert.equal(sourceName("https://careers.example.com/1"), "");
  assert.equal(sourceName(""), "");
  assert.equal(sourceName("not a url"), "");
});

test("company initial for the logo tile", () => {
  assert.equal(companyInitial("nexus soft"), "N");
  assert.equal(companyInitial("  (3D) Labs"), "3");
  assert.equal(companyInitial(""), "?");
  assert.equal(companyInitial(null), "?");
});

test("attribution names each licensed source with its required link", () => {
  assert.deepEqual(attribution({ source: "himalayas", source_attribution_url: "https://himalayas.app/j/1" }),
    { name: "Himalayas", url: "https://himalayas.app/j/1" });
  assert.deepEqual(attribution({ source: "remoteok", source_attribution_url: "https://remoteOK.com/remote-jobs/1" }),
    { name: "Remote OK", url: "https://remoteOK.com/remote-jobs/1" });
  assert.deepEqual(attribution({ source: "lever:acme", company: "Acme", source_attribution_url: "https://jobs.lever.co/acme/1" }),
    { name: "Acme careers", url: "https://jobs.lever.co/acme/1" });
  // Without a link there is nothing to show; Himalayas still gets its home page.
  assert.deepEqual(attribution({ source: "himalayas", source_attribution_url: "" }), { name: "Himalayas", url: "https://himalayas.app" });
  assert.equal(attribution({ source: "jsearch", source_attribution_url: "" }), null);
});


test("a long remote country list is shown as a count", () => {
  assert.equal(shortLocation("Remote (Albania, Algeria, Angola, Argentina, Armenia)"), "Remote (5 countries)");
  assert.equal(shortLocation("Remote (Albania, Algeria, Angola, Argent"), "Remote (4 countries)");
  assert.equal(shortLocation("Remote (Worldwide)"), "Remote (Worldwide)");
  assert.equal(shortLocation("Dhaka, Bangladesh"), "Dhaka, Bangladesh");
  assert.equal(shortLocation(""), "");
  assert.equal(shortLocation("BD"), "Bangladesh");
});

test("each company keeps one badge colour", async () => {
  const { companyHue } = await import("./jobmeta.js");
  assert.equal(companyHue("Banglalink"), companyHue(" banglalink "));
  assert.ok(Number.isInteger(companyHue("")));
  const hues = new Set(["Banglalink", "Inforisen", "Bashundhara Group", "BRAC Bank PLC", "Nagad Limited"].map(companyHue));
  assert.ok(hues.size >= 3);
});

test("the Matches summary counts the best match, this week's posts and applications to act on", async () => {
  const { feedSummary } = await import("./jobmeta.js");
  const match = (score, created_at) => ({ overall_score: score, job: { created_at } });
  const matches = [match(80, "2026-11-25T10:00:00"), match(88, "2026-11-10T10:00:00"), match(70, null)];
  const entries = [{ id: 1, due: true }, { id: 2, due: false }];
  const summary = feedSummary(matches, entries, (e) => e.due, NOW);
  assert.equal(summary.best.overall_score, 88);
  assert.equal(summary.fresh, 1);
  assert.equal(summary.toDo, 1);
  assert.equal(feedSummary([], [], () => true, NOW).best, null);
});

test("bullets in a one-line posting go on their own lines", async () => {
  const { readableDescription } = await import("./jobmeta.js");
  assert.equal(readableDescription("Intro. • First • Second"), "Intro.\n• First\n• Second");
  assert.equal(readableDescription("• Only"), "• Only");
  assert.equal(readableDescription(""), "");
});

test("only http(s) apply links are rendered", () => {
  assert.equal(safeHttpUrl("https://example.com/apply"), "https://example.com/apply");
  assert.equal(safeHttpUrl("javascript:alert(1)"), "");
  assert.equal(safeHttpUrl("JaVaScRiPt:alert(1)"), "");
  assert.equal(safeHttpUrl("data:text/html,x"), "");
  assert.equal(safeHttpUrl("//example.com"), "");
  assert.equal(safeHttpUrl(""), "");
});
