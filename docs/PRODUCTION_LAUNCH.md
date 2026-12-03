# Daybridge production launch checklist

Audience: **Steve** (Daybridge owner) opening signup to strangers who connect Apple + Google calendars.

| Service | Current URL | Notes |
| --- | --- | --- |
| App (Vercel) | https://daybridge-ashy.vercel.app | May rename; update every URL below if you do |
| Worker (Fly) | https://daybridge-worker.fly.dev | Keep this stable |

Do **not** redeploy blindly while walking this list — configure Auth / OAuth / env first, then smoke-test.

---

## 1. Prerequisites already done

Confirm these are live before public signup:

- [x] Queue worker deployed on Fly (`https://daybridge-worker.fly.dev`)
- [x] `sync_jobs` migration applied (`supabase/migrations/002_sync_jobs.sql`)
- [x] Fly secrets set: `WORKER_SECRET`, `APP_ENCRYPTION_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `APP_URL`, `WORKER_PUBLIC_URL`
- [x] Health check: `curl -sS https://daybridge-worker.fly.dev/health` → `{"ok":"true"}` (or equivalent)

If any of the above are missing, fix infra first — strangers will hit a dead sync path.

---

## 2. Vercel env vars + turn off Deployment Protection

**Project:** Vercel → `daybridge` (or whatever the project is named) → **Settings → Environment Variables** (Production).

Set / verify:

| Variable | Value |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase **anon** key |
| `NEXT_PUBLIC_APP_URL` | `https://daybridge-ashy.vercel.app` (or new custom/Vercel URL) |
| `GOOGLE_CLIENT_ID` | Google OAuth Web client ID |
| `GOOGLE_CLIENT_SECRET` | Google OAuth Web client secret |
| `WORKER_URL` | `https://daybridge-worker.fly.dev` |
| `WORKER_SECRET` | Same value as Fly `WORKER_SECRET` |

Checklist:

- [ ] All seven vars present on **Production**
- [ ] After changing `NEXT_PUBLIC_*`, trigger a Production redeploy so the client bundle picks them up
- [ ] Fly `APP_URL` matches `NEXT_PUBLIC_APP_URL` (`fly secrets set APP_URL=https://daybridge-ashy.vercel.app -a daybridge-worker`)

**Deployment Protection (required for strangers):**

- [ ] Vercel → Project → **Settings → Deployment Protection** → disable protection on Production (or equivalent “public” setting)
- [ ] Incognito visit to `https://daybridge-ashy.vercel.app` shows Daybridge signup — **not** a Vercel login wall

---

## 3. Supabase Auth (email confirm, Site URL, redirects)

**Dashboard:** https://supabase.com/dashboard/project/<project-ref>/auth/url-configuration  
(Also: **Authentication → Providers → Email**)

### Email confirmation decision

Pick one and stick to it:

| Choice | When | Action |
| --- | --- | --- |
| **Confirm email ON** (safer) | You want verified inboxes | Leave “Confirm email” enabled; users must click the mail link before onboarding |
| **Confirm email OFF** (frictionless) | Fastest stranger signup for a POC | Authentication → Providers → Email → disable **Confirm email** |

- [ ] Decision recorded and setting matches it

### URLs

- [ ] **Site URL:** `https://daybridge-ashy.vercel.app`
- [ ] **Redirect URLs** include at least:
  - `https://daybridge-ashy.vercel.app/**`
  - `https://daybridge-ashy.vercel.app/login`
  - `https://daybridge-ashy.vercel.app/signup`
  - `http://localhost:3000/**` (local only; keep if you still develop locally)

If you rename the Vercel app or add a custom domain, update Site URL + Redirect URLs the same day.

---

## 4. Google Cloud OAuth publish / verify (hard gate)

**Until this ships, only Google “test users” can connect.** Strangers will fail Google OAuth with an unverified-app / access_denied style error.

Consoles:

- Consent screen: https://console.cloud.google.com/apis/credentials/consent
- Credentials (OAuth client): https://console.cloud.google.com/apis/credentials
- Calendar API: https://console.cloud.google.com/apis/library/calendar-json.googleapis.com

### A. Client + redirect (do even in Testing)

- [ ] OAuth client type: **Web application**
- [ ] Authorized redirect URIs include:
  - `https://daybridge-ashy.vercel.app/api/google/callback`
  - `http://localhost:3000/api/google/callback` (local)
