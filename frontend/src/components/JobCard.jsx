import { useState } from "react";

import { attribution, sourceName } from "../jobmeta";
import { CompanyAvatar, JobFacts, ScoreRing, scoreTone } from "./JobBits";

const BREAKDOWN_LABELS = {
  semantic_similarity: "Semantic similarity",
  skill_overlap: "Skill overlap",
  education_match: "Education",
  experience_match: "Experience",
  location_match: "Location",
};

const BAR = { teal: "bg-teal", amber: "bg-amber", coral: "bg-coral" };

// Stages that mean the person already applied (tracked under Applications).
export const APPLIED_STAGES = { applied: "Applied", interview: "Interview", offer: "Offer", rejected: "Rejected" };

export default function JobCard({ match, onShortlist, shortlistStatus, onTailor = null, flat = false }) {
  const [expanded, setExpanded] = useState(false);
  const { job, overall_score, breakdown, matched_skills, missing_skills, explanation } = match;
  const applyUrl = job.apply_url || job.source_url;
  const site = sourceName(applyUrl);
  const via = attribution(job);

  return (
    <div
      className={
        flat
          ? "flex flex-col gap-3"
          : "bg-surface border border-line rounded-[14px] p-4 sm:p-5 flex flex-col gap-3 shadow-sm shadow-ink/5 hover:border-muted/40 transition-colors animate-slide-up"
      }
    >
      {/* Title row */}
      {!flat && (
        <div className="flex items-start gap-3">
          <CompanyAvatar company={job.company} />
          <div className="min-w-0 flex-1">
            <h3 className="text-[15px] font-semibold text-ink leading-snug">{job.title}</h3>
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
              ✓ {skill}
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

      {/* Actions */}
      <div className="flex flex-wrap items-center gap-2 pt-1">
        {applyUrl && (
          <a
            href={applyUrl}
            target="_blank"
            rel="noreferrer"
            className="text-xs font-semibold px-3.5 py-1.5 rounded-card bg-amber text-base hover:bg-amber-dim transition-colors"
          >
            Apply{site ? ` on ${site}` : ""} ↗
          </a>
        )}
        {via && (
          // A followed link that sends the referrer: Remote OK's terms ask for both.
          <a href={via.url} target="_blank" rel="noopener" className="text-xs text-muted underline underline-offset-4 hover:text-ink">
            via {via.name}
          </a>
        )}
        {APPLIED_STAGES[shortlistStatus] ? (
          <span className="text-xs font-medium px-3 py-1.5 rounded-card bg-teal/10 text-teal">
            ✓ {APPLIED_STAGES[shortlistStatus]} · see Applications
          </span>
        ) : (
          <>
        <button
          type="button"
          onClick={() => onShortlist(job.id, "applied")}
          title="Applied on the job's site? Track it under Applications."
          className="text-xs font-medium px-3 py-1.5 rounded-card border border-line text-muted hover:text-ink hover:border-ink transition-colors"
        >
          ✓ Mark as applied
        </button>
        <button
          type="button"
          onClick={() => onShortlist(job.id, "shortlisted")}
          aria-pressed={shortlistStatus === "shortlisted"}
          className={`text-xs font-medium px-3 py-1.5 rounded-card border transition-colors ${
            shortlistStatus === "shortlisted"
              ? "border-amber/50 text-amber bg-amber/10"
              : "border-line text-muted hover:text-ink hover:border-ink"
          }`}
        >
          {shortlistStatus === "shortlisted" ? "⭐ Shortlisted" : "☆ Shortlist"}
        </button>
        <button
          type="button"
          onClick={() => onShortlist(job.id, "not_interested")}
          aria-pressed={shortlistStatus === "not_interested"}
          className={`text-xs font-medium px-3 py-1.5 rounded-card border transition-colors ${
            shortlistStatus === "not_interested"
              ? "border-coral/50 text-coral bg-coral/5"
              : "border-line text-muted hover:text-ink hover:border-ink"
          }`}
        >
          Not interested
        </button>
          </>
        )}
        {onTailor && job.description && (
          <button
            type="button"
            onClick={() => onTailor(job)}
            className="text-xs font-medium px-3 py-1.5 rounded-card border border-line text-muted hover:text-ink hover:border-ink transition-colors"
          >
            ✎ Tailor my CV
          </button>
        )}
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
          className="text-xs text-muted hover:text-ink ml-auto underline decoration-line underline-offset-4 transition-colors"
        >
          {expanded ? "Hide score ↑" : "Why this score ↓"}
        </button>
      </div>
    </div>
  );
}
