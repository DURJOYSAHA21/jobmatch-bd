import { useEffect, useState } from "react";

import { api } from "../api";

const UPDATED = "27 December 2026";

/**
 * Privacy policy and terms of use (design doc §7.5). Operator details come from GET /about.
 * Written from what the code collects and where it sends it; it is a plain-language template,
 * not legal advice. When a service, a stored field or a third party changes, change this page
 * and UPDATED (legal.test.js checks the hosts and browser storage named here).
 */
export default function LegalPage({ page }) {
  const [about, setAbout] = useState(null);
  useEffect(() => {
    api.getAbout().then(setAbout).catch(() => setAbout({}));
  }, []);
  const contact = about?.contact_email ? (
    <a href={`mailto:${about.contact_email}`} className="underline">
      {about.contact_email}
    </a>
  ) : (
    "the contact address shown here when the site is configured"
  );

  return (
    <main className="max-w-3xl mx-auto px-6 py-10 text-sm text-ink leading-relaxed legal">
      <p className="mb-6">
        <a href="#/" className="text-muted underline underline-offset-4 hover:text-ink">
          ← Back to JobMatch BD
        </a>
      </p>
      {page === "privacy" ? <Privacy contact={contact} /> : <Terms contact={contact} />}
      <p className="mt-8 text-xs text-muted">Last updated {UPDATED}.</p>
    </main>
  );
}

function H({ children }) {
  return <h2 className="text-base font-semibold mt-6 mb-2">{children}</h2>;
}

function Privacy({ contact }) {
  return (
    <>
      <h1 className="text-2xl font-bold mb-4">Privacy policy</h1>
      <p>
        JobMatch BD is run by Durjoy, an individual in Bangladesh. This page says what we keep about you, why, who
        else sees it, and how to remove it. Questions or requests: {contact}.
      </p>

      <H>What we keep</H>
      <ul className="list-disc pl-5 space-y-1">
        <li>Your account: login email, a scrambled (hashed) form of your password, and your Google account ID and email if you sign in with Google.</li>
        <li>Your profile: name, education, skills, interests, experience, location, saved job filters, and the email for job alerts if you add one.</li>
        <li>Your CV: the file you upload and its text, the CV you build in the editor, and the tailored copies you make, each with the text of the job it was made for.</li>
        <li>Your job tracking: jobs you save, apply to or hide, with your notes and dates.</li>
        <li>Security and limits: failed sign-in attempts with the IP address (kept 1 day), a count of emails we sent today, and a count of AI uses per day.</li>
        <li>In your browser: your profile number, a sign-in token, your theme choice and whether you view jobs as a list or cards (local storage). One essential sign-in cookie (httpOnly, so page scripts cannot read it) keeps you signed in; no advertising or tracking cookies, and no analytics.</li>
      </ul>

      <H>Why</H>
      <p>
        To rank jobs against your CV and explain each score, to send the emails you ask for (confirming your account,
        resetting your password, job alerts and application reminders you turn on), to tailor your CV when you ask,
        and to keep the service safe (sign-in limits).
      </p>

      <H>AI processing</H>
      <p>
        AI is used only after you agree to it once, and only when you import a CV or tailor one. Then the text of your CV,
        and for tailoring the job description, is sent to Groq, Inc. (USA). Groq's terms say it doesn't train on this
        data, and we use its zero data retention setting so it isn't stored. AI suggestions can be wrong: check every
        line before you use a CV. Without your agreement, these features work without AI.
      </p>

      <H>Who else handles your data</H>
      <ul className="list-disc pl-5 space-y-1">
        <li>Hosting: Render (the API), Neon (the database) and Vercel (the website). Like any web host, they keep short-lived logs of requests, with IP addresses.</li>
        <li>Google Fonts: your browser loads the site's fonts from Google, which sees your IP address.</li>
        <li>Email: Brevo sends our emails, so it sees your email address and the email's content.</li>
        <li>Google, if you choose to sign in with Google.</li>
        <li>Groq, for AI features you agreed to (above).</li>
      </ul>
      <p className="mt-2">We don't sell your data or share it with employers. You apply to jobs on the employer's own site.</p>

      <H>How long we keep it</H>
      <ul className="list-disc pl-5 space-y-1">
        <li>Your account, profile, CVs and tailored CVs: until you delete them or your account.</li>
        <li>Sign-ups never confirmed by email: removed after 7 days.</li>
        <li>Database backups kept by our host may hold deleted data for a short time before they expire.</li>
      </ul>

      <H>Your choices</H>
      <p>
        You can change your profile, delete your CV or any tailored CV, turn alerts off, and delete your account in
        the app (Account → Delete account), which removes your profile, CVs, saved jobs and sign-ins. To see, correct
        or remove anything else, write to {contact}.
      </p>

      <H>Age</H>
      <p>The service is for people 18 or older.</p>

      <H>Changes</H>
      <p>If this policy changes, the date below changes and important changes are shown in the app.</p>
    </>
  );
}

function Terms({ contact }) {
  return (
    <>
      <h1 className="text-2xl font-bold mb-4">Terms of use</h1>
      <p>
        These terms are an agreement between you and Durjoy, who runs JobMatch BD. By creating an account or using the
        service you agree to them. Questions: {contact}.
      </p>

      <H>The service</H>
      <p>
        JobMatch BD ranks job listings against your CV, explains each match, helps you build a CV, and can suggest a
        version of your CV tailored to a job. It is free and provided as it is, without any promise that it will always
        be available or error-free.
      </p>

      <H>Who can use it</H>
      <p>You must be 18 or older. Keep your password private; you are responsible for what happens in your account.</p>

      <H>Job listings</H>
      <p>
        Jobs come from other services (Himalayas, Remote OK, companies' own job boards and the JSearch API), each linked
        on the job. We don't employ anyone, don't check every listing, and can't promise a job is real, open or as
        described. Apply on the employer's site and use your own judgment, especially before sharing personal
        documents or paying anything: real employers don't ask applicants for money.
      </p>

      <H>Your CV and AI suggestions</H>
      <p>
        You keep the rights to what you upload. You let us store and process it only to run the service for you. What you
        put in a CV must be true: tailoring suggestions never add skills for you, and keywords marked "add only if true"
        are for you to decide. AI can make mistakes; check every CV before you send it.
      </p>

      <H>Fair use</H>
      <ul className="list-disc pl-5 space-y-1">
        <li>Don't use the service to collect listings or other users' data automatically, or to overload it.</li>
        <li>Don't upload anything you have no right to, or anything unlawful or harmful.</li>
        <li>Don't try to get into other people's accounts or bypass the limits.</li>
      </ul>
      <p className="mt-2">We may suspend accounts that break these rules. You can delete your account at any time.</p>

      <H>Liability</H>
      <p>
        As far as the law allows, we are not liable for losses from using the service, from job listings, or from
        decisions made with its scores or suggestions.
      </p>

      <H>Source code</H>
      <p>The software is free software under the GNU Affero General Public License v3.0; the footer links to its code.</p>

      <H>Law and changes</H>
      <p>
        The laws of Bangladesh apply. If these terms change, the date below changes, and continuing to use the service
        means you accept the new terms.
      </p>
    </>
  );
}
