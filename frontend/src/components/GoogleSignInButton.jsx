import { useEffect, useRef, useState } from "react";

// OAuth 2.0 Web client ID (Google Cloud Console → Credentials). Must match
// the backend's GOOGLE_CLIENT_ID. Empty = no Google button anywhere.
export const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID || "";

let scriptPromise = null;
let initialized = false;
// Google Identity Services takes one callback for the whole page; it forwards
// to whichever button was rendered last (only one is on screen at a time).
let currentHandler = null;

function loadGoogleScript() {
  if (window.google?.accounts?.id) return Promise.resolve();
  if (!scriptPromise) {
    scriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.onload = resolve;
      script.onerror = () => {
        scriptPromise = null; // allow a retry on the next render
        reject(new Error("Could not load Google sign-in"));
      };
      document.head.appendChild(script);
    });
  }
  return scriptPromise;
}

// Stop Google from silently re-selecting the account after the user signs out.
export function googleSignOut() {
  window.google?.accounts?.id?.disableAutoSelect();
}

export default function GoogleSignInButton({ onCredential, text = "signin_with" }) {
  const container = useRef(null);
  const handler = useRef(onCredential);
  handler.current = onCredential;
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return undefined;
    let cancelled = false;
    loadGoogleScript()
      .then(() => {
        if (cancelled || !container.current) return;
        currentHandler = (credential) => handler.current?.(credential);
        if (!initialized) {
          window.google.accounts.id.initialize({
            client_id: GOOGLE_CLIENT_ID,
            callback: (response) => currentHandler?.(response.credential),
          });
          initialized = true;
        }
        window.google.accounts.id.renderButton(container.current, {
          theme: "filled_black",
          size: "medium",
          shape: "pill",
          text,
        });
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [text]);

  if (!GOOGLE_CLIENT_ID) return null;
  if (failed) {
    return <p className="text-xs text-coral">Couldn't load Google sign-in. Check your connection.</p>;
  }
  return <div ref={container} className="min-h-[32px]" />;
}
