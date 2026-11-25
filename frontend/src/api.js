const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

// Secret returned once when a profile is created. The backend only lets this
// browser read or change that profile if the token is sent back.
export const TOKEN_KEY = "jobmatch-bd:profile-token";

async function request(path, options = {}) {
  const headers = options.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers["X-Profile-Token"] = token;

  const res = await fetch(`${API_URL}${path}`, {
    headers,
    ...options,
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `Request failed: ${res.status}`);
  }
  return res.json();
}

export const api = {
  createProfile: async (payload) => {
    const profile = await request("/profile", { method: "POST", body: JSON.stringify(payload) });
    localStorage.setItem(TOKEN_KEY, profile.access_token);
    return profile;
  },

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

  uploadCV: (id, file) => {
    const form = new FormData();
    form.append("file", file);
    return request(`/profile/${id}/cv`, { method: "POST", body: form });
  },

  seedJobs: () => request("/jobs/seed", { method: "POST" }),

  fetchJobs: (source) => {
    const params = source ? `?source=${source}` : "";
    return request(`/jobs/fetch${params}`, { method: "POST" });
  },

  getJobCount: () => request("/jobs/count"),

  getAllJobs: (limit = 500) => request(`/jobs?skip=0&limit=${limit}`),

  clearJobs: () => request("/jobs/clear", { method: "DELETE" }),

  getMatches: (profileId) => request(`/match/${profileId}`),

  shortlistJob: (profileId, jobId, status = "shortlisted") =>
    request("/shortlist", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId, job_id: jobId, status }),
    }),

  getShortlist: (profileId) => request(`/shortlist/${profileId}`),
};