- [ ] Scopes in use by Daybridge:
  - `https://www.googleapis.com/auth/calendar.events`
  - `https://www.googleapis.com/auth/userinfo.email`
- [ ] Google Calendar API **enabled** for the project

### B. Testing vs Production

| Mode | Who can connect Google | Owner action |
| --- | --- | --- |
| **Testing** | Only emails listed under **Test users** | Fine for you + a few friends; **not** for open signup |
| **Production (In production)** | Any Google account (after Google approves) | Required for strangers |

Checklist to leave Testing:

1. [ ] OAuth consent screen: app name, support email, logo, homepage, privacy policy, terms (URLs must be public)
2. [ ] Add scopes above; justify sensitive/restricted use (calendar write)
3. [ ] Publish app → status moves toward **In production**
4. [ ] Complete Google’s **verification** (and any security assessment Google requires for Calendar scopes). This can take days–weeks; it is the real launch blocker
5. [ ] Until verified/published: either keep inviting test users one-by-one, or do not advertise public signup

**After a Vercel rename:** update the redirect URI and consent homepage URLs immediately or Google connect breaks for everyone.

---

## 5. Apple app-specific password — user guidance

Strangers must **not** use their main Apple ID password. Daybridge expects an app-specific password.

Point users at:

1. https://account.apple.com/sign-in (or https://appleid.apple.com)
2. **Sign-In and Security → App-Specific Passwords**
3. Generate one named **Daybridge**
4. Paste Apple ID email + `xxxx-xxxx-xxxx-xxxx` into onboarding step 2

In-product copy already links “Open Apple sign-in” and shows the placeholder format. Optional owner extras:

- [ ] One-pager / FAQ: “Use an app-specific password, not your iCloud password”
- [ ] Note 2FA must be enabled on the Apple ID (Apple requirement for app-specific passwords)

---

## 6. Smoke test as a second user

Use a **fresh** email + Google account that is **not** your admin / first test user.

- [ ] Incognito → `https://daybridge-ashy.vercel.app` (no Vercel gate)
- [ ] Sign up at `/signup` (complete email confirm if enabled)
- [ ] Log in → onboarding
- [ ] **Continue with Google** → lands back on onboarding with Google connected (`?google=ok`)
- [ ] Connect iCloud with app-specific password → calendars list
- [ ] Select calendars → finish onboarding → dashboard
- [ ] Create a short event on Apple → appears on Google primary (within ~5 min or after Sync now)
- [ ] Create/edit on Google → mirrors to the writable Apple calendar
- [ ] Delete on Google → Apple copy removed (see §8)
- [ ] Confirm the second user’s data is siloed (not mixed with your account)

If Google OAuth fails for this second account while consent is still **Testing**, add them as a Test user or finish §4.

---

## 7. Optional: scale Fly to 2 machines

For ~100 users / queue headroom (see `docs/production-architecture-100.md`):

```bash
cd apps/worker
fly scale count 2 -a daybridge-worker
# confirm min running stays ≥1 and auto_stop is off so the claimer/scheduler stay warm
fly status -a daybridge-worker
```

- [ ] Two machines healthy in the target region
- [ ] `/health` still OK
- [ ] Jobs still claim without double-processing a single user

Skip until traffic justifies it; one warm machine is enough for early strangers.

---

## 8. Known caveat: bidirectional delete semantics

Deletes are intentional and tombstoned so sync does not resurrect events.

| Action | Expected result |
| --- | --- |
| Delete on **Apple** | Mapped Google event is deleted (except Google-native restricted types such as birthday/OOO — those unmap only) |
| Delete on **Google** | Mapped Apple event is deleted on writable calendars (**mirrors after the tombstone fix**) |
| Same event deleted once | Recorded in `tombstones` so the other side is not recreated on the next poll |

Tell early users: deleting in either calendar is treated as “gone everywhere” for that mapped event. Soft-delete / “keep on the other calendar” is not supported.

---

## Quick owner launch gate

Public signup is honest only when **all** of these are true:

1. Vercel is publicly reachable (no Deployment Protection)
2. Supabase Site URL / redirects match the live app URL
3. Google OAuth is **In production** and verification allows non–test-user accounts
4. Second-user smoke test passed end-to-end including Apple + Google connect and sync
