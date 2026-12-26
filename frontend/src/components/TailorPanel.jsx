import { useState } from "react";

import { api } from "../api";
import { lineDiff } from "../cvedit";

const input =
  "w-full bg-surface2 border border-line rounded-card px-2.5 py-1.5 text-sm text-ink " +
  "placeholder:text-muted/60 focus:outline-none focus:border-amber";
const smallBtn =
  "text-xs px-2 py-1 rounded-card border border-line text-muted hover:text-ink hover:border-ink disabled:opacity-30";
const primary =
  "bg-amber text-base font-semibold text-sm px-4 py-2 rounded-card hover:bg-amber-dim transition-colors disabled:opacity-60";

// Shown when the CV was tailored without AI: it is the person's own text, reordered for the job.
const NO_AI_NOTES = {
  no_ai: "AI rewriting is off on this site, so we reordered your CV for this job. The wording is all yours.",
  no_consent: "Without AI, we reordered your CV for this job. The wording is all yours.",
  quota: "You've used today's 3 AI rewrites, so we reordered your CV for this job. The wording is all yours.",
  ai_failed: "The AI couldn't answer just now, so we reordered your CV for this job. The wording is all yours.",
};

/** Pick a job (one from our list, pasted text or a link) and tailor the base CV to it. */
export default function TailorPanel({ profile, job, onClearJob, onTailored, onProfileChange }) {
  const [mode, setMode] = useState("text");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [askConsent, setAskConsent] = useState(false);

  const body = job ? { job_id: job.id } : mode === "text" ? { text } : { url };
  const ready = job || (mode === "text" ? text.trim() : url.trim());

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.tailorCV(profile.id, body);
      onTailored(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const start = () => {
    if (profile.ai_available && !profile.ai_consent_at) setAskConsent(true);
    else run();
  };

  const answerConsent = async (agree) => {
    setAskConsent(false);
    if (agree) {
      try {
        await api.giveAIConsent(profile.id);
        onProfileChange(await api.getProfile(profile.id));
      } catch (err) {
        setError(err.message);
        return;
      }
    }
    run();
  };

  return (
    <div className="bg-surface border border-line rounded-card p-4 flex flex-col gap-3 print:hidden">
      <h2 className="text-sm font-semibold text-ink">Tailor your CV for a job</h2>
      {askConsent ? (
        <>
          <p className="text-sm text-muted leading-relaxed">
            If you agree, your CV and the job description are sent to our AI provider (Groq) to suggest a tailored
            version. Groq doesn't keep them or train on them. We ask only once. Without AI, we reorder your CV for the
            job and show what it asks for that your CV doesn't mention.
          </p>
          <div className="flex flex-wrap gap-3">
            <button type="button" className={primary} onClick={() => answerConsent(true)}>
              I agree, use AI
            </button>
            <button type="button" className={smallBtn} onClick={() => answerConsent(false)}>
              No AI
            </button>
          </div>
        </>
      ) : (
        <>
          {job ? (
            <p className="text-sm text-ink">
              For <strong>{job.title}</strong> at {job.company}{" "}
              <button type="button" className={smallBtn} onClick={onClearJob}>
                Use another job
              </button>
            </p>
          ) : (
            <>
              <div className="flex gap-2" role="tablist">
                {[["text", "Paste the job"], ["url", "Job link"]].map(([key, label]) => (
                  <button key={key} type="button" role="tab" aria-selected={mode === key} onClick={() => setMode(key)}
                    className={`${smallBtn} ${mode === key ? "border-amber text-ink" : ""}`}>
                    {label}
                  </button>
                ))}
              </div>
              {mode === "text" ? (
                <textarea className={`${input} min-h-32`} maxLength={20000} value={text}
                  aria-label="Job description" placeholder="Paste the whole job description here"
                  onChange={(e) => setText(e.target.value)} />
              ) : (
                <input className={input} type="url" maxLength={2000} value={url} aria-label="Job link"
                  placeholder="https://… (Greenhouse, Lever, Ashby or a company careers page)"
                  onChange={(e) => setUrl(e.target.value)} />
              )}
            </>
          )}
          <div>
            <button type="button" className={primary} disabled={busy || !ready} onClick={start}>
              {busy ? "Tailoring… (up to 30 s)" : "Tailor my CV"}
            </button>
          </div>
        </>
      )}
      {error && <p className="text-sm text-coral">{error}</p>}
    </div>
  );
}

function Keywords({ words, onAdd }) {
  if (!words.length) return <p className="text-xs text-muted">Nothing obvious is missing.</p>;
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-xs text-muted">Add these only if they are true for you:</p>
      <div className="flex flex-wrap gap-1.5">
        {words.map((w) =>
          onAdd ? (
            <button key={w} type="button" className={smallBtn} onClick={() => onAdd(w)} title={`Add ${w} to your skills`}>
              + {w}
            </button>
          ) : (
            <span key={w} className="text-xs px-2 py-1 rounded-card border border-line text-muted">
              {w}
            </span>
          ),
        )}
      </div>
    </div>
  );
}

/** Shown above a freshly tailored CV: score change, what changed, missing keywords, compare with the base CV. */
export function TailorResult({ result, base, data, onAdd }) {
  const [compare, setCompare] = useState(false);
  const diff = compare ? lineDiff(base, data) : null;
  return (
    <div className="bg-surface border border-line rounded-card p-4 flex flex-col gap-3 print:hidden">
      <p className="text-sm text-ink">
        {Math.round(result.score_after) === Math.round(result.score_before) ? (
          // A reorder or a reworded line doesn't change which skills the CV states, so the score can't move:
          // say so, instead of a bare "74 → 74" that looks like nothing happened.
          <>
            Match score stays <strong>{Math.round(result.score_after)}</strong>: the order and wording changed, not
            the skills your CV states. Adding a true skill from the list below would raise it.{" "}
          </>
        ) : (
          <>
            Match score: {Math.round(result.score_before)} → <strong>{Math.round(result.score_after)}</strong>.{" "}
          </>
        )}
        {result.ai_used
          ? "Check every line before you send it: AI can make mistakes."
          : NO_AI_NOTES[result.reason] ?? NO_AI_NOTES.no_ai}
      </p>
      {result.changes.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-muted">
          {result.changes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
      <Keywords words={result.missing_keywords} onAdd={onAdd} />
      <div>
        <button type="button" className={smallBtn} onClick={() => setCompare((v) => !v)} aria-expanded={compare}>
          {compare ? "Hide comparison" : "Compare with my CV"}
        </button>
      </div>
      {diff && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          {[["Your CV", diff.before, "bg-coral/10"], ["Tailored", diff.after, "bg-teal/10"]].map(([label, lines, mark]) => (
            <div key={label}>
              <p className="font-semibold text-ink mb-1">{label}</p>
              {lines.map((l, i) => (
                <p key={i} className={`px-1 ${l.changed ? `${mark} text-ink` : "text-muted"}`}>
                  {l.text}
                </p>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
