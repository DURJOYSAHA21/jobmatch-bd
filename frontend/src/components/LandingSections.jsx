import { useEffect, useState } from "react";

import { api } from "../api";

const SOURCE_LINKS = {
  himalayas: ["Himalayas", "https://himalayas.app"],
  remoteok: ["Remote OK", "https://remoteok.com"],
  jsearch: ["JSearch", "https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch"],
  greenhouse: ["companies' Greenhouse boards", "https://www.greenhouse.com"],
  lever: ["companies' Lever boards", "https://www.lever.co"],
  ashby: ["companies' Ashby boards", "https://www.ashbyhq.com"],
};

const STEPS = [
  ["1", "Add your CV", "Upload a PDF or Word file, or build one in the editor."],
  ["2", "See matches with reasons", "Every open job is scored against your CV, with the skills you have and the ones it asks for."],
  ["3", "Tailor and apply", "One click suggests a version of your CV for that job. You check it, then apply on the employer's site."],
];

const FAQ = [
  ["Is it free?", "Yes. There are no paid plans."],
  ["Will the tailored CV invent skills?", "No. Employers, titles, dates and degrees are copied from your CV, and a suggestion that adds a skill or number you didn't write is dropped. Skills the job asks for are listed as \"add only if true\" for you to decide."],
  ["Where do the jobs come from?", "From services whose terms allow it: Himalayas, Remote OK, companies' own job boards and the JSearch API. Each job links to where it came from."],
  ["Who sees my CV?", "Only you. If you agree to AI features, the text is sent to our AI provider to make the suggestion, and isn't kept there."],
  ["How do I delete my data?", "Account → Delete account removes your profile, CVs and saved jobs."],
];

/** The landing page below the sign-in box (design doc §7.4). */
export default function LandingSections() {
  const [stats, setStats] = useState(null);
  useEffect(() => {
    api.getStats().then(setStats).catch(() => setStats(null));
  }, []);

  const section = "w-full max-w-4xl mx-auto px-6 py-10";
  const card = "glass-card rounded-card p-4";

  return (
    <div className="flex flex-col">
      {stats && (
        <section className={section} aria-label="Live numbers">
          <dl className="grid grid-cols-3 gap-4 text-center">
            {[["Open jobs", stats.open_jobs], ["Added this week", stats.added_last_7_days], ["Companies", stats.companies]].map(
              ([label, value]) => (
                // dt first, as a definition list needs; flex-col-reverse keeps the number on top.
                <div key={label} className={`${card} flex flex-col-reverse`}>
                  <dt className="text-xs text-muted mt-1">{label}</dt>
                  <dd className="text-2xl font-bold text-ink">{value.toLocaleString()}</dd>
                </div>
              ),
            )}
          </dl>
        </section>
      )}

      <section className={section}>
        <h2 className="text-xl font-semibold text-ink mb-4">How it works</h2>
        <ol className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {STEPS.map(([n, title, text]) => (
            <li key={n} className={card}>
              <p className="text-xs font-mono text-amber mb-1">Step {n}</p>
              <p className="text-sm font-semibold text-ink mb-1">{title}</p>
              <p className="text-xs text-muted leading-relaxed">{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className={section}>
        <h2 className="text-xl font-semibold text-ink mb-1">Tailoring, before and after</h2>
        <p className="text-xs text-muted mb-4">An example made from a sample CV for a backend job asking for Python, Django and REST APIs.</p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
          <div className={card}>
            <p className="text-xs font-semibold text-muted mb-2">Before</p>
            <p className="text-ink">Junior developer who likes building things.</p>
            <ul className="list-disc pl-5 mt-2 text-muted">
              <li>Wrote SQL reports for the finance team</li>
              <li>Built REST APIs in Django</li>
            </ul>
            <p className="text-xs text-muted mt-2">Skills: SQL, Git, Django, Python</p>
          </div>
          <div className={card}>
            <p className="text-xs font-semibold text-teal mb-2">After</p>
            <p className="text-ink">Junior backend developer who builds REST APIs in Django and Python.</p>
            <ul className="list-disc pl-5 mt-2 text-muted">
              <li>Built REST APIs in Django</li>
              <li>Wrote SQL reports for the finance team</li>
            </ul>
            <p className="text-xs text-muted mt-2">Skills: Python, Django, SQL, Git</p>
            <p className="text-xs text-muted mt-2">Add only if true: Docker</p>
          </div>
        </div>
      </section>

      <section className={section}>
        <h2 className="text-xl font-semibold text-ink mb-2">Where the jobs come from</h2>
        <p className="text-sm text-muted leading-relaxed">
          Only services whose terms allow it:{" "}
          {(stats?.sources?.length ? stats.sources : ["himalayas", "remoteok", "jsearch"])
            .filter((s) => SOURCE_LINKS[s])
            .map((s, i, all) => (
              <span key={s}>
                <a href={SOURCE_LINKS[s][1]} target="_blank" rel="noopener" className="underline underline-offset-4 hover:text-ink">
                  {SOURCE_LINKS[s][0]}
                </a>
                {i < all.length - 1 ? ", " : "."}
              </span>
            ))}{" "}
          Every job links to its source, and you apply on the employer's own page.
        </p>
      </section>

      <section className={section}>
        <h2 className="text-xl font-semibold text-ink mb-2">Your privacy, in plain words</h2>
        <ul className="list-disc pl-5 text-sm text-muted space-y-1">
          <li>We keep your account, profile, CVs and saved jobs, to match and tailor for you. Nothing is sold or shown to employers.</li>
          <li>AI runs only if you agree. Then your CV and the job text go to Groq, which doesn't keep them or train on them.</li>
          <li>No ads, no tracking cookies, no analytics.</li>
          <li>Delete your account any time; everything in it goes too.</li>
        </ul>
        <p className="text-xs mt-2">
          <a href="#/privacy" className="underline underline-offset-4 text-muted hover:text-ink">
            Read the privacy policy
          </a>
        </p>
      </section>

      <section className={section}>
        <h2 className="text-xl font-semibold text-ink mb-4">Questions</h2>
        <div className="flex flex-col gap-2">
          {FAQ.map(([q, a]) => (
            <details key={q} className={card}>
              <summary className="text-sm font-semibold text-ink cursor-pointer">{q}</summary>
              <p className="text-sm text-muted mt-2 leading-relaxed">{a}</p>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}
