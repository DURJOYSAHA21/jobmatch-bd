// Why the AI didn't tailor a CV, in words the person can act on (backend llm.Unavailable.kind).

const AI_FAILED = {
  key: "The AI provider refused this site's key, so the site owner needs to check it.",
  too_big: "This job post was too long for the AI.",
  busy: "The AI is busy right now: try again in a minute.",
  timeout: "The AI took too long to answer.",
  bad_answer: "The AI's answer came back in a form we couldn't check.",
};

/** Why the AI step failed, as one sentence. */
export function aiFailedReason(aiError = "") {
  return AI_FAILED[aiError] ?? "The AI couldn't answer just now.";
}

/** The sentence for a tailoring that used no AI. */
export function noAINote(reason, aiError = "") {
  const kept = "We reordered your CV for this job instead. The wording is all yours.";
  if (reason === "no_ai") return "AI rewriting is off on this site, so we reordered your CV for this job. The wording is all yours.";
  if (reason === "no_consent") return "Without AI, we reordered your CV for this job. The wording is all yours.";
  if (reason === "quota") return "You've used today's 3 AI rewrites, so we reordered your CV for this job. The wording is all yours.";
  return `${aiFailedReason(aiError)} ${kept}`;
}
