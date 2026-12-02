"use client";

import { FormEvent, useMemo, useState } from "react";
import { useRouter } from "next/navigation";

type CalendarRow = {
  href: string;
  display_name: string;
  writable: boolean;
  enabled?: boolean;
};

export function OnboardingWizard({
  googleConnected,
  googleEmail,
}: {
  googleConnected: boolean;
  googleEmail: string | null;
}) {
  const router = useRouter();
  const [appleId, setAppleId] = useState("");
  const [appPassword, setAppPassword] = useState("");
  const [calendars, setCalendars] = useState<CalendarRow[]>([]);
  const [defaultHref, setDefaultHref] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const step = useMemo(() => {
    if (!googleConnected) return 1;
    if (calendars.length === 0) return 2;
    return 3;
  }, [googleConnected, calendars.length]);

  async function discover(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    const response = await fetch("/api/icloud/discover", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ apple_id: appleId, app_password: appPassword }),
    });
    const data = await response.json();
    setPending(false);
    if (!response.ok) {
      setError(data.error ?? "Could not reach iCloud");
      return;
    }
    const rows: CalendarRow[] = (data.calendars ?? []).map((row: CalendarRow) => ({
      ...row,
      enabled: true,
    }));
    setCalendars(rows);
    const firstWritable = rows.find((row) => row.writable)?.href ?? rows[0]?.href ?? "";
    setDefaultHref(firstWritable);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      const response = await fetch("/api/icloud/calendars", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ calendars, default_href: defaultHref }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(data.error ?? "Could not save calendars");
        return;
      }
      // Kick sync in the background. Awaiting the full first sync freezes the
      // button (and can time out on Vercel) while the worker copies hundreds of
      // events; the worker loop also picks up status=active within ~60s.
      void fetch("/api/sync", { method: "POST" }).catch(() => undefined);
      router.push("/dashboard");
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not finish onboarding");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <ol className="grid gap-3 text-sm text-muted sm:grid-cols-3">
        <li className={`rounded-lg border px-3 py-2 ${step === 1 ? "border-signal/80 bg-signal/10 text-ink" : "border-line/80 bg-surface-soft/55"}`}>
          1 Google
        </li>
        <li className={`rounded-lg border px-3 py-2 ${step === 2 ? "border-signal/80 bg-signal/10 text-ink" : "border-line/80 bg-surface-soft/55"}`}>
          2 iCloud
        </li>
        <li className={`rounded-lg border px-3 py-2 ${step === 3 ? "border-signal/80 bg-signal/10 text-ink" : "border-line/80 bg-surface-soft/55"}`}>
          3 Calendars
        </li>
      </ol>

      {step === 1 ? (
        <section className="rounded-xl border border-line/90 bg-surface-soft/65 p-6">
          <h2 className="display text-3xl">Connect Gmail</h2>
          <p className="mt-2 text-sm leading-relaxed text-muted sm:text-base">
            Daybridge writes Apple meetings onto your Default Google Calendar.
          </p>
          <a
            href="/api/google/start"
            className="btn-primary mt-6 inline-block px-5 py-2.5 text-sm font-medium"
          >
            Continue with Google
          </a>
        </section>
      ) : null}

      {step === 2 ? (
        <section className="rounded-xl border border-line/90 bg-surface-soft/65 p-6">
          <h2 className="display text-3xl">Connect iCloud</h2>
          <p className="mt-2 text-sm leading-relaxed text-muted sm:text-base">
            Google is connected{googleEmail ? ` as ${googleEmail}` : ""}. Create an
            Apple app-specific password, then paste it here.
          </p>
          <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center">
            <a
              className="btn-secondary inline-block px-4 py-2.5 text-sm font-medium text-center"
              href="https://account.apple.com/sign-in"
              target="_blank"
              rel="noreferrer"
            >
              Open Apple sign-in
            </a>
            <p className="text-xs text-muted">
              After sign-in: Sign-In and Security → App-Specific Passwords
            </p>
          </div>
          <form onSubmit={discover} className="mt-6 flex flex-col gap-3">
            <input
              type="email"
              required
              placeholder="Apple ID email"
              value={appleId}
              onChange={(e) => setAppleId(e.target.value)}
              className="field px-3.5 py-2.5 text-sm"
            />
            <input
              type="password"
              required
              placeholder="xxxx-xxxx-xxxx-xxxx"
              value={appPassword}
              onChange={(e) => setAppPassword(e.target.value)}
              className="field px-3.5 py-2.5 text-sm"
            />
            <button className="btn-primary px-4 py-2.5 text-sm font-medium" disabled={pending}>
              {pending ? "Checking iCloud…" : "List my calendars"}
            </button>
          </form>
        </section>
      ) : null}

      {step === 3 ? (
        <form onSubmit={save} className="rounded-xl border border-line/90 bg-surface-soft/65 p-6">
          <h2 className="display text-3xl">Choose calendars</h2>
          <p className="mt-2 text-sm leading-relaxed text-muted sm:text-base">
            Shared calendars appear here if they are on your iCloud account. Read-only ones
            sync Apple → Google only.
          </p>
          <ul className="mt-6 flex flex-col gap-3">
            {calendars.map((calendar) => (
              <li key={calendar.href} className="flex items-start justify-between gap-4 rounded-lg border border-line/75 bg-surface-elevated p-3">
                <label className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    checked={calendar.enabled !== false}
                    onChange={(e) =>
                      setCalendars((rows) =>
                        rows.map((row) =>
                          row.href === calendar.href ? { ...row, enabled: e.target.checked } : row
                        )
                      )
                    }
                  />
                  <span>
                    <span className="block font-medium">{calendar.display_name}</span>
                    <span className="text-xs text-muted">
                      {calendar.writable ? "Writable" : "Read-only shared"}
                    </span>
                  </span>
                </label>
                {calendar.writable ? (
                  <label className="text-xs text-muted">
                    <input
                      type="radio"
                      name="default"
                      checked={defaultHref === calendar.href}
                      onChange={() => setDefaultHref(calendar.href)}
                    />{" "}
                    Default Google Calendar
                  </label>
                ) : null}
              </li>
            ))}
          </ul>
          <button className="btn-primary mt-6 px-4 py-2.5 text-sm font-medium" disabled={pending || !defaultHref}>
            {pending ? "Starting first sync…" : "Finish and sync"}
          </button>
        </form>
      ) : null}

      {error ? <p className="text-sm text-ribbon">{error}</p> : null}
    </div>
  );
}
