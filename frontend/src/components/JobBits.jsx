// Pieces shared by the job card, the list row and All Jobs.
import { JOB_TYPE_LABEL, WORK_MODE_LABEL } from "../filters";
import { companyInitial, postedAgo, shortLocation } from "../jobmeta";
import DeadlineBadge from "./DeadlineBadge";

export function scoreTone(score) {
  if (score >= 75) return "teal";
  if (score >= 50) return "amber";
  return "coral";
}

const TONE_TEXT = { teal: "text-teal", amber: "text-amber", coral: "text-coral" };
const TONE_PILL = {
  teal: "text-teal bg-teal/10",
  amber: "text-amber bg-amber/10",
  coral: "text-coral bg-coral/10",
};

export function CompanyAvatar({ company, small = false }) {
  return (
    <div
      aria-hidden="true"
      className={`${small ? "w-8 h-8 text-xs" : "w-10 h-10 text-sm"} shrink-0 rounded-[10px] bg-surface2 border border-line flex items-center justify-center font-semibold text-muted`}
    >
      {companyInitial(company)}
    </div>
  );
}

// Match score as a ring that fills to the percentage.
export function ScoreRing({ score }) {
  const value = Math.min(100, Math.max(0, score));
  const r = 23;
  const circumference = 2 * Math.PI * r;
  return (
    <div
      className={`relative w-14 h-14 shrink-0 ${TONE_TEXT[scoreTone(score)]}`}
      title={`${Math.round(score)}% match`}
    >
      <svg viewBox="0 0 56 56" className="w-full h-full -rotate-90" aria-hidden="true">
        <circle cx="28" cy="28" r={r} fill="none" strokeWidth="5" className="stroke-surface2" />
        <circle
          cx="28"
          cy="28"
          r={r}
          fill="none"
          strokeWidth="5"
          strokeLinecap="round"
          stroke="currentColor"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - value / 100)}
          className="transition-[stroke-dashoffset] duration-500"
        />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center font-mono font-bold text-sm">
        {Math.round(score)}
        <span className="sr-only">% match</span>
      </span>
    </div>
  );
}

export function ScorePill({ score }) {
  return (
    <span
      className={`font-mono font-bold text-sm px-2 py-0.5 rounded-[8px] shrink-0 ${TONE_PILL[scoreTone(score)]}`}
      title={`${Math.round(score)}% match`}
    >
      {Math.round(score)}
    </span>
  );
}

export function yearsLabel(years) {
  if (years === 0) return "Freshers welcome";
  return `${years}+ yrs experience`;
}

// Location, work mode, type, experience, posting age and deadline as small chips.
export function JobFacts({ job }) {
  const posted = postedAgo(job.created_at);
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {job.location && <Chip>📍 {shortLocation(job.location)}</Chip>}
      {job.work_mode && <Chip>{job.work_mode === "remote" ? "🏠" : "🏢"} {WORK_MODE_LABEL[job.work_mode]}</Chip>}
      {job.job_type && <Chip>💼 {JOB_TYPE_LABEL[job.job_type]}</Chip>}
      {job.min_years != null && <Chip>🎓 {yearsLabel(job.min_years)}</Chip>}
      {posted && <Chip>🕒 {posted}</Chip>}
      <DeadlineBadge deadline={job.deadline} />
    </div>
  );
}

function Chip({ children }) {
  return (
    <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-pill bg-surface2 text-muted">
      {children}
    </span>
  );
}
