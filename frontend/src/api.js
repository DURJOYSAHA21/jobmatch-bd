import { errorMessage, RETRY_WAITS_MS, shouldRetry, WAKING_MESSAGE } from "./errors";
import { filterQuery } from "./filters";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

// Secret returned once when a profile is created. The backend only lets this
// browser read or change that profile if the token is sent back.
export const TOKEN_KEY = "jobmatch-bd:profile-token";

let refreshing = null;
// One shared refresh (two tabs/requests must not rotate twice and look
// like token reuse). Cookie is httpOnly; JS never sees the refresh token.
function refreshAccessToken() {
  refreshing ??= fetch(`${API_URL}/auth/refresh`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", "X-Refresh-Request": "1" },
    body: "{}",
  })
    .then(async (res) => {
      if (!res.ok) return false;
      const data = await res.json();
      localStorage.setItem(TOKEN_KEY, data.access_token);
      return true;
    })
    .catch(() => false)
    .finally(() => { refreshing = null; });
  return refreshing;
}

async function send(path, options = {}, retried = false) {
  const headers = options.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers["X-Profile-Token"] = token;
  // Auth calls carry the httpOnly refresh cookie (cross-site API).
  if (path.startsWith("/auth/")) options = { credentials: "include", ...options };

  let res;
  for (let attempt = 0; ; attempt += 1) {
    let failure = null;
    try {
      res = await fetch(`${API_URL}${path}`, { headers, ...options });
      if ([502, 503, 504].includes(res.status)) failure = res.status;
    } catch {
      failure = "network";
    }
    if (failure === null) break;
    if (!shouldRetry(options.method, failure, attempt)) throw new Error(WAKING_MESSAGE);
    await new Promise((resolve) => setTimeout(resolve, RETRY_WAITS_MS[attempt]));
  }
  if (!res.ok && !retried && !path.startsWith("/auth/") && [401, 403].includes(res.status)
      && localStorage.getItem(TOKEN_KEY) && (await refreshAccessToken())) {
    return send(path, options, true); // expired access token: retry once
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const err = new Error(errorMessage(body, res.status));
    err.status = res.status;
    throw err;
  }
  return res;
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function request(path, options = {}) {
  return (await send(path, options)).json();
}

// Keep the token from a response that signs this browser in.
async function loggedIn(pending) {
  const profile = await pending;
  localStorage.setItem(TOKEN_KEY, profile.access_token);
  return profile;
}

export const api = {
  updateProfile: (id, payload) =>
    request(`/profile/${id}`, { method: "PUT", body: JSON.stringify(payload) }),

  getProfile: (id) => request(`/profile/${id}`),

  // Sign in with a Google ID token. If this browser already has a profile,
  // send its id so the backend can keep it (it checks the token first).
  googleSignIn: async (credential, currentProfileId = null) => {
    const profile = await request("/auth/google", {
      method: "POST",
      body: JSON.stringify({ credential, profile_id: currentProfileId }),
    });
    localStorage.setItem(TOKEN_KEY, profile.access_token);
    return profile;
  },

  // Revokes only this browser's sign-in; other devices stay signed in.
  logout: () => request("/auth/logout", { method: "POST" }),

  // Email/password accounts. Sign-up sends a link; verify, login and reset
  // return the profile plus this browser's token, like googleSignIn.
  // profileId: this browser's anonymous profile, kept if its token matches.
  signup: (email, password, profileId = null) =>
    request("/auth/signup", {
      method: "POST",
      // adult: the form's "I am 18 or older" box, required to submit.
      body: JSON.stringify({ email, password, profile_id: profileId, adult: true }),
    }),

  // The password chosen at sign-up is needed too (proves it's the same person).
  verifyEmail: (token, password) =>
    loggedIn(request("/auth/verify", { method: "POST", body: JSON.stringify({ token, password }) })),

  resendVerification: (email) =>
    request("/auth/resend-verification", { method: "POST", body: JSON.stringify({ email }) }),

  login: (email, password) =>
    loggedIn(request("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) })),

  forgotPassword: (email) =>
    request("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }),

  resetPassword: (token, password) =>
    loggedIn(
      request("/auth/reset-password", { method: "POST", body: JSON.stringify({ token, password }) }),
    ),

  // Landing page numbers (cached 10 min on the server) and the operator details for the legal pages.
  getStats: () => request("/stats"),
  getAbout: () => request("/about"),

  // Structured CVs (backend/app/routers/cv.py).
  listCVs: (profileId) => request(`/cv/${profileId}/documents`),
  getCV: (profileId, docId) => request(`/cv/${profileId}/documents/${docId}`),
  createCV: (profileId, body) =>
    request(`/cv/${profileId}/documents`, { method: "POST", body: JSON.stringify(body) }),
  updateCV: (profileId, docId, body) =>
    request(`/cv/${profileId}/documents/${docId}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteCVDocument: (profileId, docId) =>
    request(`/cv/${profileId}/documents/${docId}`, { method: "DELETE" }),
  blankCV: (profileId) => request(`/cv/${profileId}/blank`, { method: "POST" }),
  // A draft to review, not saved: { data, ai_used, reason }.
  importCV: (profileId, file) => {
    const form = new FormData();
    form.append("file", file);
    return request(`/cv/${profileId}/import`, { method: "POST", body: form });
  },
  // The saved CV, still one block of text, sorted into sections: a draft like importCV's.
  splitCV: (profileId) => request(`/cv/${profileId}/split`, { method: "POST" }),
  giveAIConsent: (profileId) => request(`/cv/${profileId}/ai-consent`, { method: "POST" }),
  // body: exactly one of { job_id }, { text }, { url }.
  // PDF or Word file of a saved CV (format "pdf" | "docx"), downloaded as a blob (it needs the token).
  downloadCVFile: async (profileId, docId, format, filename) =>
    saveBlob(await (await send(`/cv/${profileId}/documents/${docId}/${format}`)).blob(), filename),
  reviewChange: (profileId, docId, changeId, decision) =>
    request(`/cv/${profileId}/documents/${docId}/review/${changeId}`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    }),
  tailorCV: (profileId, body) =>
    request(`/cv/${profileId}/tailor`, { method: "POST", body: JSON.stringify(body) }),

  deleteAccount: (id, password = "") =>
    request(`/profile/${id}`, { method: "DELETE", body: JSON.stringify({ confirm: "DELETE", password }) }),

  // The saved CV needs the profile token, so a plain <a href> can't fetch it:
  // download it as a blob and hand it to the browser.
  downloadCV: async (id, filename = "cv.pdf") => saveBlob(await (await send(`/profile/${id}/cv`)).blob(), filename),

  deleteCV: (id) => request(`/profile/${id}/cv`, { method: "DELETE" }),

  uploadCV: (id, file) => {
    const form = new FormData();
    form.append("file", file);
    return request(`/profile/${id}/cv`, { method: "POST", body: form });
  },

  getJobCount: () => request("/jobs/count"),

  getAllJobs: (filters = {}, limit = 100) => {
    const query = filterQuery(filters, { withScore: false });
    return request(`/jobs?skip=0&limit=${limit}${query ? `&${query}` : ""}`);
  },

  clearJobs: () => request("/jobs/clear", { method: "DELETE" }),

  getMatches: (profileId, filters = {}) => {
    const query = filterQuery(filters);
    return request(`/match/${profileId}${query ? `?${query}` : ""}`);
  },

  // One saved set per profile; the alert email uses it too.
  saveFilters: (profileId, filters) => {
    const body = Object.fromEntries(
      Object.entries(filters).filter(([, v]) => v !== "" && v !== null && v !== undefined)
    );
    return request(`/profile/${profileId}/filters`, { method: "PUT", body: JSON.stringify(body) });
  },

  getInsights: () => request("/insights"),

  shortlistJob: (profileId, jobId, status = "shortlisted") =>
    request("/shortlist", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId, job_id: jobId, status }),
    }),

  getShortlist: (profileId) => request(`/shortlist/${profileId}`),

  // Stage, notes or next step of one tracked job; fields left out stay as they are.
  updateApplication: (entryId, changes) =>
    request(`/shortlist/entry/${entryId}`, { method: "PATCH", body: JSON.stringify(changes) }),
};
