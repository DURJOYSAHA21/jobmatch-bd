import { useState } from "react";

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
