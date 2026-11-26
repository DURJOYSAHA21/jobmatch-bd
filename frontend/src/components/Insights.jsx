import { useEffect, useState } from "react";

import { api } from "../api";
import { JOB_TYPE_LABEL, WORK_MODE_LABEL } from "../filters";

const EXPERIENCE_LABEL = {
  0: "Freshers welcome",
  "1-2": "1–2 years",
  "3-5": "3–5 years",
  "6+": "6+ years",
};

export default function Insights({ profile }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.getInsights().then(setData).catch((err) => setError(err.message));
  }, []);

  if (error) return <p className="text-sm text-coral text-center py-10">{error}</p>;
  if (!data) {
    return (
      <div className="flex flex-col items-center py-16 animate-fade-in">
        <div className="w-10 h-10 mb-4 border-2 border-line border-t-amber rounded-full animate-spin-slow"></div>
        <p className="text-sm text-muted">Counting what employers ask for...</p>
      </div>
    );
  }
  if (data.open_jobs === 0) {
    return <p className="text-sm text-muted text-center py-16">No open jobs yet. Fetch some from the Matches tab.</p>;
  }

  const mine = new Set(
    (profile?.skills || "")
      .split(",")
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean)
  );
  const total = data.open_jobs;
  const stated = (counts) => total - (counts.not_stated || 0);
  const rows = (counts, labels) => [
    ...Object.entries(labels).map(([key, label]) => ({ name: label, count: counts[key] || 0 })),
    { name: "Doesn't say", count: counts.not_stated || 0, muted: true },
  ];

  return (
    <div className="animate-fade-in flex flex-col gap-5">
      <div>
        <h2 className="text-base font-semibold text-ink">Job market right now</h2>
        <p className="text-xs text-muted mt-0.5">
          From the {total} open jobs in JobMatch BD. Updates every time new jobs are fetched.
        </p>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
        <Stat label="Open jobs" value={total} />
        <Stat label="New in the last 7 days" value={data.new_this_week} />
        <Stat
          label="Remote or hybrid"
          value={data.work_modes.remote + data.work_modes.hybrid}
          note={`of ${stated(data.work_modes)} that say`}
        />
      </div>

      <Panel
        title="Most wanted skills"
        note="How many open jobs mention each skill."
        legend={
          mine.size > 0 && (
            <div className="flex items-center gap-3 text-[11px] text-muted">
              <Swatch className="bg-chart-have" /> On your profile
              <Swatch className="bg-chart-bar" /> Not on your profile
            </div>
          )
        }
      >
        <Bars
          rows={data.top_skills.map((s) => ({ ...s, have: mine.has(s.name.toLowerCase()) }))}
          total={total}
          markHave={mine.size > 0}
        />
      </Panel>

      <div className="grid gap-5 sm:grid-cols-2">
        <Panel title="Where the jobs are">
          <Bars rows={data.top_locations} total={total} />
        </Panel>
        <Panel title="Remote or office">
          <Bars rows={rows(data.work_modes, WORK_MODE_LABEL)} total={total} />
        </Panel>
        <Panel title="Job type">
          <Bars rows={rows(data.job_types, JOB_TYPE_LABEL)} total={total} />
        </Panel>
        <Panel title="Experience asked for">
          <Bars rows={rows(data.experience, EXPERIENCE_LABEL)} total={total} />
        </Panel>
      </div>

      <p className="text-[11px] text-muted leading-relaxed">
        Remote, job type and experience are read from each job's text; many postings don't say, so those show under
        "Doesn't say".
      </p>
    </div>
  );
}

function Stat({ label, value, note }) {
  return (
    <div className="bg-surface border border-line rounded-[14px] p-4">
      <p className="text-2xl font-semibold text-ink font-mono leading-none">{value}</p>
      <p className="text-xs text-muted mt-2">
        {label}
        {note && <span className="block text-[11px] opacity-80">{note}</span>}
      </p>
    </div>
  );
}

function Panel({ title, note, legend, children }) {
  return (
    <section className="bg-surface border border-line rounded-[14px] p-4 sm:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3">
        <div>
          <h3 className="text-sm font-semibold text-ink">{title}</h3>
          {note && <p className="text-[11px] text-muted">{note}</p>}
        </div>
        {legend}
      </div>
      {children}
    </section>
  );
}

function Swatch({ className }) {
  return <span aria-hidden="true" className={`inline-block w-2.5 h-2.5 rounded-[3px] ${className}`} />;
}

// Horizontal bars, one per row, with the name and count as text beside them.
function Bars({ rows, total, markHave = false }) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  return (
    <ul className="flex flex-col gap-2">
      {rows.map((row) => {
        const pct = Math.round((row.count / total) * 100);
        const color = row.muted ? "bg-muted/40" : markHave && row.have ? "bg-chart-have" : "bg-chart-bar";
        return (
          <li
            key={row.name}
            className="grid grid-cols-[minmax(6rem,9rem)_1fr_3.5rem] items-center gap-3 rounded-[6px] hover:bg-surface2/60 px-1 -mx-1"
            title={`${row.name}: ${row.count} of ${total} open jobs (${pct}%)`}
          >
            <span className={`text-xs truncate ${row.muted ? "text-muted" : "text-ink"}`}>
              {markHave && row.have && <span className="sr-only">On your profile: </span>}
              {row.name}
            </span>
            <span className="h-2 bg-surface2 rounded-r-[4px] overflow-hidden">
              <span
                className={`block h-full rounded-r-[4px] ${color}`}
                style={{ width: `${(row.count / max) * 100}%` }}
              />
            </span>
            <span className="text-xs text-muted font-mono text-right">{row.count}</span>
          </li>
        );
      })}
    </ul>
  );
}
