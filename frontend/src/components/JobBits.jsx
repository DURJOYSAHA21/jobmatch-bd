// Pieces shared by the job card, the list row and All Jobs.
import { JOB_TYPE_LABEL, WORK_MODE_LABEL } from "../filters";
import { attribution, companyHue, companyInitial, postedAgo, safeHttpUrl, shortLocation, sourceName } from "../jobmeta";
import DeadlineBadge from "./DeadlineBadge";
import Icon from "./Icon";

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

// The company's first letter on its own colour (index.css .company-badge sets the lightness per theme).
export function CompanyAvatar({ company, small = false }) {
  return (
    <div
      aria-hidden="true"
      style={{ "--hue": companyHue(company) }}
      className={`company-badge ${small ? "w-9 h-9 text-sm" : "w-11 h-11 text-base"} shrink-0 rounded-[10px] flex items-center justify-center font-semibold`}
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
      className={`font-mono font-bold text-base leading-none px-2.5 py-1.5 rounded-[9px] shrink-0 ${TONE_PILL[scoreTone(score)]}`}
      title={`${Math.round(score)}% match`}
    >
      {Math.round(score)}
      <span className="text-[10px] font-medium opacity-70">%</span>
      <span className="sr-only"> match</span>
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
      {job.location && <Chip icon="pin">{shortLocation(job.location)}</Chip>}
      {job.work_mode && <Chip icon={job.work_mode === "remote" ? "home" : "building"}>{WORK_MODE_LABEL[job.work_mode]}</Chip>}
      {job.job_type && <Chip icon="briefcase">{JOB_TYPE_LABEL[job.job_type]}</Chip>}
      {job.min_years != null && <Chip icon="cap">{yearsLabel(job.min_years)}</Chip>}
      {posted && <Chip icon="clock">{posted}</Chip>}
      <DeadlineBadge deadline={job.deadline} />
    </div>
  );
}

function Chip({ icon, children }) {
  return (
    <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-pill bg-surface2 text-muted">
      <Icon name={icon} className="w-3 h-3" />
      {children}
    </span>
  );
}

// Stages that mean the person already applied (tracked under Applications).
export const APPLIED_STAGES = { applied: "Applied", interview: "Interview", offer: "Offer", rejected: "Rejected" };

const BTN = {
  // Apply: the one filled button.
  primary: "font-semibold px-3.5 py-1.5 rounded-card bg-amber text-base hover:bg-amber-dim",
  // Tailor: the second thing to do, in the accent colour.
  accent: "font-medium px-3 py-1.5 rounded-card border border-amber/50 text-amber hover:bg-amber/10",
  // Track it: quiet until pressed.
  quiet: "font-medium px-2.5 py-1.5 rounded-card text-muted hover:text-ink hover:bg-surface2",
};

function ActionButton({ kind = "quiet", icon, pressedClass = "", className = "", children, ...props }) {
  return (
    <button
      type="button"
      className={`inline-flex items-center gap-1.5 text-xs transition-colors ${BTN[kind]} ${props["aria-pressed"] ? pressedClass : ""} ${className}`}
      {...props}
    >
      {icon && <Icon name={icon} className="w-3.5 h-3.5" />}
      {children}
    </button>
  );
}

// Apply and Tailor up front; marking applied, shortlisting and "Not interested" quieter beside them.
export function JobActions({ job, status, onApplied, onShortlist, onNotInterested, onTailor, children }) {
  const applyUrl = safeHttpUrl(job.apply_url) || safeHttpUrl(job.source_url);
  const site = sourceName(applyUrl);
  const via = attribution(job);
  const shortlisted = status === "shortlisted";
  return (
    <div className="flex flex-wrap items-center gap-2 pt-1">
      {applyUrl && (
        <a
          href={applyUrl}
          target="_blank"
          rel="noopener noreferrer"
          className={`inline-flex items-center gap-1.5 text-xs transition-colors ${BTN.primary}`}
        >
          Apply{site ? ` on ${site}` : ""}
          <Icon name="external" className="w-3.5 h-3.5" />
        </a>
      )}
      {onTailor && job.description && (
        <ActionButton kind="accent" icon="sparkle" onClick={() => onTailor(job)}>
          Tailor my CV
        </ActionButton>
      )}
      {via && (
        // A followed link that sends the referrer: Remote OK's terms ask for both.
        <a href={via.url} target="_blank" rel="noopener" className="text-xs text-muted underline underline-offset-4 hover:text-ink">
          via {via.name}
        </a>
      )}
      {APPLIED_STAGES[status] ? (
        <span className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-card bg-teal/10 text-teal">
          <Icon name="check" className="w-3.5 h-3.5" />
          {APPLIED_STAGES[status]} · see Applications
        </span>
      ) : (
        <>
          {onApplied && (
            <ActionButton icon="check" onClick={onApplied} title="Applied on the job's site? Track it under Applications.">
              Mark as applied
            </ActionButton>
          )}
          {onShortlist && (
            <ActionButton
              icon="star"
              onClick={onShortlist}
              aria-pressed={shortlisted}
              pressedClass="!text-amber bg-amber/10"
            >
              {shortlisted ? "Shortlisted" : "Shortlist"}
            </ActionButton>
          )}
          {onNotInterested && (
            <ActionButton
              icon="x"
              onClick={onNotInterested}
              aria-pressed={status === "not_interested"}
              pressedClass="!text-coral bg-coral/5"
            >
              Not interested
            </ActionButton>
          )}
        </>
      )}
      {children}
    </div>
  );
}
