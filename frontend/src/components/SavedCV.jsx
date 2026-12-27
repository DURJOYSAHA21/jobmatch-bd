import { useState } from "react";

import { api } from "../api";
import Icon from "./Icon";

function formatSize(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

// The CV stored on the server for this profile: download or remove it.
export default function SavedCV({ profile, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const { cv } = profile;

  if (!cv) {
    return (
      <div>
        <p className="text-xs text-muted mb-1">CV</p>
        <p className="text-xs text-muted/70">No CV saved. Upload one from "Edit profile".</p>
      </div>
    );
  }

  const run = async (action) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRemove = () =>
    run(async () => {
      if (!window.confirm("Remove your saved CV? Your skills stay in your profile.")) return;
      await api.deleteCV(profile.id);
      onChanged({ ...profile, cv: null });
    });

  const uploaded = new Date(`${cv.uploaded_at}Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

  return (
    <div>
      <p className="text-xs text-muted mb-1">CV</p>
      <div className="border border-line rounded-card p-3 flex flex-col gap-2">
        <div className="flex items-start gap-2 min-w-0">
          <Icon name="file" className="w-4 h-4 text-muted" />
          <div className="min-w-0">
            <p className="text-xs text-ink font-medium truncate" title={cv.filename}>
              {cv.filename}
            </p>
            <p className="text-[10px] text-muted">
              {formatSize(cv.size_bytes)} · uploaded {uploaded}
            </p>
          </div>
        </div>
        <div className="flex gap-3">
          <button
            type="button"
            disabled={busy}
            onClick={() => run(() => api.downloadCV(profile.id, cv.filename))}
            className="text-xs text-muted hover:text-ink underline decoration-line underline-offset-4 disabled:opacity-50"
          >
            Download
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleRemove}
            className="text-xs text-coral/70 hover:text-coral underline decoration-line underline-offset-4 disabled:opacity-50"
          >
            Remove
          </button>
        </div>
        {error && <p className="text-xs text-coral">{error}</p>}
      </div>
    </div>
  );
}
