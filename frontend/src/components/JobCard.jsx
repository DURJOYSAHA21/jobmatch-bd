import { useState } from "react";

import { CompanyAvatar, JobActions, JobFacts, ScoreRing, scoreTone } from "./JobBits";
import Icon from "./Icon";

const BREAKDOWN_LABELS = {
  semantic_similarity: "Semantic similarity",
  skill_overlap: "Skill overlap",
  education_match: "Education",
  experience_match: "Experience",
  location_match: "Location",
};

const BAR = { teal: "bg-teal", amber: "bg-amber", coral: "bg-coral" };

export { APPLIED_STAGES } from "./JobBits";

// `flat`: inside a list row, which shows the title. `pane`: the split view's detail pane.
export default function JobCard({ match, onShortlist, shortlistStatus, onTailor = null, flat = false, pane = false }) {
  const [expanded, setExpanded] = useState(false);
  const { job, overall_score, breakdown, matched_skills, missing_skills, explanation } = match;

  return (
    <div
      className={
        flat
          ? "flex flex-col gap-3"
          : pane
            ? "flex flex-col gap-4"
            : "bg-surface border border-line rounded-[14px] p-4 sm:p-5 flex flex-col gap-3 shadow-sm shadow-ink/5 hover:border-muted/40 transition-colors animate-slide-up"
      }
    >
      {/* Title row */}
      {!flat && (
        <div className="flex items-start gap-3">
          <CompanyAvatar company={job.company} />
          <div className="min-w-0 flex-1">
            <h3 className={`${pane ? "text-lg" : "text-[15px]"} font-semibold text-ink leading-snug`}>{job.title}</h3>
            <p className="text-sm text-muted mt-0.5 truncate">{job.company}</p>
          </div>
          <ScoreRing score={overall_score} />
        </div>
      )}

      <JobFacts job={job} />

      {/* Skill tags */}
      {(matched_skills.length > 0 || missing_skills.length > 0) && (
        <div className="flex flex-wrap gap-1.5">
          {matched_skills.map((skill) => (
            <span key={skill} className="text-xs font-mono px-2 py-0.5 rounded-pill bg-teal/10 text-teal">
              <Icon name="check" className="w-3 h-3 inline -mt-0.5 mr-0.5" />
              {skill}
            </span>
          ))}
          {missing_skills.map((skill) => (
            <span
              key={skill}
              title="Asked for in this job, not in your profile"
              className="text-xs font-mono px-2 py-0.5 rounded-pill bg-coral/10 text-coral"
            >
              {skill}
            </span>
          ))}
        </div>
      )}

      <p className="text-sm text-muted leading-relaxed">{explanation}</p>

      {expanded && (
        <div className="flex flex-col gap-2.5 border-t border-line pt-3 animate-fade-in">
          {Object.entries(breakdown).map(([key, value]) => (
            <div key={key} className="flex items-center gap-3">
              <span className="text-xs text-muted w-36 shrink-0">{BREAKDOWN_LABELS[key]}</span>
              <div className="flex-1 h-1.5 bg-surface2 rounded-pill overflow-hidden">
                <div
                  className={`h-full rounded-pill score-fill ${BAR[scoreTone(value)]}`}
                  style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
                />
              </div>
              <span className="font-mono text-xs text-muted w-9 text-right">{Math.round(value)}</span>
            </div>
          ))}
        </div>
      )}

      <JobActions
        job={job}
        status={shortlistStatus}
        onApplied={() => onShortlist(job.id, "applied")}
        onShortlist={() => onShortlist(job.id, "shortlisted")}
        onNotInterested={() => onShortlist(job.id, "not_interested")}
        onTailor={onTailor}
      >
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
          className="text-xs text-muted hover:text-ink ml-auto underline decoration-line underline-offset-4 transition-colors"
        >
          {expanded ? "Hide score ↑" : "Why this score ↓"}
        </button>
      </JobActions>
    </div>
  );
}
