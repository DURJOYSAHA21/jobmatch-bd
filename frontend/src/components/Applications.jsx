import { useEffect, useState } from "react";

import { api } from "../api";
import { todayInDhaka } from "../deadline";
import { applicationHint } from "../filters";
import { attribution, safeHttpUrl, shortLocation, sourceName } from "../jobmeta";
import DeadlineBadge from "./DeadlineBadge";
import Icon from "./Icon";
import { CompanyAvatar } from "./JobBits";

// "saved" is the old default status; it shows with shortlisted jobs.
const STAGES = [
  { key: "shortlisted", label: "Saved", match: ["shortlisted", "saved"] },
  { key: "applied", label: "Applied", match: ["applied"] },
  { key: "interview", label: "Interview", match: ["interview"] },
  { key: "offer", label: "Offer", match: ["offer"] },
  { key: "rejected", label: "Rejected", match: ["rejected"] },
];
const STAGE_OF = Object.fromEntries(STAGES.flatMap((s) => s.match.map((m) => [m, s])));
const STAGE_STYLE = {
  shortlisted: "text-amber bg-amber/10",
  applied: "text-ink bg-surface2",
  interview: "text-teal bg-teal/10",
  offer: "text-teal bg-teal/15 font-semibold",
  rejected: "text-muted bg-surface2 line-through decoration-muted/50",
};
const HINT_STYLE = {
  urgent: "bg-coral/10 text-coral",
  soon: "bg-amber/10 text-amber",
  normal: "bg-surface2 text-muted",
};
const HINT_ORDER = { urgent: 0, soon: 1, normal: 2 };

