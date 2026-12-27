import { useEffect, useState } from "react";

import { deadlineInfo } from "../deadline";
import { shortLocation } from "../jobmeta";
import { CompanyAvatar, ScorePill } from "./JobBits";

// One line per job for fast scanning. Tapping the row opens `children`
// (the full details) underneath it.
export default function JobRow({ job, score, children }) {
  const [open, setOpen] = useState(false);
  const deadline = deadlineInfo(job.deadline);
  const meta = [job.company, shortLocation(job.location)].filter(Boolean).join(" · ");

  return (
    <div className="border-b border-line last:border-b-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="w-full flex items-center gap-3 px-3 sm:px-4 py-3 text-left hover:bg-surface2/50 transition-colors"
      >
        <CompanyAvatar company={job.company} small />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-ink truncate">{job.title}</p>
          <p className="text-xs text-muted truncate">
            {meta}
            {deadline && (
              <span className={deadline.tone === "urgent" ? "text-coral" : deadline.tone === "soon" ? "text-amber" : ""}>
                {meta && " · "}
                {deadline.label}
              </span>
            )}
          </p>
        </div>
        {score != null && <ScorePill score={score} />}
        <span className={`text-muted text-xs transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true">
          ▾
        </span>
      </button>
      {open && <div className="px-3 sm:px-4 pb-4 pl-[3.75rem] sm:pl-16 animate-fade-in">{children}</div>}
    </div>
  );
}

export function JobList({ children }) {
  return (
    <div className="bg-surface border border-line rounded-[14px] overflow-hidden shadow-sm shadow-ink/5">{children}</div>
  );
}

const WIDE = "(min-width: 1024px)";

// True on a computer-sized screen, where the list view becomes a split view.
export function useWide() {
  const [wide, setWide] = useState(() => typeof window !== "undefined" && window.matchMedia?.(WIDE).matches);
  useEffect(() => {
    const query = window.matchMedia?.(WIDE);
    if (!query) return undefined;
    const update = () => setWide(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return wide;
}

// Computer screens: the jobs on the left, the chosen one in full on the right (it stays in view
// while the list scrolls). `items` are { job, score }; `renderDetail(item)` draws the right side.
export function SplitView({ items, renderDetail }) {
  const [chosenId, setChosenId] = useState(null);
  // The chosen job can drop out when a filter changes: show the first one then.
  const chosen = items.find((i) => i.job.id === chosenId) || items[0];

  return (
    <div className="grid grid-cols-[minmax(0,5fr)_minmax(0,7fr)] gap-5 items-start">
      <JobList>
        {items.map((item) => {
          const { job, score } = item;
          const selected = item === chosen;
          const deadline = deadlineInfo(job.deadline);
          const meta = [job.company, shortLocation(job.location)].filter(Boolean).join(" · ");
          return (
            <button
              key={job.id}
              type="button"
              onClick={() => setChosenId(job.id)}
              aria-current={selected ? "true" : undefined}
              className={`w-full flex items-center gap-3 px-4 py-3 text-left border-b border-line last:border-b-0 border-l-[3px] transition-colors ${
                selected ? "bg-amber/[0.07] border-l-amber" : "border-l-transparent hover:bg-surface2/50"
              }`}
            >
              <CompanyAvatar company={job.company} small />
              <div className="min-w-0 flex-1">
                <p className={`text-sm font-semibold truncate ${selected ? "text-amber" : "text-ink"}`}>{job.title}</p>
                <p className="text-xs text-muted truncate">
                  {meta}
                  {deadline && (
                    <span className={deadline.tone === "urgent" ? "text-coral" : deadline.tone === "soon" ? "text-amber" : ""}>
                      {meta && " · "}
                      {deadline.label}
                    </span>
                  )}
                </p>
              </div>
              {score != null && <ScorePill score={score} />}
            </button>
          );
        })}
      </JobList>
      {chosen && (
        <aside
          aria-label={`Details: ${chosen.job.title}`}
          className="sticky top-4 max-h-[calc(100vh-2rem)] overflow-y-auto bg-surface border border-line rounded-[14px] p-5 shadow-sm shadow-ink/5"
        >
          <div key={chosen.job.id} className="animate-fade-in">
            {renderDetail(chosen)}
          </div>
        </aside>
      )}
    </div>
  );
}
