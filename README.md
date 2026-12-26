# Daybridge (POC)

Two-way sync from **iCloud calendars** (including shared calendars on the account) into a customer’s **primary Gmail calendar**. Google-created events write back to one default iCloud calendar. Each login is siloed in Supabase.

This is a proof of concept: web onboarding + Python worker. Not yet a billed product, and Google OAuth stays in testing mode until you complete Google’s verification.

## What you run

1. **Supabase** — Auth + Postgres (apply `supabase/migrations/001_init.sql`)
2. **Web app** — Next.js onboarding (`apps/web`) on Vercel
3. **Worker** — FastAPI CalDAV + Google Calendar API (`apps/worker`) on Fly.io

## One-time setup

### 1. Supabase

Create a new project (do not reuse another product’s database). In the SQL editor, run `supabase/migrations/001_init.sql`. Enable Email auth.

Copy:

- Project URL → `NEXT_PUBLIC_SUPABASE_URL` and `SUPABASE_URL`
- `anon` key → `NEXT_PUBLIC_SUPABASE_ANON_KEY`
- `service_role` key → `SUPABASE_SERVICE_ROLE_KEY` (worker only)

### 2. Encryption key

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Put the result in the worker as `APP_ENCRYPTION_KEY`. Use the **same** key in every environment that encrypts/decrypts tokens.

### 3. Google Cloud

1. Create a project, enable **Google Calendar API**
2. OAuth consent screen, testing mode, your Gmail as a test user
3. OAuth client type **Web application**
4. Redirect URIs:
   - Local: `http://localhost:3000/api/google/callback`
   - Production: `https://<your-vercel-app>.vercel.app/api/google/callback`
5. Scopes: `https://www.googleapis.com/auth/calendar.events` and `userinfo.email`

Copy client id/secret into both `apps/web/.env.local` and `apps/worker/.env` (and into Vercel / Fly secrets for deploy).

### 4. Apple

Customers (and you) create an [app-specific password](https://account.apple.com) named Daybridge. Do not use the main Apple ID password.

## Run locally

Worker:

```bash
cd apps/worker
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
# fill .env with real values
python -m calbridge
```

The worker starts a ~60s sync loop on boot (no manual `/run-loop` needed). `POST /run-loop` remains available as an ops no-op if the loop is already running.

Web:

```bash
cd apps/web
cp .env.example .env.local
# fill .env.local; WORKER_URL=http://127.0.0.1:8080
npm install
npm run dev
```

Open `http://localhost:3000`, sign up, connect Google, connect iCloud, pick calendars, then **Sync now** on the dashboard.

## Deploy (personal v1)

Platform URLs only: web on `*.vercel.app`, worker on `*.fly.dev`. Google OAuth stays in testing mode.

### A. Worker on Fly.io

```bash
# once
brew install flyctl   # or curl -L https://fly.io/install.sh | sh
fly auth login

cd apps/worker
fly apps create daybridge-worker --org personal   # skip if app exists
fly secrets set \
  WORKER_SECRET=... \
  APP_ENCRYPTION_KEY=... \
  SUPABASE_URL=... \
  SUPABASE_SERVICE_ROLE_KEY=... \
  GOOGLE_CLIENT_ID=... \
  GOOGLE_CLIENT_SECRET=... \
  APP_URL=https://PLACEHOLDER.vercel.app

fly deploy
curl -sS https://daybridge-worker.fly.dev/health
# expect {"ok":"true"}
```

Keep `auto_stop_machines = "stop"` / `min_machines_running = 0` / `auto_start_machines = true` so the worker sleeps when idle. GitHub Actions wakes it every 30 minutes from 08:00 through 19:00 Europe/Jersey (`GET /health`); dashboard **Sync now** also auto-starts it. Do not set `min_machines_running = 1` or `auto_stop_machines = "off"` unless you want 24/7 billing again.

### B. Web on Vercel

```bash
cd apps/web
vercel login
vercel link   # create/link project rooted at apps/web
vercel env add NEXT_PUBLIC_SUPABASE_URL
vercel env add NEXT_PUBLIC_SUPABASE_ANON_KEY
vercel env add NEXT_PUBLIC_APP_URL          # set after first deploy if needed
vercel env add GOOGLE_CLIENT_ID
vercel env add GOOGLE_CLIENT_SECRET
vercel env add WORKER_URL                   # https://daybridge-worker.fly.dev
vercel env add WORKER_SECRET
vercel --prod
```

After the first production URL is known:

1. Set Vercel `NEXT_PUBLIC_APP_URL=https://<project>.vercel.app` and redeploy
2. Set Fly `APP_URL` to the same URL: `fly secrets set APP_URL=https://<project>.vercel.app`
3. In Google Cloud Console → OAuth client → add redirect URI `https://<project>.vercel.app/api/google/callback`

### C. Current personal deploy (v1)

| Service | URL |
| --- | --- |
| Web | https://daybridge-ashy.vercel.app |
| Worker | https://daybridge-worker.fly.dev |

Google OAuth production redirect to add in Google Cloud Console:

`https://daybridge-ashy.vercel.app/api/google/callback`

(Keep `http://localhost:3000/api/google/callback` for local.)

If the site asks for a Vercel login before Daybridge signup, turn off **Deployment Protection** for the `daybridge` project (Vercel → Project → Settings → Deployment Protection) or approve yourself as a visitor.

### D. Smoke checklist

- [x] `curl https://daybridge-worker.fly.dev/health` → `{"ok":"true"}`
- [x] `https://daybridge-ashy.vercel.app` returns HTTP 200
- [ ] Google redirect URI includes the Vercel callback (testing-mode test users only)
- [x] Local `pytest` still passes in `apps/worker`

Live calendar sync on the deployed stack still requires your iCloud app-specific password and a Google test-user account after the redirect URI is updated.

## Tests

```bash
cd apps/worker
pytest -q
```

## Design / plan

- Spec: `docs/superpowers/specs/2026-11-28-cloud-deploy-v1-design.md`
- Plan: `docs/superpowers/plans/2026-11-28-cloud-deploy-v1.md`