function prettyDate(utcNaive) {
  return new Date(`${utcNaive}Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

export default function Applications({ profileId }) {
  const [entries, setEntries] = useState(null);
  const [error, setError] = useState(null);
  const [stage, setStage] = useState("all");
  const today = todayInDhaka();

  useEffect(() => {
    api
      .getShortlist(profileId)
      .then(setEntries)
      .catch((err) => setError(err.message));
  }, [profileId]);

  const save = async (id, changes) => {
    const before = entries;
    setEntries((list) => list.map((e) => (e.id === id ? { ...e, ...changes } : e)));
    try {
      const saved = await api.updateApplication(id, changes);
      setEntries((list) => list.map((e) => (e.id === id ? saved : e)));
      return true;
    } catch (err) {
      setEntries(before);
      setError(err.message);
      return false;
    }
  };

  if (error && entries === null) {
    return <p className="text-sm text-coral text-center py-10">{error}</p>;
  }
  if (entries === null) {
    return (
      <div className="flex flex-col items-center py-16 animate-fade-in">
        <div className="w-10 h-10 mb-4 border-2 border-line border-t-amber rounded-full animate-spin-slow"></div>
        <p className="text-sm text-muted">Loading your applications...</p>
      </div>
    );
  }

  // Not-interested jobs (and "Remove") drop out of the board.
  const tracked = entries.filter((e) => STAGE_OF[e.status]);

  if (tracked.length === 0) {
    return (
      <div className="text-center py-16 animate-fade-in">
        <div className="w-14 h-14 mx-auto mb-4 rounded-2xl bg-surface2 text-muted flex items-center justify-center">
          <Icon name="bookmark" className="w-6 h-6" />
        </div>
        <p className="text-sm font-semibold text-ink mb-1">Nothing tracked yet</p>
        <p className="text-sm text-muted max-w-sm mx-auto">
          Shortlist jobs you like. After you apply on the job's site, press "Mark as applied" and follow it here:
          interview dates, notes and reminders.
        </p>
      </div>
    );
  }

  const counts = Object.fromEntries(STAGES.map((s) => [s.key, tracked.filter((e) => STAGE_OF[e.status].key === s.key).length]));
  const shown = tracked
    .filter((e) => stage === "all" || STAGE_OF[e.status].key === stage)
    .map((e) => ({ entry: e, hint: applicationHint(e, today) }))
    .sort((a, b) => (HINT_ORDER[a.hint?.tone] ?? 3) - (HINT_ORDER[b.hint?.tone] ?? 3));

  return (
    <div className="animate-fade-in">
      <div className="mb-4">
        <h2 className="text-base font-semibold text-ink">Your Applications</h2>
        <p className="text-xs text-muted mt-0.5">
          You apply on each job's own site; track where every application stands here. With an alert email on your
          profile, you also get a reminder the day before a next step.
        </p>
      </div>

      <div className="flex flex-wrap gap-1.5 mb-5" role="group" aria-label="Show stage">
        {[{ key: "all", label: "All" }, ...STAGES].map((s) => (
          <button
            key={s.key}
            type="button"
            aria-pressed={stage === s.key}
            onClick={() => setStage(s.key)}
            className={`text-xs px-3 py-1.5 rounded-pill border transition-colors ${
              stage === s.key ? "border-amber/50 bg-amber/10 text-amber font-medium" : "border-line text-muted hover:text-ink"
            }`}
          >
            {s.label} <span className="font-mono opacity-80">{s.key === "all" ? tracked.length : counts[s.key]}</span>
          </button>
        ))}
      </div>

      {error && <p className="text-xs text-coral mb-3">{error}</p>}

      <div className="flex flex-col gap-3">
        {shown.map(({ entry, hint }) => (
          <ApplicationCard key={entry.id} entry={entry} hint={hint} onSave={save} />
        ))}
        {shown.length === 0 && <p className="text-sm text-muted text-center py-8">Nothing at this stage.</p>}
      </div>
    </div>
  );
}

function ApplicationCard({ entry, hint, onSave }) {
  const { job } = entry;
  const stage = STAGE_OF[entry.status];
  const [notes, setNotes] = useState(entry.notes);
  const [nextStep, setNextStep] = useState(entry.next_step);
  const [open, setOpen] = useState(Boolean(entry.notes || entry.next_step || entry.next_step_date));
  const applyUrl = safeHttpUrl(job.apply_url) || safeHttpUrl(job.source_url);
  const site = sourceName(applyUrl);
  const via = attribution(job);

  return (
    <div className="bg-surface border border-line rounded-[14px] p-4 flex flex-col gap-3 shadow-sm shadow-ink/5">
      <div className="flex items-start gap-3">
        <CompanyAvatar company={job.company} />
        <div className="min-w-0 flex-1">
          <h3 className="text-[15px] font-semibold text-ink leading-snug">{job.title}</h3>
          <p className="text-sm text-muted truncate">
            {job.company}
            {job.location && ` · ${shortLocation(job.location)}`}
          </p>
        </div>
        <select
          aria-label="Stage"
          value={stage.key}
          onChange={(e) => onSave(entry.id, { status: e.target.value })}
          className={`text-xs rounded-pill px-2.5 py-1 border-0 focus:outline-none focus:ring-1 focus:ring-amber ${STAGE_STYLE[stage.key]}`}
        >
          {STAGES.map((s) => (
            <option key={s.key} value={s.key}>
              {s.label}
            </option>
          ))}
        </select>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {hint && <span className={`text-[11px] font-medium px-2 py-0.5 rounded-pill ${HINT_STYLE[hint.tone]}`}>⏰ {hint.text}</span>}
        {entry.applied_at && (
          <span className="text-[11px] px-2 py-0.5 rounded-pill bg-surface2 text-muted">Applied {prettyDate(entry.applied_at)}</span>
        )}
        {!entry.applied_at && <DeadlineBadge deadline={job.deadline} />}
      </div>

      {open ? (
        <div className="grid gap-2 sm:grid-cols-[1fr_auto] border-t border-line pt-3">
          <input
            type="text"
            value={nextStep}
            maxLength={200}
            onChange={(e) => setNextStep(e.target.value)}
            onBlur={() => nextStep !== entry.next_step && onSave(entry.id, { next_step: nextStep })}
            placeholder="Next step, e.g. Interview at 3 PM"
            aria-label="Next step"
            className="text-sm"
          />
          <input
            type="date"
            value={entry.next_step_date || ""}
            onChange={(e) => onSave(entry.id, { next_step_date: e.target.value || null })}
            aria-label="Next step date"
            className="text-sm"
          />
          <textarea
            value={notes}
            maxLength={5000}
            rows={2}
            onChange={(e) => setNotes(e.target.value)}
            onBlur={() => notes !== entry.notes && onSave(entry.id, { notes })}
            placeholder="Notes: who you spoke to, salary, what to prepare..."
            aria-label="Notes"
            className="text-sm sm:col-span-2 resize-y"
          />
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="self-start text-xs text-muted hover:text-ink underline decoration-line underline-offset-4"
        >
          + Add notes or a next step
        </button>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {applyUrl && (
          <a
            href={applyUrl}
            target="_blank"
            rel="noreferrer"
            className={`text-xs font-medium px-3 py-1.5 rounded-card transition-colors ${
              entry.applied_at
                ? "border border-line text-muted hover:text-ink hover:border-ink"
                : "font-semibold bg-amber text-base hover:bg-amber-dim"
            }`}
          >
            {entry.applied_at ? "View posting" : `Apply${site ? ` on ${site}` : ""}`} ↗
          </a>
        )}
        {via && (
          <a href={via.url} target="_blank" rel="noopener" className="text-xs text-muted underline underline-offset-4 hover:text-ink">
            via {via.name}
          </a>
        )}
        {stage.key === "shortlisted" && (
          <button
            type="button"
            onClick={() => onSave(entry.id, { status: "applied" })}
            className="text-xs font-medium px-3 py-1.5 rounded-card border border-line text-muted hover:text-ink hover:border-ink transition-colors"
          >
            ✓ Mark as applied
          </button>
        )}
        <button
          type="button"
          onClick={() => onSave(entry.id, { status: "not_interested" })}
          className="text-xs text-muted hover:text-coral ml-auto underline decoration-line underline-offset-4"
          title="Removes it from this list"
        >
          Remove
        </button>
      </div>
    </div>
  );
}
