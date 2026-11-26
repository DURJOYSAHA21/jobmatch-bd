// Deadlines are calendar days in Bangladesh, the same rule the backend uses
// to hide closed jobs (backend/app/deadlines.py).
export function todayInDhaka() {
  // en-CA formats as YYYY-MM-DD, the same shape as the API's dates.
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Dhaka" }).format(new Date());
}

const DAY_MS = 24 * 60 * 60 * 1000;

// { label, tone: "closed" | "urgent" | "soon" | "normal" } or null without a deadline.
export function deadlineInfo(deadline) {
  if (!deadline) return null;
  const days = Math.round((Date.parse(deadline) - Date.parse(todayInDhaka())) / DAY_MS);
  if (Number.isNaN(days)) return null;
  if (days < 0) return { label: "Closed", tone: "closed" };
  if (days === 0) return { label: "Closes today", tone: "urgent" };
  if (days === 1) return { label: "Closes tomorrow", tone: "urgent" };
  if (days <= 7) return { label: `Closes in ${days} days`, tone: "soon" };
  const pretty = new Date(`${deadline}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
  });
  return { label: `Apply by ${pretty}`, tone: "normal" };
}
