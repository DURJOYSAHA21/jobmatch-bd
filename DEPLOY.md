# Deploy JobMatch BD (Neon + Render + Vercel)

Follow these steps in order. Secrets stay in each host's dashboard — never commit `.env`.

## Prerequisites

- GitHub account (repo for this project)
- Free accounts: [Neon](https://neon.tech), [Render](https://render.com), [Vercel](https://vercel.com)

---

## 0. Push this repo to GitHub

From `jobmatch-bd/` (already initialized with an initial commit on `main`):

```powershell
# One-time: log in (opens browser / device code)
gh auth login

# Create a private or public repo and push
gh repo create jobmatch-bd --public --source=. --remote=origin --push
```

Or without `gh`: create an empty repo on github.com, then:

```powershell
git remote add origin https://github.com/YOUR_USERNAME/jobmatch-bd.git
git push -u origin main
```

---

## 1. Database — Neon

1. Create a project at https://console.neon.tech
2. Copy the connection string (use the **pooled** URL if Neon shows one), e.g.  
   `postgresql://user:pass@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require`
3. Keep it for Render's `DATABASE_URL`.

Tables are created automatically on backend startup.

---

## 2. Backend — Render

1. New → **Web Service** → connect the GitHub repo
2. Settings:
   - **Root Directory:** `backend`
   - **Runtime:** Python 3
   - **Build Command:** `pip install --upgrade pip && pip install --no-cache-dir -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - No PyTorch: embeddings run on ONNX Runtime (fastembed), so the API fits in 512 MB.
3. Environment variables:

| Key | Value |
|-----|--------|
| `DATABASE_URL` | Neon connection string |
| `PYTHON_VERSION` | `3.11.9` (required — Render defaults to a too-new Python) |
| `CORS_ORIGINS` | `https://YOUR-APP.vercel.app` (set after Vercel deploy, then redeploy) |
| `ADMIN_KEY` | Long random secret for admin endpoints (`python -c "import secrets; print(secrets.token_urlsafe(32))"`). Leave empty and they stay switched off |
| `FETCH_COOLDOWN_MINUTES` | Optional — minutes between visitor-triggered job fetches (default `30`) |
| `MAX_LINKEDIN_DETAILS` | Optional — LinkedIn job pages read per fetch for full descriptions (default `40`) |
| `RAPIDAPI_KEY` | Optional — for live JSearch fetch |
| `MAX_CV_MB` | Optional — largest CV upload in MB (default `2`); CVs are stored in the database |
| `MAX_TOTAL_CV_MB` | Optional — all CVs together may use at most this many MB (default `300`); new uploads are refused after that |
| `GOOGLE_CLIENT_ID` | Optional — turns on "Sign in with Google" (see [Google sign-in](#google-sign-in)) |
| `JOB_MAX_AGE_DAYS` | Optional — hide jobs with no deadline that no fetch has seen for this many days (default `45`, `0` = never) |
| `SMTP_HOST` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` | Optional — email alerts |

4. Deploy. Open `https://YOUR-SERVICE.onrender.com/` — expect `{"status":"ok","service":"jobmatch-bd-api"}`.
5. Seed sample jobs once:

```bash
curl -X POST https://YOUR-SERVICE.onrender.com/jobs/seed
```

**Note:** Free Render spins down after idle; first request (and first match) can take 30–60s while the MiniLM model downloads.

Alternatively apply the repo root [`render.yaml`](render.yaml) Blueprint and fill in the synced env vars.

---

## 3. Frontend — Vercel

1. Import the same GitHub repo at https://vercel.com/new
2. Settings:
   - **Root Directory:** `frontend`
   - **Framework Preset:** Vite
3. Environment variable:

| Key | Value |
|-----|--------|
| `VITE_API_URL` | `https://YOUR-SERVICE.onrender.com` (no trailing slash) |
| `VITE_GOOGLE_CLIENT_ID` | Optional — same value as `GOOGLE_CLIENT_ID` on Render |

4. Deploy. Copy the production URL (e.g. `https://jobmatch-bd.vercel.app`).
5. Back on Render: set `CORS_ORIGINS` to that exact origin (include `https://`), then **Manual Deploy**.

---

## 4. Verify

1. Open the Vercel URL
2. Create a profile (add email if you want alerts)
3. Load sample jobs or Fetch jobs
4. Check **Matches**, **All Jobs**, and **Shortlist**

If the browser shows CORS errors, `CORS_ORIGINS` on Render must match the Vercel origin exactly.

Admin-only calls send the key as a header:

```bash
curl https://YOUR-SERVICE.onrender.com/match/debug/self-check -H "X-Admin-Key: <ADMIN_KEY>"
curl -X DELETE https://YOUR-SERVICE.onrender.com/jobs/clear -H "X-Admin-Key: <ADMIN_KEY>"
curl -X POST https://YOUR-SERVICE.onrender.com/jobs/fetch -H "X-Admin-Key: <ADMIN_KEY>"   # skips the cooldown
```

### Daily job refresh

`.github/workflows/refresh-jobs.yml` fetches LinkedIn jobs every day at 06:00 Dhaka time and JSearch jobs every 3rd day (about 120 of the 200 free RapidAPI requests a month). Without it, no new jobs arrive and the site empties once every job is older than `JOB_MAX_AGE_DAYS`.

Each run makes one fetch, so it works without any setup. Optional: add the repo secret `ADMIN_KEY` (Settings → Secrets and variables → Actions) with the exact value from Render, so a manual run isn't blocked by the 30-minute cooldown.

Test it once: Actions → **Refresh jobs** → **Run workflow**.

If your API isn't at `https://jobmatch-bd.onrender.com`, change `API_URL` in the workflow. GitHub pauses scheduled workflows after 60 days without a commit; re-enable it from the Actions tab.

---

## Google sign-in

Optional. Without it the app works as before (profiles live in one browser).

1. <https://console.cloud.google.com/> → create or pick a project.
2. **APIs & Services → OAuth consent screen:** External, app name
   "JobMatch BD", your support email. Scopes: the defaults (`email`,
   `profile`, `openid`) are all it needs. **Publish** the app, otherwise only
   listed test users can sign in.
3. **APIs & Services → Credentials → Create credentials → OAuth client ID →
   Web application.** Under **Authorized JavaScript origins** add
   `https://YOUR-APP.vercel.app` and, for local dev, `http://localhost:5173`
   and `http://localhost` (Google needs both for localhost). No redirect URI
   is needed.
4. Copy the client ID (`…apps.googleusercontent.com`) into
   `GOOGLE_CLIENT_ID` on Render **and** `VITE_GOOGLE_CLIENT_ID` on Vercel,
   then redeploy both (Vite bakes `VITE_*` values in at build time).

Google doesn't accept wildcard origins, so the button won't work on Vercel
preview URLs unless you add each one.

---

## Upgrading an existing deployment

New database columns are added automatically when the backend starts
(`_ensure_schema()` in `backend/app/main.py`); there is no separate migration
step. See [CHANGES.md](CHANGES.md) for what each release needs, e.g. step 2
needs `ADMIN_KEY` set on Render.

---

## Env cheat sheet

**Render (backend):** `DATABASE_URL`, `CORS_ORIGINS`, `PYTHON_VERSION`, `ADMIN_KEY`, optional `GOOGLE_CLIENT_ID`, optional `JOB_MAX_AGE_DAYS`, optional `FETCH_COOLDOWN_MINUTES`, optional `RAPIDAPI_KEY`, optional SMTP_*  

**Vercel (frontend):** `VITE_API_URL`, optional `VITE_GOOGLE_CLIENT_ID`
