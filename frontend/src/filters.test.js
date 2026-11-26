import assert from "node:assert/strict";
import { test } from "node:test";

import { activeCount, applicationHint, filterQuery, savedFilters } from "./filters.js";

test("only filters that are set go in the query string", () => {
  assert.equal(filterQuery({ q: "", work_mode: "remote", max_years: 2, min_score: null }), "work_mode=remote&max_years=2");
  assert.equal(filterQuery({}), "");
  assert.equal(filterQuery({ q: "  react dev " }), "q=react+dev");
});

test("the query can leave out the score for All Jobs", () => {
  assert.equal(filterQuery({ min_score: 60, job_type: "internship" }, { withScore: false }), "job_type=internship");
});

test("count of active filters for the button badge", () => {
  assert.equal(activeCount({ q: "", location: "Dhaka", work_mode: null, max_years: 0 }), 2);
  assert.equal(activeCount({}), 0);
});

test("saved filters from the profile fill in blanks", () => {
  assert.deepEqual(savedFilters({ job_filters: { work_mode: "remote", q: "" } }), {
    q: "", location: "", work_mode: "remote", job_type: "", max_years: "", posted_within_days: "", min_score: "",
  });
  assert.equal(savedFilters(null).work_mode, "");
});

const TODAY = "2026-11-26";

test("hint for a next step today or tomorrow", () => {
  assert.deepEqual(applicationHint({ status: "interview", next_step: "Interview", next_step_date: "2026-11-27" }, TODAY), {
    text: "Tomorrow: Interview",
    tone: "urgent",
  });
  assert.equal(applicationHint({ status: "applied", next_step_date: TODAY }, TODAY).text, "Today: next step");
  assert.equal(applicationHint({ status: "applied", next_step: "Call", next_step_date: "2026-12-01" }, TODAY).text, "Call in 5 days");
});

test("a missed next step says so", () => {
  assert.deepEqual(applicationHint({ status: "applied", next_step: "Call", next_step_date: "2026-11-20" }, TODAY), {
    text: "Call was 6 days ago: update it?",
    tone: "soon",
  });
});

test("nudge to follow up two weeks after applying", () => {
  const hint = applicationHint({ status: "applied", applied_at: "2026-11-10T08:00:00" }, TODAY);
  assert.equal(hint.text, "Applied 16 days ago, no news: follow up?");
  assert.equal(applicationHint({ status: "applied", applied_at: "2026-11-20T08:00:00" }, TODAY), null);
  assert.equal(applicationHint({ status: "interview", applied_at: "2026-11-01T08:00:00" }, TODAY), null);
});

test("finished applications get no hint", () => {
  assert.equal(applicationHint({ status: "rejected", next_step_date: TODAY }, TODAY), null);
});
