/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        // Design plan: navy surfaces in dark
        // mode, cool greys in light mode; one amber accent for
        // "opportunity", teal only for matched/positive signal, coral only
        // for missing skills / low scores. Values live in index.css as
        // CSS variables so the `dark` class on <html> swaps the theme.
        base: "rgb(var(--c-base) / <alpha-value>)",          // page background
        surface: "rgb(var(--c-surface) / <alpha-value>)",    // panels / cards
        surface2: "rgb(var(--c-surface2) / <alpha-value>)",  // raised elements, inputs
        line: "rgb(var(--c-line) / <alpha-value>)",          // borders/dividers
        ink: "rgb(var(--c-ink) / <alpha-value>)",            // primary text
        muted: "rgb(var(--c-muted) / <alpha-value>)",        // secondary text
        amber: "rgb(var(--c-amber) / <alpha-value>)",        // primary accent (CTA)
        "amber-dim": "rgb(var(--c-amber-dim) / <alpha-value>)",
        teal: "rgb(var(--c-teal) / <alpha-value>)",          // matched / positive only
        coral: "rgb(var(--c-coral) / <alpha-value>)",        // missing / low only
        "chart-have": "rgb(var(--c-chart-have) / <alpha-value>)", // Insights: skills you have
        "chart-bar": "rgb(var(--c-chart-bar) / <alpha-value>)",   // Insights: other bars
      },
      fontFamily: {
        sans: ["'IBM Plex Sans'", "system-ui", "sans-serif"],
        mono: ["'IBM Plex Mono'", "ui-monospace", "monospace"],
      },
      borderRadius: {
        card: "10px",
        pill: "999px",
      },
    },
  },
  plugins: [],
};
