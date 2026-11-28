# Daybridge cloud deploy v1 — design

## Goal

Take the existing Daybridge POC (Next.js web + Python worker + Supabase) from local-only to a **personal cloud deployment**: web on Vercel (`*.vercel.app`), worker on Fly.io (`*.fly.dev`), Google OAuth left in **testing mode**. No billing, no public Google verification pack, no custom domain.

## Locked decisions

| Decision | Choice |
| --- | --- |
| Audience | Operator only (you + Google test users) |
| Web host | Vercel, platform URL |
| Worker host | Fly.io, platform URL |
| Sync scheduling | In-process ~60s loop started on worker boot |
| Production worker API | FastAPI (`calbridge.api`) |
| Local-only UI | `http_api.py` / `web_ui.py` remain in repo but are **not** the production CMD |
| Deploy execution | Agent installs Fly CLI if needed and runs Vercel + Fly deploys |
| Google OAuth | Testing mode; production redirect URI documented and added after first Vercel URL is known |

## Architecture

```
Customer browser
      │
      ▼
Next.js on Vercel  ──(server routes + X-Worker-Secret)──►  FastAPI worker on Fly
      │                                                         │
      ▼                                                         ▼
Supabase Auth (sessions)                              Supabase Postgres (service role)
                                                              │
                                              ┌───────────────┴───────────────┐
                                              ▼                               ▼
                                         iCloud CalDAV                  Google Calendar API
```

- **Web (`apps/web`)**: signup/login, onboarding, dashboard, Google OAuth start/callback. Browser talks to Supabase as the authenticated user. Server routes call the worker with `WORKER_SECRET`.
- **Worker (`apps/worker`)**: FastAPI app exposes `/health`, `/google`, `/icloud/discover`, `/icloud/calendars`, `/sync`. A lifespan hook starts a background loop that syncs every `active` tenant about every 60 seconds.
- **Database**: existing dedicated Supabase project (Auth + RLS + encrypted credential columns). Unchanged schema for this pass unless a deploy blocker appears.
- **Secrets**: shared `APP_ENCRYPTION_KEY` (Fernet); Google client id/secret on web + worker; Supabase service role only on worker and web server routes; never in client bundles.

## Deploy packaging

### Web → Vercel

- Deploy root: `apps/web`
- Env vars: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_APP_URL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `WORKER_URL`, `WORKER_SECRET`, plus any server-only Supabase keys already required by API routes
- After first deploy: set `NEXT_PUBLIC_APP_URL` to the real `https://<project>.vercel.app` and redeploy once
- Google Cloud Console: add `https://<project>.vercel.app/api/google/callback` (keep localhost for local)

### Worker → Fly.io

- App name suggestion: `daybridge-worker`
- `fly.toml`: shared-cpu-1x / 256MB, HTTP on port 8080, health check `GET /health`
- Dockerfile CMD: `uvicorn calbridge.api:app --host 0.0.0.0 --port 8080`
- Auto-start sync loop on process start (no manual `POST /run-loop`)
- Secrets: `WORKER_SECRET`, `APP_ENCRYPTION_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `APP_URL` (Vercel URL)

### Repo hygiene

- `.env.example` files contain **placeholders only** (scrub any real keys currently present)
- `.gitignore` continues to exclude `.env` / `.env.local`
- README gains a Deploy checklist (Vercel, Fly, Google redirect)
- Local `dev.sh` / localhost flow remains usable

## In scope

1. Switch production entrypoint to FastAPI + uvicorn; start sync loop on boot
2. Add Fly Dockerfile/`fly.toml` health wiring
3. Deploy `apps/web` to Vercel and worker to Fly
4. Scrub example secrets; document env vars and deploy steps
5. Confirm Fly `/health` and Vercel app load
6. Keep `pytest` green for the worker

## Out of scope

- Billing, teams, public Google OAuth verification / security assessment
- Failure emails, account-deletion polish
- Custom domain / DNS
- Sync-engine behaviour changes (recurrence, mapping) beyond what boot-in-cloud requires
- Mandatory deletion of `http_api.py` / `web_ui.py` (optional only if they block deploy)

## Success criteria

1. `https://<app>.fly.dev/health` returns `{"ok":"true"}` and the sync loop runs without a manual `/run-loop` kick
2. `https://<project>.vercel.app` serves signup/login/onboarding/dashboard
3. Vercel `WORKER_URL` → Fly; Fly `APP_URL` → Vercel; Google production redirect URI documented (and added once the Vercel URL is known)
4. No real tokens in committed example env files; README has a copy-paste deploy checklist
5. `pytest` in `apps/worker` passes
6. Local localhost workflow still works

**Not required for done:** first live calendar event sync on the deployed stack (still needs the operator’s iCloud app-specific password + Google test user after the redirect URI is updated).

## Implementation order (for the plan)

1. Harden worker production entrypoint (FastAPI lifespan loop, Dockerfile CMD, health)
2. Scrub env examples + README deploy section
3. Install Fly CLI if missing; create/deploy Fly app with secrets
4. Deploy Vercel web with env; set `NEXT_PUBLIC_APP_URL`; point `WORKER_URL` at Fly
5. Document Google redirect URI; verify health + web load + pytest
6. Commit and open PR against `m`
