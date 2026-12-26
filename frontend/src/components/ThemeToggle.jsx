import { useState } from "react";

import { applyTheme, currentTheme, nextTheme } from "../theme";
import Icon from "./Icon";

// Light / dark switch for the top bar. index.html already picked the
// starting theme, so this only reads it.
export default function ThemeToggle() {
  const [theme, setTheme] = useState(currentTheme);
  const target = nextTheme(theme);

  return (
    <button
      type="button"
      onClick={() => {
        applyTheme(target);
        setTheme(target);
      }}
      aria-label={`Switch to ${target} mode`}
      title={`Switch to ${target} mode`}
      className="w-8 h-8 shrink-0 flex items-center justify-center rounded-card border border-line text-muted hover:text-ink hover:border-ink transition-colors"
    >
      <Icon name={theme === "dark" ? "sun" : "moon"} className="w-4 h-4" />
    </button>
  );
}
