// Light / dark theme. The colours live in index.css as CSS variables;
// the `dark` class on <html> switches them. index.html runs the same
// choice before React loads, so the page never flashes the wrong theme.
export const THEME_KEY = "jobmatch-bd:theme";

const META_COLOR = { light: "#F5F7FB", dark: "#0E1424" };

// A saved choice wins; on the first visit follow the device setting.
export function initialTheme(stored, prefersDark) {
  if (stored === "light" || stored === "dark") return stored;
  return prefersDark ? "dark" : "light";
}

export function nextTheme(theme) {
  return theme === "dark" ? "light" : "dark";
}

export function currentTheme() {
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

export function applyTheme(theme) {
  document.documentElement.classList.toggle("dark", theme === "dark");
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", META_COLOR[theme]);
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // Private mode can block storage; the switch still works for this visit.
  }
}
