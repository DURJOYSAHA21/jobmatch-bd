import { useEffect, useState } from "react";

import { activeCount, JOB_TYPE_LABEL, WORK_MODE_LABEL } from "../filters";

const EXPERIENCE = [
  ["", "Any experience"],
  ["0", "Fresher (0 years)"],
  ["2", "Up to 2 years"],
  ["5", "Up to 5 years"],
];
const POSTED = [
  ["", "Any time"],
  ["1", "Last 24 hours"],
  ["3", "Last 3 days"],
  ["7", "Last 7 days"],
  ["30", "Last 30 days"],
];
const SCORE = [
  ["", "Any match score"],
  ["50", "50% match or better"],
  ["65", "65% or better"],
  ["80", "80% or better"],
];

// Text boxes wait for a pause in typing before the list reloads.
function useDebounced(value, delay = 400) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

export default function FilterBar({ value, onChange, withScore = false, withSearch = false, onSave, saveState }) {
  const [open, setOpen] = useState(activeCount(value) > 0);
  const [q, setQ] = useState(value.q);
  const [location, setLocation] = useState(value.location);
  const settledQ = useDebounced(q);
  const settledLocation = useDebounced(location);

  useEffect(() => {
    if (settledQ !== value.q || settledLocation !== value.location) {
      onChange({ ...value, q: settledQ, location: settledLocation });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settledQ, settledLocation]);

  const set = (key) => (e) => onChange({ ...value, [key]: e.target.value });
  const clear = () => {
    setQ("");
    setLocation("");
    onChange(Object.fromEntries(Object.keys(value).map((k) => [k, ""])));
  };
  const count = activeCount(withScore ? value : { ...value, min_score: "" });

  return (
    <div className="mb-5 flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {withSearch && (
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search by title, company, location or skill..."
            aria-label="Search jobs"
            className="flex-1 min-w-[12rem] text-sm"
          />
        )}
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          className={`text-xs font-medium px-3 py-2 rounded-card border transition-colors flex items-center gap-1.5 ${
            count ? "border-amber/50 text-amber bg-amber/10" : "border-line text-muted hover:text-ink hover:border-ink"
          }`}
        >
          ⚙ Filters{count ? ` (${count})` : ""}
        </button>
      </div>

      {open && (
        <div className="bg-surface border border-line rounded-[14px] p-3 sm:p-4 flex flex-col gap-3 animate-fade-in">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            <input
              type="text"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="City, e.g. Dhaka"
              aria-label="Location"
              className="text-sm"
            />
            <Select label="Work mode" value={value.work_mode} onChange={set("work_mode")}
              options={[["", "Remote or office"], ...Object.entries(WORK_MODE_LABEL)]} />
            <Select label="Job type" value={value.job_type} onChange={set("job_type")}
              options={[["", "Any job type"], ...Object.entries(JOB_TYPE_LABEL)]} />
            <Select label="Experience" value={String(value.max_years)} onChange={set("max_years")} options={EXPERIENCE} />
            <Select label="Posted" value={String(value.posted_within_days)} onChange={set("posted_within_days")} options={POSTED} />
            {withScore && (
              <Select label="Minimum match" value={String(value.min_score)} onChange={set("min_score")} options={SCORE} />
            )}
          </div>
          <p className="text-[11px] text-muted leading-relaxed">
            Work mode, job type and experience come from the job text. "Remote" and "Internship" only show jobs that say
            so; the experience limit keeps jobs that don't mention years.
          </p>
          <div className="flex flex-wrap items-center gap-3">
            {onSave && (
              <button
                type="button"
                onClick={onSave}
                disabled={saveState === "saving"}
                className="text-xs font-semibold px-3.5 py-1.5 rounded-card bg-amber text-base hover:bg-amber-dim transition-colors disabled:opacity-50"
              >
                {saveState === "saving" ? "Saving..." : "Save as my filters"}
              </button>
            )}
            {count > 0 && (
              <button type="button" onClick={clear} className="text-xs text-muted hover:text-ink underline decoration-line underline-offset-4">
                Clear filters
              </button>
            )}
            {saveState === "saved" && (
              <span className="text-xs text-teal">✓ Saved. New-job emails will follow these filters too.</span>
            )}
            {saveState && !["saving", "saved"].includes(saveState) && <span className="text-xs text-coral">{saveState}</span>}
          </div>
        </div>
      )}
    </div>
  );
}

function Select({ label, value, onChange, options }) {
  return (
    <select
      aria-label={label}
      value={value ?? ""}
      onChange={onChange}
      className="text-sm bg-surface2 border border-line rounded-card px-3 py-2 text-ink focus:outline-none focus:ring-1 focus:ring-amber focus:border-amber"
    >
      {options.map(([v, text]) => (
        <option key={v} value={v}>
          {text}
        </option>
      ))}
    </select>
  );
}
