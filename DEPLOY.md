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
   - Requirements pin **CPU-only** `torch` (no NVIDIA CUDA downloads).
3. Environment variables:

| Key | Value |
|-----|--------|
| `DATABASE_URL` | Neon connection string |
| `PYTHON_VERSION` | `3.11.9` (required — Render defaults to a too-new Python) |
| `CORS_ORIGINS` | `https://YOUR-APP.vercel.app` (set after Vercel deploy, then redeploy) |
| `ADMIN_KEY` | Long random secret for admin endpoints (`python -c "import secrets; print(secrets.token_urlsafe(32))"`). Leave empty and they stay switched off |
| `FETCH_COOLDOWN_MINUTES` | Optional — minutes between visitor-triggered job fetches (default `30`) |
| `RAPIDAPI_KEY` | Optional — for live JSearch fetch |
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

---

## Upgrading an existing deployment

New database columns are added automatically when the backend starts
(`_ensure_schema()` in `backend/app/main.py`); there is no separate migration
step. See [CHANGES.md](CHANGES.md) for what each release needs, e.g. step 2
needs `ADMIN_KEY` set on Render.

---

## Env cheat sheet

**Render (backend):** `DATABASE_URL`, `CORS_ORIGINS`, `PYTHON_VERSION`, `ADMIN_KEY`, optional `FETCH_COOLDOWN_MINUTES`, optional `RAPIDAPI_KEY`, optional SMTP_*  

**Vercel (frontend):** `VITE_API_URL`
