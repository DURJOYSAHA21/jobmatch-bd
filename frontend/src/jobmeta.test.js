import assert from "node:assert/strict";
import { test } from "node:test";

import { companyInitial, postedAgo, sourceName } from "./jobmeta.js";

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
