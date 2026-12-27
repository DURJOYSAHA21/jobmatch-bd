import { useState } from "react";

import Icon from "./Icon";

const VIEW_KEY = "jobmatch-bd:job-view";

// "list" (one row per job; a split view on computers) or "cards" (full details), remembered per browser.
export function useJobView() {
  const [view, setView] = useState(() => {
    try {
      return localStorage.getItem(VIEW_KEY) === "cards" ? "cards" : "list";
    } catch {
      return "list";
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
  { key: "list", label: "List", icon: "rows" },
  { key: "cards", label: "Cards", icon: "grid" },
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
          <Icon name={o.icon} className="w-3.5 h-3.5" />
          {o.label}
        </button>
      ))}
    </div>
  );
}
