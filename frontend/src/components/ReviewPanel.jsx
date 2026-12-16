// The AI's wording changes in a tailored CV (backend/app/tailor.py records them), each as a word diff with
// Accept / Reject. Shown until every change has a decision.

const btn =
  "text-xs px-2 py-1 rounded-card border border-line text-muted hover:text-ink hover:border-ink " +
  "disabled:opacity-40 disabled:hover:border-line";

function Diff({ ops }) {
  return (
    <p className="text-sm text-ink leading-relaxed">
      {ops.map((op, i) => {
        if (op.op === "delete") {
          return (
            <del key={i} className="text-coral line-through" aria-label={`removed: ${op.text}`}>
              {op.text}
            </del>
          );
        }
        if (op.op === "insert") {
          return (
            <ins key={i} className="no-underline bg-amber/20 rounded-sm" aria-label={`added: ${op.text}`}>
              {op.text}
            </ins>
          );
        }
        return <span key={i}>{op.text}</span>;
      })}
    </p>
  );
}

export default function ReviewPanel({ review, busy, onDecide, onAcceptAll }) {
  const pending = review.filter((c) => c.status === "pending");
  if (pending.length === 0) return null;
  return (
    <section
      className="bg-surface border border-line rounded-card p-4 flex flex-col gap-3 print:hidden"
      aria-label="AI changes to review"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">
          Review the AI's changes ({pending.length} left)
        </h3>
        <button type="button" className={btn} disabled={busy} onClick={onAcceptAll}>
          Accept all
        </button>
      </div>
      <p className="text-xs text-muted">Reject puts your original wording back.</p>
      <ul className="flex flex-col gap-3">
        {pending.map((change) => (
          <li key={change.id} className="flex flex-col gap-1.5 border-t border-line pt-3">
            <span className="text-xs text-muted">{change.kind === "summary" ? "Summary" : change.where}</span>
            <Diff ops={change.diff} />
            <div className="flex gap-2">
              <button type="button" className={btn} disabled={busy} onClick={() => onDecide(change, "accepted")}>
                Accept
              </button>
              <button type="button" className={btn} disabled={busy} onClick={() => onDecide(change, "rejected")}>
                Reject
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
