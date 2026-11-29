# Daybridge Cloud Deploy v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Daybridge deployable and actually deployed: FastAPI worker on Fly with a boot-time sync loop, Next.js web on Vercel, scrubbed env templates, and a README deploy runbook.

**Architecture:** Keep the split stack from the design. Production worker is FastAPI (`calbridge.api`) started via `python -m calbridge` / uvicorn. A FastAPI lifespan starts the ~60s tenant sync loop. Web stays on Vercel and calls the worker with `WORKER_SECRET`.

**Tech Stack:** FastAPI, uvicorn, Fly.io Docker Machines, Vercel (Next.js 15), Supabase (existing), pytest + httpx/starlette TestClient.

**Spec:** `docs/superpowers/specs/2026-11-28-cloud-deploy-v1-design.md`

## Global Constraints

- Personal deploy only; Google OAuth stays in testing mode
- Platform URLs only (`*.vercel.app`, `*.fly.dev`); no custom domain
- No billing, failure emails, account-deletion polish, or sync-engine rewrites
- Do not commit real secrets; `.env.example` files are placeholders only
- Base branch for PRs is `m`
- Branch name pattern: `cursor/<descriptive-name>-a13d`

## File map

| File | Responsibility |
| --- | --- |
| `apps/worker/src/calbridge/api.py` | FastAPI routes + lifespan that starts sync loop |
| `apps/worker/src/calbridge/__main__.py` | uvicorn entry (already correct on `m`) |
| `apps/worker/Dockerfile` | Image CMD for production |
| `apps/worker/fly.toml` | Fly Machine size, HTTP service, health check |
| `apps/worker/.env.example` | Placeholder worker env |
| `apps/web/.env.example` | Placeholder web env |
| `apps/worker/tests/test_api.py` | Health + lifespan loop-start coverage |
| `README.md` | Local + Deploy checklist |

---

### Task 1: Boot-time sync loop on FastAPI

**Files:**
- Modify: `apps/worker/src/calbridge/api.py`
- Create: `apps/worker/tests/test_api.py`

**Interfaces:**
- Consumes: `Store.active_user_ids() -> list[str]`, `run_user_sync(store, user_id, client_id, client_secret) -> dict`
- Produces: FastAPI `app` with lifespan that schedules `_loop()` once on startup; `GET /health` unchanged

- [ ] **Step 1: Write the failing test**

Create `apps/worker/tests/test_api.py`:

```python
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient


def test_health_ok():
    from calbridge.api import app

    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": "true"}


def test_lifespan_starts_sync_loop():
    from calbridge import api as api_mod

    fake_store = MagicMock()
    fake_store.active_user_ids.return_value = []

    with (
        patch.object(api_mod, "_store", return_value=fake_store),
        patch.object(api_mod.asyncio, "create_task", wraps=api_mod.asyncio.create_task) as create_task,
        TestClient(api_mod.app) as client,
    ):
        assert client.get("/health").status_code == 200
        assert create_task.called
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd apps/worker && python -m pytest tests/test_api.py -v`
Expected: FAIL — lifespan does not call `create_task` yet (or import/TestClient issues until lifespan is added).

- [ ] **Step 3: Implement lifespan in `api.py`**

Replace the module-level `app = FastAPI(...)` and keep `/run-loop` as an optional manual kick. Core change:

```python
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

app = FastAPI(title="Daybridge worker", lifespan=lifespan)
```

Ensure `_loop` catches per-user errors (already does) and sleeps 60s. Guard against double-start if `/run-loop` is also hit (module-level `_loop_started` flag set True in lifespan and checked in `/run-loop`).

- [ ] **Step 4: Run tests**

Run: `cd apps/worker && python -m pytest -q`
Expected: all PASS (including new `test_api.py`).

- [ ] **Step 5: Commit**

```bash
git add apps/worker/src/calbridge/api.py apps/worker/tests/test_api.py
git commit -m "feat(worker): start sync loop on FastAPI boot"
```

---

### Task 2: Fly packaging

**Files:**
- Modify: `apps/worker/Dockerfile`
- Create: `apps/worker/fly.toml`

**Interfaces:**
- Consumes: `python -m calbridge` entry from Task 1 / existing `__main__.py`
- Produces: Docker image exposing 8080; Fly app config with health check on `/health`

- [ ] **Step 1: Update Dockerfile CMD explicitly**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml /app/pyproject.toml
COPY src /app/src
RUN pip install --no-cache-dir .
EXPOSE 8080
ENV HOST=0.0.0.0
ENV PORT=8080
CMD ["python", "-m", "calbridge"]
```

- [ ] **Step 2: Add `fly.toml`**

```toml
app = "daybridge-worker"
primary_region = "lhr"

[build]
  dockerfile = "Dockerfile"

[http_service]
  internal_port = 8080
  force_https = true
  auto_stop_machines = false
  auto_start_machines = true
  min_machines_running = 1

  [[http_service.checks]]
    interval = "15s"
    timeout = "5s"
    grace_period = "20s"
    method = "GET"
    path = "/health"

[[vm]]
  size = "shared-cpu-1x"
  memory = "256mb"
