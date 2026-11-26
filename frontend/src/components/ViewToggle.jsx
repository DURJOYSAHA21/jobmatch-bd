import { useState } from "react";

const VIEW_KEY = "jobmatch-bd:job-view";

// "cards" (full details) or "list" (one row per job), remembered per browser.
export function useJobView() {
  const [view, setView] = useState(() => {
    try {
      return localStorage.getItem(VIEW_KEY) === "list" ? "list" : "cards";
    } catch {
      return "cards";
    }
  });
  const choose = (next) => {
    setView(next);
    try {
      localStorage.setItem(VIEW_KEY, next);
    } catch {
      // Storage blocked: the choice still holds for this visit.
    }
  };
  return [view, choose];
}

const OPTIONS = [
  { key: "cards", label: "Cards", icon: "▦" },
  { key: "list", label: "List", icon: "☰" },
];

export default function ViewToggle({ view, onChange }) {
  return (
    <div role="group" aria-label="Job view" className="inline-flex p-0.5 rounded-card border border-line bg-surface">
      {OPTIONS.map((o) => (
        <button
          key={o.key}
          type="button"
          aria-pressed={view === o.key}
          onClick={() => onChange(o.key)}
          className={`text-xs px-2.5 py-1 rounded-[7px] flex items-center gap-1 transition-colors ${
            view === o.key ? "bg-surface2 text-ink font-medium" : "text-muted hover:text-ink"
          }`}
        >
          <span aria-hidden="true">{o.icon}</span>
          {o.label}
        </button>
      ))}
    </div>
  );
}
