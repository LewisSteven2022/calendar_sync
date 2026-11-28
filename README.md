# Daybridge (POC)

Two-way sync from **iCloud calendars** (including shared calendars on the account) into a customer’s **primary Gmail calendar**. Google-created events write back to one default iCloud calendar. Each login is siloed in Supabase.

This is a proof of concept: web onboarding + Python worker. Not yet a billed product, and Google OAuth stays in testing mode until you complete Google’s verification.

## What you run

1. **Supabase** — Auth + Postgres (apply `supabase/migrations/001_init.sql`)
2. **Web app** — Next.js onboarding (`apps/web`)
3. **Worker** — FastAPI CalDAV + Google Calendar API (`apps/worker`)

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

Put the result in the worker as `APP_ENCRYPTION_KEY`.

### 3. Google Cloud

1. Create a project, enable **Google Calendar API**
2. OAuth consent screen, testing mode, your Gmail as a test user
3. OAuth client type **Web application**
4. Redirect URI: `http://localhost:3000/api/google/callback`
5. Scopes: `https://www.googleapis.com/auth/calendar.events` and `userinfo.email`

Copy client id/secret into both `apps/web/.env.local` and `apps/worker/.env`.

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
python -m calbridge
```

Web:

```bash
cd apps/web
cp .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000`, sign up, connect Google, connect iCloud, pick calendars, then **Sync now** on the dashboard.

Leave the worker running. `/run-loop` (POST with `X-Worker-Secret`) starts a 60-second poll of every `active` tenant.

## Tests

```bash
cd apps/worker
pytest -q
```
