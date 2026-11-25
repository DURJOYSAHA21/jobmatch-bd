import { deadlineInfo } from "../deadline";

const TONE_STYLE = {
  closed: "bg-surface2 text-muted border-line line-through decoration-muted/60",
  urgent: "bg-coral/10 text-coral border-coral/30",
  soon: "bg-amber/10 text-amber border-amber/30",
  normal: "bg-surface2 text-muted border-line",
};

export default function DeadlineBadge({ deadline }) {
  const info = deadlineInfo(deadline);
  if (!info) return null;
  return (
    <span
      title={`Deadline: ${deadline}`}
      className={`inline-flex items-center gap-1 text-[11px] font-mono px-2 py-0.5 rounded-pill border ${TONE_STYLE[info.tone]}`}
    >
      ⏳ {info.label}
    </span>
  );
}