```

Use `lhr` (London) unless `fly` suggests otherwise for the account; adjust `app` name if taken.

- [ ] **Step 3: Commit**

```bash
git add apps/worker/Dockerfile apps/worker/fly.toml
git commit -m "chore(worker): add Fly.toml and production Docker env"
```

---

### Task 3: Env templates + README deploy runbook

**Files:**
- Create/restore: `apps/web/.env.example`
- Modify: `apps/worker/.env.example`
- Modify: `README.md`

- [ ] **Step 1: Write placeholder env examples**

`apps/worker/.env.example`:

```
WORKER_SECRET=change-me
APP_ENCRYPTION_KEY=
SUPABASE_URL=
SUPABASE_SERVICE_ROLE_KEY=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
APP_URL=http://localhost:3000
HOST=0.0.0.0
PORT=8080
```

`apps/web/.env.example`:

```
NEXT_PUBLIC_SUPABASE_URL=
NEXT_PUBLIC_SUPABASE_ANON_KEY=
NEXT_PUBLIC_APP_URL=http://localhost:3000
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
WORKER_URL=http://127.0.0.1:8080
WORKER_SECRET=change-me
```

Verify no real JWTs, Fernet keys, or Google secrets appear in either file.

- [ ] **Step 2: Update README**

Keep existing local setup. Add a **Deploy** section covering:

1. Apply `supabase/migrations/001_init.sql` (already done for existing project)
2. Generate `APP_ENCRYPTION_KEY` with Fernet
3. `fly auth login` / `fly apps create daybridge-worker` / `fly secrets set ...` / `fly deploy` from `apps/worker`
4. `vercel --cwd apps/web` (or link project); set env including `WORKER_URL=https://daybridge-worker.fly.dev`
5. Set Fly `APP_URL` to the Vercel URL; set web `NEXT_PUBLIC_APP_URL` to the same; redeploy web once
6. Google Cloud Console → add `https://<vercel-host>/api/google/callback`
7. Smoke: `curl https://daybridge-worker.fly.dev/health` and open the Vercel URL

- [ ] **Step 3: Commit**

```bash
git add apps/web/.env.example apps/worker/.env.example README.md
git commit -m "docs: scrub env examples and add cloud deploy runbook"
```

---

### Task 4: Deploy worker to Fly + web to Vercel

**Files:** none required beyond prior tasks (ops)

- [ ] **Step 1: Install / auth Fly CLI**

```bash
command -v fly || brew install flyctl
fly auth whoami || fly auth login
```

If interactive login is blocked in this environment, stop and report the blocker with exact next human step.

- [ ] **Step 2: Deploy worker**

From `apps/worker`, with secrets sourced from local `apps/worker/.env` (not committed):

```bash
fly apps create daybridge-worker --org personal || true
fly secrets set WORKER_SECRET=... APP_ENCRYPTION_KEY=... SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... GOOGLE_CLIENT_ID=... GOOGLE_CLIENT_SECRET=... APP_URL=http://localhost:3000
fly deploy
curl -sS https://daybridge-worker.fly.dev/health
```

Expected: `{"ok":"true"}`. Note the real hostname if the app name differs.

- [ ] **Step 3: Deploy web to Vercel**

```bash
vercel whoami || vercel login
cd apps/web && vercel --yes --prod
```

Set env vars in Vercel (CLI `vercel env add` or dashboard): Supabase public keys, Google OAuth, `WORKER_URL`, `WORKER_SECRET`, `NEXT_PUBLIC_APP_URL` (update after first URL is known).

- [ ] **Step 4: Cross-wire URLs**

1. Set Fly secret `APP_URL` to the Vercel URL
2. Set Vercel `NEXT_PUBLIC_APP_URL` + `WORKER_URL` and redeploy web
3. Document the Google redirect URI for the operator

- [ ] **Step 5: Commit any hostname notes into README if they are stable**

```bash
git add README.md
git commit -m "docs: record deployed Fly/Vercel hostnames"
```

Only if real hostnames are known and non-secret.

---

### Task 5: Verify + open implementation PR

- [ ] **Step 1: Re-run worker tests**

`cd apps/worker && python -m pytest -q` → all PASS

- [ ] **Step 2: Smoke checks**

- `curl https://<worker>/health` → `{"ok":"true"}`
- `curl -I https://<vercel-app>/` → 200/307 (app loads)

- [ ] **Step 3: Push branch and open PR against `m`**

Title: `Deploy Daybridge cloud v1`
Body: summary of FastAPI lifespan loop, Fly/Vercel packaging, env scrub, deploy URLs, Google redirect URI to add.

- [ ] **Step 4: Done criteria checklist**

Match design success criteria 1–6. Live calendar event sync is **not** required.

---

## Self-review (plan vs spec)

| Spec requirement | Task |
| --- | --- |
| FastAPI production entry + boot sync loop | Task 1 |
| Fly Dockerfile / fly.toml / health | Task 2 |
| Vercel + Fly actual deploy | Task 4 |
| Scrub secrets + README deploy | Task 3 |
| pytest green | Tasks 1 + 5 |
| Google redirect documented | Tasks 3 + 4 |
| No billing / custom domain / engine rewrite | Global constraints |
