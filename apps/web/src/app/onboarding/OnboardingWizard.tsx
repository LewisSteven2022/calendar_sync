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
    const response = await fetch("/api/icloud/calendars", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ calendars, default_href: defaultHref }),
    });
    const data = await response.json();
    setPending(false);
    if (!response.ok) {
      setError(data.error ?? "Could not save calendars");
      return;
    }
    await fetch("/api/sync", { method: "POST" });
    router.push("/dashboard");
    router.refresh();
  }

  return (
    <div className="flex flex-col gap-8">
      <ol className="flex gap-4 text-sm text-muted">
        <li className={step === 1 ? "text-ink" : ""}>1 Google</li>
        <li className={step === 2 ? "text-ink" : ""}>2 iCloud</li>
        <li className={step === 3 ? "text-ink" : ""}>3 Calendars</li>
      </ol>

      {step === 1 ? (
        <section className="rounded-lg border border-line bg-card p-6">
          <h2 className="display text-3xl">Connect Gmail</h2>
          <p className="mt-2 text-muted">
            Daybridge writes Apple meetings onto your primary Google calendar.
          </p>
          <a
            href="/api/google/start"
            className="mt-6 inline-block rounded-md bg-ink px-5 py-2.5 text-white"
          >
            Continue with Google
          </a>
        </section>
      ) : null}

      {step === 2 ? (
        <section className="rounded-lg border border-line bg-card p-6">
          <h2 className="display text-3xl">Connect iCloud</h2>
          <p className="mt-2 text-muted">
            Google is connected{googleEmail ? ` as ${googleEmail}` : ""}. Apple does not
            allow Sign in with Apple for Calendar, so you need an app-specific password.
          </p>
          <ol className="mt-4 list-decimal space-y-2 pl-5 text-sm text-muted">
            <li>
              Open{" "}
              <a className="text-signal underline" href="https://account.apple.com" target="_blank" rel="noreferrer">
                account.apple.com
              </a>
            </li>
            <li>Sign-In and Security → App-Specific Passwords</li>
            <li>Generate one named Daybridge, then paste it below</li>
          </ol>
          <form onSubmit={discover} className="mt-6 flex flex-col gap-3">
            <input
              type="email"
              required
              placeholder="Apple ID email"
              value={appleId}
              onChange={(e) => setAppleId(e.target.value)}
              className="rounded-md border border-line bg-white px-3 py-2"
            />
            <input
              type="password"
              required
              placeholder="xxxx-xxxx-xxxx-xxxx"
              value={appPassword}
              onChange={(e) => setAppPassword(e.target.value)}
              className="rounded-md border border-line bg-white px-3 py-2"
            />
            <button className="rounded-md bg-ink px-4 py-2.5 text-white" disabled={pending}>
              {pending ? "Checking iCloud…" : "List my calendars"}
            </button>
          </form>
        </section>
      ) : null}

      {step === 3 ? (
        <form onSubmit={save} className="rounded-lg border border-line bg-card p-6">
          <h2 className="display text-3xl">Choose calendars</h2>
          <p className="mt-2 text-muted">
            Shared calendars appear here if they are on your iCloud account. Read-only ones
            sync Apple → Google only.
          </p>
          <ul className="mt-6 flex flex-col gap-3">
            {calendars.map((calendar) => (
              <li key={calendar.href} className="flex items-start justify-between gap-4 border-b border-line pb-3">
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
                    Gmail-created events
                  </label>
                ) : null}
              </li>
            ))}
          </ul>
          <button className="mt-6 rounded-md bg-ink px-4 py-2.5 text-white" disabled={pending || !defaultHref}>
            {pending ? "Starting first sync…" : "Finish and sync"}
          </button>
        </form>
      ) : null}

      {error ? <p className="text-sm text-ribbon">{error}</p> : null}
    </div>
  );
}
