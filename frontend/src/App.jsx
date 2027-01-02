import { useEffect, useState } from "react";

import { api, TOKEN_KEY } from "./api";
import { readAuthLink } from "./authlinks";
import AccountPanel, { DeleteAccount } from "./components/AccountPanel";
import Applications from "./components/Applications";
import BrowseJobs from "./components/BrowseJobs";
import CVEditor from "./components/CVEditor";
import { googleSignOut } from "./components/GoogleSignInButton";
import Icon from "./components/Icon";
import Insights from "./components/Insights";
import JobFeed from "./components/JobFeed";
import LandingPage from "./components/LandingPage";
import ProfileForm from "./components/ProfileForm";
import SavedCV from "./components/SavedCV";
import ThemeToggle from "./components/ThemeToggle";

const STORAGE_KEY = "jobmatch-bd:profile-id";

export default function App() {
  const [profile, setProfile] = useState(null);
  const [loadingStoredProfile, setLoadingStoredProfile] = useState(true);
  const [editing, setEditing] = useState(false);
  const [showManualEntry, setShowManualEntry] = useState(false);
  const [tab, setTab] = useState("feed");
  // A job picked with "Tailor my CV": the CV tab opens with it.
  const [tailorJob, setTailorJob] = useState(null);
  const tailorFor = (job) => {
    setTailorJob(job);
    setTab("cv");
  };
  const [sidebarOpen, setSidebarOpen] = useState(false);
  // Escape closes the profile panel, as it does any dialog.
  useEffect(() => {
    if (!sidebarOpen) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") setSidebarOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sidebarOpen]);
  // True right after a Google sign-in created a new, empty profile: show the
  // CV upload / form before the dashboard.
  const [onboarding, setOnboarding] = useState(false);
  const [authError, setAuthError] = useState(null);
  // Set when the page was opened from a password-reset email.
  const [resetToken, setResetToken] = useState(null);
  // Set when the page was opened from a sign-up confirmation email.
  const [verifyToken, setVerifyToken] = useState(null);

  // Try to restore a previously-saved profile from localStorage, unless the
  // page was opened from an account email (?verify= or ?reset=).
  useEffect(() => {
    const link = readAuthLink(window.location.search);
    if (link) {
      // Drop the token from the address bar (and from history).
      window.history.replaceState(null, "", window.location.pathname);
      if (link.kind === "reset") setResetToken(link.token);
      else setVerifyToken(link.token);
      setLoadingStoredProfile(false);
      return;
    }
    const storedId = localStorage.getItem(STORAGE_KEY);
    if (!storedId) {
      setLoadingStoredProfile(false);
      return;
    }
    api
      .getProfile(Number(storedId))
      .then((p) => {
        setProfile(p);
        setEditing(false);
      })
      .catch((err) => {
        // Only a definite 403/404 means the stored profile is gone. A
        // network/5xx blip must not delete the token: keep it and retry
        // on the next load instead of losing the profile for good.
        if (err.status === 403 || err.status === 404) {
          localStorage.removeItem(STORAGE_KEY);
          localStorage.removeItem(TOKEN_KEY);
        } else {
          setAuthError("Can't reach the server right now. Your profile is saved on this device: reload to try again.");
        }
      })
      .finally(() => setLoadingStoredProfile(false));
  }, []);

  const handleProfileReady = (saved, shouldEdit = false) => {
    setProfile(saved);
    localStorage.setItem(STORAGE_KEY, String(saved.id));
    setEditing(shouldEdit);
    setShowManualEntry(false);
    setOnboarding(false);
  };

  const handleSaved = (saved) => {
    setProfile(saved);
    localStorage.setItem(STORAGE_KEY, String(saved.id));
    setEditing(false);
    setShowManualEntry(false);
    setOnboarding(false);
  };

  // Signed in (password, email link, reset or Google): open the account.
  // A brand-new account goes to the CV upload / form first.
  const handleLoggedIn = (saved) => {
    setProfile(saved);
    localStorage.setItem(STORAGE_KEY, String(saved.id));
    setEditing(false);
    setShowManualEntry(false);
    setOnboarding(Boolean(saved.is_new));
    setResetToken(null);
    setVerifyToken(null);
    setAuthError(null);
  };

  // Google returned an ID token: exchange it for this account's profile.
  // An existing profile in this browser is sent along so it isn't lost.
  const handleGoogleCredential = async (credential) => {
    setAuthError(null);
    try {
      handleLoggedIn(await api.googleSignIn(credential, profile?.id ?? null));
    } catch (err) {
      setAuthError(err.message || "Google sign-in failed. Please try again.");
    }
  };

  const handleLogout = async () => {
    if (profile && !profile.is_anonymous) {
      // Revoke this browser's token; ignore network errors, we clear it anyway.
      await api.logout().catch(() => {});
      if (profile.google_email) googleSignOut();
    }
    forgetProfile();
  };

  // Clear this browser's profile and go back to the landing page.
  const forgetProfile = () => {
    localStorage.removeItem(STORAGE_KEY);
    localStorage.removeItem(TOKEN_KEY);
    setProfile(null);
    setEditing(false);
    setShowManualEntry(false);
    setOnboarding(false);
    setSidebarOpen(false);
    setTab("feed");
  };

  // ── Loading ──
  if (loadingStoredProfile) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-center animate-fade-in">
          <div className="w-10 h-10 mx-auto mb-3 border-2 border-line border-t-amber rounded-full animate-spin-slow"></div>
          <p className="text-sm text-muted font-mono">Loading...</p>
        </div>
      </div>
    );
  }

  const needsProfile = !profile?.id || onboarding;

  // ── Landing page (no profile yet, or a new Google account to fill in) ──
  if (needsProfile && !showManualEntry) {
    return (
      <LandingPage
        existingProfile={onboarding ? profile : null}
        onProfileReady={handleProfileReady}
        onManualEntry={() => setShowManualEntry(true)}
        onGoogleCredential={handleGoogleCredential}
        onLoggedIn={handleLoggedIn}
        resetToken={resetToken}
        verifyToken={verifyToken}
        onSignOut={handleLogout}
        authError={authError}
      />
    );
  }

  // ── Manual profile creation (from landing "Build manually") ──
  if (needsProfile && showManualEntry) {
    return (
      <div className="min-h-screen flex flex-col">
        <header className="border-b border-line px-6 py-4 flex items-center justify-between animate-slide-down">
          <div className="flex items-baseline gap-2">
            <h1 className="text-lg font-semibold tracking-tight">
              <span className="text-amber">Job</span>Match BD
            </h1>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setShowManualEntry(false)}
              className="text-xs text-muted hover:text-ink transition-colors"
            >
              ← Back
            </button>
            <ThemeToggle />
          </div>
        </header>
        <main className="flex-1 flex items-center justify-center px-6 py-12">
          <div className="w-full max-w-md animate-slide-up">
            <p className="text-sm text-muted mb-6 leading-relaxed">
              Tell us your education, skills, and interests. We'll compare your
              profile against open postings using semantic matching — not just
              keyword search — and rank the ones worth your time.
            </p>
            <ProfileForm profile={profile?.id ? profile : null} onSaved={handleSaved} />
          </div>
        </main>
      </div>
    );
  }

  // ── Dashboard (profile exists) ──
  const TABS = [
    { key: "feed", label: "Matches", short: "Matches", icon: "target" },
    { key: "all", label: "All Jobs", short: "All", icon: "list" },
    { key: "cv", label: "My CV", short: "CV", icon: "file" },
    { key: "applications", label: "Applications", short: "Applied", icon: "bookmark" },
    { key: "insights", label: "Insights", short: "Insights", icon: "chart" },
  ];

  return (
    <div className="min-h-screen flex flex-col">
      {/* ── Top nav ── */}
      <header className="border-b border-line px-4 sm:px-6 py-3 flex items-center justify-between animate-slide-down print:hidden">
        <div className="flex items-center gap-4">
          <h1 className="text-lg font-semibold tracking-tight">
            <span className="text-amber">Job</span>Match BD
          </h1>

          {/* Desktop tabs */}
          <nav className="hidden sm:flex gap-1 ml-4">
            {TABS.map((t) => (
              <button
                key={t.key}
                type="button"
                onClick={() => setTab(t.key)}
                aria-current={tab === t.key ? "page" : undefined}
                className={`text-sm px-3 py-1.5 rounded-card transition-colors flex items-center gap-1.5 ${
                  tab === t.key
                    ? "bg-surface2 text-ink"
                    : "text-muted hover:text-ink"
                }`}
              >
                <Icon name={t.icon} className="w-4 h-4" />
                {t.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          <ThemeToggle />
          {/* Profile button */}
          <button
            type="button"
            onClick={() => setSidebarOpen((v) => !v)}
            aria-expanded={sidebarOpen}
            aria-controls="profile-panel"
            aria-label={`Your profile: ${profile.name || "not named yet"}`}
            className="flex items-center gap-2 text-sm text-muted hover:text-ink transition-colors py-1.5 px-3 rounded-card border border-line hover:border-ink"
          >
            <span className="w-5 h-5 rounded-full bg-amber/20 border border-amber/30 flex items-center justify-center text-[10px] font-bold text-amber">
              {(profile.name || "U").charAt(0).toUpperCase()}
            </span>
            <span className="hidden sm:inline font-medium truncate max-w-[120px]">
              {profile.name || "Your Profile"}
            </span>
          </button>
        </div>
      </header>

      {profile.is_anonymous && (
        <div className="bg-amber/10 border-b border-amber/30 px-4 sm:px-6 py-2 text-xs text-ink flex flex-wrap items-center gap-2 print:hidden">
          <span>
            This profile is only saved in this browser. Create an account to keep it: profiles
            without an account will be removed after launch.
          </span>
          <button type="button" onClick={() => setSidebarOpen(true)} className="font-semibold text-amber underline underline-offset-4">
            Create account
          </button>
        </div>
      )}

      {/* Mobile tabs */}
      <nav aria-label="Sections" className="sm:hidden flex border-b border-line print:hidden">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            aria-current={tab === t.key ? "page" : undefined}
            className={`flex-1 min-w-0 flex flex-col items-center gap-0.5 text-[12px] py-2 whitespace-nowrap transition-colors border-b-2 ${
              tab === t.key
                ? "border-amber text-ink"
                : "border-transparent text-muted"
            }`}
          >
            {/* Icon above the word: five words side by side don't fit a 360px-wide phone. */}
            <Icon name={t.icon} className="w-4 h-4" />
            {t.short}
          </button>
        ))}
      </nav>

      {/* ── Main content area ── */}
      <div className="flex-1 flex relative">
        {/* Sidebar overlay (profile panel) */}
        {sidebarOpen && (
          <>
            {/* On every screen size: a click beside the panel closes it. */}
            <div
              className="fixed inset-0 bg-ink/30 dark:bg-black/40 z-30 print:hidden"
              onClick={() => setSidebarOpen(false)}
              aria-hidden="true"
            ></div>
            <aside
              id="profile-panel"
              role="dialog"
              aria-modal="true"
              aria-labelledby="profile-panel-title"
              className="print:hidden fixed right-0 top-0 h-full w-80 max-w-full bg-surface border-l border-line z-40 p-6 overflow-y-auto animate-slide-down sm:animate-fade-in"
            >
              <div className="flex items-center justify-between mb-6">
                <h2 id="profile-panel-title" className="text-sm font-semibold text-ink">Your Profile</h2>
                <button
                  type="button"
                  onClick={() => setSidebarOpen(false)}
                  aria-label="Close profile panel"
                  autoFocus
                  className="text-muted hover:text-ink text-lg leading-none"
                >
                  ×
                </button>
              </div>

              {editing ? (
                <ProfileForm
                  profile={profile}
                  onSaved={(saved) => {
                    handleSaved(saved);
                    setEditing(false);
                  }}
                />
              ) : (
                <div className="flex flex-col gap-4">
                  <div>
                    <p className="text-sm font-semibold text-ink">
                      {profile.name || "Your profile"}
                    </p>
                    {profile.education && (
                      <p className="text-xs text-muted mt-1">
                        {profile.education}
                      </p>
                    )}
                  </div>

                  {profile.skills && (
                    <div>
                      <p className="text-xs text-muted mb-2">Skills</p>
                      <div className="flex flex-wrap gap-1.5">
                        {profile.skills
                          .split(",")
                          .filter((s) => s.trim())
                          .map((skill) => (
                            <span
                              key={skill.trim()}
                              className="text-xs font-mono px-2 py-0.5 rounded-pill bg-surface2 text-ink border border-line"
                            >
                              {skill.trim()}
                            </span>
                          ))}
                      </div>
                    </div>
                  )}

                  {profile.experience && <ProfileText text={profile.experience} />}

                  {profile.location && (
                    <div>
                      <p className="text-xs text-muted mb-1">Location</p>
                      <p className="text-xs text-ink">{profile.location}</p>
                    </div>
                  )}

                  <SavedCV profile={profile} onChanged={setProfile} />

                  {profile.email && (
                    <div>
                      <p className="text-xs text-muted mb-1">Email alerts</p>
                      <p className="text-xs text-ink break-all">{profile.email}</p>
                      <p className="text-[10px] text-muted/70 mt-1">
                        You'll get an email when new jobs match your profile.
                      </p>
                    </div>
                  )}

                  {!profile.is_anonymous ? (
                    <div>
                      <p className="text-xs text-muted mb-1">Account</p>
                      <p className="text-xs text-ink break-all">
                        Signed in as {profile.account_email || profile.google_email}
                      </p>
                      <p className="text-[10px] text-muted/70 mt-1">
                        Your profile and shortlist are saved to this account.
                        Sign in on any device to see them.
                      </p>
                    </div>
                  ) : (
                    <div className="border border-amber/30 bg-amber/5 rounded-card p-3 flex flex-col gap-2">
                      <p className="text-xs text-ink font-medium">
                        Keep your profile on every device
                      </p>
                      <p className="text-[10px] text-muted leading-relaxed">
                        Right now it's only saved in this browser. Create an account
                        to keep it: profiles without one will be removed after launch.
                      </p>
                      <AccountPanel
                        initialMode="signup"
                        linkProfileId={profile.id}
                        onLoggedIn={handleLoggedIn}
                        onGoogleCredential={handleGoogleCredential}
                        authError={authError}
                      />
                    </div>
                  )}

                  <div className="flex flex-col gap-2 pt-2 border-t border-line">
                    <button
                      type="button"
                      onClick={() => setEditing(true)}
                      className="text-xs text-muted hover:text-ink underline decoration-line underline-offset-4 self-start"
                    >
                      Edit profile
                    </button>
                    <button
                      type="button"
                      onClick={handleLogout}
                      className="text-xs text-coral/70 hover:text-coral underline decoration-line underline-offset-4 self-start"
                    >
                      {profile.is_anonymous ? "Start over" : "Sign out"}
                    </button>
                    {!profile.is_anonymous && (
                      <DeleteAccount profileId={profile.id} onDeleted={forgetProfile} />
                    )}
                    {profile.is_anonymous && (
                      <p className="text-[10px] text-muted/70">
                        Without signing in, you can't open this profile again after starting over.
                      </p>
                    )}
                  </div>
                </div>
              )}
            </aside>
          </>
        )}

        {/* Main feed area */}
        <main
          className={`flex-1 px-4 sm:px-6 lg:px-8 py-6 mx-auto w-full page-enter print:p-0 ${
            tab === "cv" ? "max-w-7xl" : tab === "feed" || tab === "all" ? "max-w-6xl" : "max-w-4xl"
          }`}
        >
          {tab === "feed" && <JobFeed profile={profile} onProfileChange={setProfile} onTailor={tailorFor} onOpenApplications={() => setTab("applications")} />}
          {tab === "all" && <BrowseJobs profile={profile} onTailor={tailorFor} />}
          {tab === "cv" && (
            <CVEditor
              profile={profile}
              onProfileChange={setProfile}
              tailorJob={tailorJob}
              onClearTailorJob={() => setTailorJob(null)}
            />
          )}
          {tab === "applications" && <Applications profileId={profile.id} />}
          {tab === "insights" && <Insights profile={profile} />}
        </main>
      </div>
    </div>
  );
}

/** The profile's experience text: often a whole CV, so it opens as four lines with "Show all". */
function ProfileText({ text }) {
  const [open, setOpen] = useState(false);
  const long = text.length > 300;
  return (
    <div>
      <p className="text-xs text-muted mb-1">Experience</p>
      <p className={`text-xs text-ink leading-relaxed whitespace-pre-line ${long && !open ? "line-clamp-4" : ""}`}>
        {text}
      </p>
      {long && (
        <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
          className="mt-1 text-xs text-amber underline underline-offset-4">
          {open ? "Show less" : "Show all"}
        </button>
      )}
    </div>
  );
}
