import { useState } from "react";

import { api } from "../api";
import GoogleSignInButton from "./GoogleSignInButton";

const MIN_PASSWORD = 10;

const inputClass =
  "w-full bg-surface2 border border-line rounded-card px-3 py-2 text-sm text-ink " +
  "placeholder:text-muted/60 focus:outline-none focus:border-amber";
const primaryClass =
  "w-full bg-amber text-base font-semibold text-sm py-2.5 rounded-card " +
  "hover:bg-amber-dim transition-colors disabled:opacity-60";
const linkClass = "text-xs text-muted hover:text-ink underline underline-offset-4";

/**
 * Sign in, create an account, forgot password, set a new password from a
 * reset link (resetToken), or confirm the email from a sign-up link
 * (verifyToken: asks for the password chosen at sign-up).
 * linkProfileId: this browser's anonymous profile; creating an account keeps it.
 */
export default function AccountPanel({
  initialMode = "signin",
  resetToken = null,
  verifyToken = null,
  linkProfileId = null,
  onLoggedIn,
  onGoogleCredential,
  authError,
}) {
  const [mode, setMode] = useState(resetToken ? "reset" : verifyToken ? "verify" : initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null); // "Check your email" messages

  const go = (next) => {
    setMode(next);
    setError(null);
    setNotice(null);
  };

  const run = async (action) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err.message || "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const tooShort = (mode === "signup" || mode === "reset") && password.length < MIN_PASSWORD;

  const submit = (e) => {
    e.preventDefault();
    if (tooShort) {
      setError(`Use at least ${MIN_PASSWORD} characters for your password.`);
      return;
    }
    if (mode === "signin") run(async () => onLoggedIn(await api.login(email, password)));
    if (mode === "signup")
      run(async () => {
        await api.signup(email, password, linkProfileId);
        setNotice(`We sent a link to ${email.trim()}. Open it to finish creating your account.`);
      });
    if (mode === "forgot")
      run(async () => {
        await api.forgotPassword(email);
        setNotice(`If ${email.trim()} has an account, we sent it a link to choose a new password.`);
      });
    if (mode === "reset") run(async () => onLoggedIn(await api.resetPassword(resetToken, password)));
    if (mode === "verify") run(async () => onLoggedIn(await api.verifyEmail(verifyToken, password)));
  };

  const resend = () =>
    run(async () => {
      await api.resendVerification(email);
      setNotice(`Sent again to ${email.trim()}. It can take a minute to arrive; check your spam folder too.`);
    });

  const title = {
    signin: "Sign in",
    signup: "Create your account",
    forgot: "Forgot your password?",
    reset: "Choose a new password",
    verify: "Confirm your email",
  }[mode];

  return (
    <div className="w-full max-w-sm mx-auto text-left bg-surface border border-line rounded-card p-5 flex flex-col gap-3">
      <h3 className="text-base font-semibold text-ink">{title}</h3>

      {notice ? (
        <div className="flex flex-col gap-3">
          <p className="text-sm text-ink leading-relaxed">{notice}</p>
          {mode === "signup" && (
            <button type="button" onClick={resend} disabled={busy} className={linkClass + " self-start"}>
              Didn't get it? Send again
            </button>
          )}
          <button type="button" onClick={() => go("signin")} className={linkClass + " self-start"}>
            Back to sign in
          </button>
        </div>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3">
          {mode === "verify" && (
            <p className="text-xs text-muted leading-relaxed">
              Enter the password you chose when you signed up to finish creating your account.
            </p>
          )}
          {mode !== "reset" && mode !== "verify" && (
            <input
              type="email"
              required
              autoComplete="email"
              aria-label="Email"
              placeholder="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={inputClass}
            />
          )}
          {mode !== "forgot" && (
            <input
              type="password"
              required
              autoComplete={mode === "signin" || mode === "verify" ? "current-password" : "new-password"}
              aria-label={mode === "signin" || mode === "verify" ? "Password" : "New password"}
              placeholder={
                mode === "signin" || mode === "verify" ? "Password" : `New password (at least ${MIN_PASSWORD} characters)`
              }
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={inputClass}
            />
          )}
          {mode === "signup" && (
            <label className="flex items-start gap-2 text-xs text-muted text-left">
              <input type="checkbox" required className="mt-0.5" />
              <span>
                I am 18 or older and agree to the{" "}
                <a href="#/terms" className="underline">Terms</a> and{" "}
                <a href="#/privacy" className="underline">Privacy Policy</a>.
              </span>
            </label>
          )}
          {(error || authError) && <p role="alert" className="text-xs text-coral">{error || authError}</p>}
          <button type="submit" disabled={busy} className={primaryClass}>
            {busy
              ? "Please wait…"
              : {
                  signin: "Sign in",
                  signup: "Create account",
                  forgot: "Send reset link",
                  reset: "Save password",
                  verify: "Confirm",
                }[mode]}
          </button>
        </form>
      )}

      {!notice && mode !== "reset" && mode !== "verify" && (
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {mode !== "signin" && (
            <button type="button" onClick={() => go("signin")} className={linkClass}>
              I have an account
            </button>
          )}
          {mode !== "signup" && (
            <button type="button" onClick={() => go("signup")} className={linkClass}>
              Create an account
            </button>
          )}
          {mode === "signin" && (
            <button type="button" onClick={() => go("forgot")} className={linkClass}>
              Forgot password?
            </button>
          )}
        </div>
      )}

      {mode === "verify" && !notice && (
        <button type="button" onClick={() => go("signup")} className={linkClass + " self-start"}>
          Forgot it, or didn't sign up? Create the account again
        </button>
      )}

      {onGoogleCredential && mode !== "reset" && mode !== "verify" && !notice && (
        <div className="flex flex-col items-center gap-2 pt-3 border-t border-line">
          <p className="text-[11px] text-muted">or</p>
          <GoogleSignInButton onCredential={onGoogleCredential} />
          <p className="text-[11px] text-muted text-center">
            Continuing with Google means you are 18 or older and agree to the{" "}
            <a href="#/terms" className="underline">Terms</a> and <a href="#/privacy" className="underline">Privacy Policy</a>.
          </p>
        </div>
      )}
    </div>
  );
}

/** Delete the account, after typing DELETE (no browser dialogs). */
export function DeleteAccount({ profileId, onDeleted }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)} className="text-xs text-coral/70 hover:text-coral underline underline-offset-4 self-start">
        Delete account
      </button>
    );
  }
  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.deleteAccount(profileId, password);
      onDeleted();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };
  return (
    <div className="border border-coral/40 rounded-card p-3 flex flex-col gap-2">
      <p className="text-xs text-ink">
        This deletes your profile, CV and application tracker for good. Type <b>DELETE</b> to confirm.
      </p>
      <input value={typed} onChange={(e) => setTyped(e.target.value)} className={inputClass} aria-label="Type DELETE to confirm" />
      <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className={inputClass} aria-label="Account password, if you set one" placeholder="Account password (if you set one)" autoComplete="current-password" />
      {error && <p className="text-xs text-coral">{error}</p>}
      <div className="flex gap-3">
        <button type="button" disabled={typed !== "DELETE" || busy} onClick={remove} className="text-xs font-semibold text-coral disabled:opacity-40">
          Delete my account
        </button>
        <button type="button" onClick={() => setOpen(false)} className={linkClass}>
          Cancel
        </button>
      </div>
    </div>
  );
}
