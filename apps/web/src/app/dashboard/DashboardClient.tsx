"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

export function DashboardClient({
  googleEmail,
  appleId,
  status,
  lastSync,
  lastError,
  calendars,
}: {
  googleEmail: string | null;
  appleId: string | null;
  status: string;
  lastSync: string | null;
  lastError: string | null;
  calendars: { href: string; display_name: string; writable: boolean; enabled: boolean; is_default: boolean }[];
}) {
  const router = useRouter();
  const [message, setMessage] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function syncNow() {
    setPending(true);
    setMessage(null);
    const response = await fetch("/api/sync", { method: "POST" });
    const data = await response.json();
    setPending(false);
    if (!response.ok) {
      setMessage(data.error ?? "Sync failed");
      return;
    }
    setMessage(
      data.job_id ? `Sync queued (${data.job_id})` : "Sync queued",
    );
    router.refresh();
  }

  async function signOut() {
    const supabase = createClient();
    await supabase.auth.signOut();
    router.push("/");
    router.refresh();
  }

  return (
    <div className="flex flex-col gap-8">
      <header className="panel flex items-start justify-between gap-4 p-6 sm:p-7">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-muted">Daybridge dashboard</p>
          <h1 className="display mt-3 text-4xl">You&apos;re live</h1>
          <p className="mt-2 text-sm text-muted sm:text-base">
            Status: {status}
            {lastSync ? ` · last sync ${new Date(lastSync).toLocaleString()}` : ""}
          </p>
        </div>
        <button onClick={signOut} className="btn-secondary px-3 py-2 text-sm">
          Sign out
        </button>
      </header>

      <section className="rounded-xl border border-line/90 bg-surface-soft/65 p-5 text-sm">
        <p>Gmail: {googleEmail ?? "not connected"}</p>
        <p className="mt-1">iCloud: {appleId ?? "not connected"}</p>
        {lastError ? <p className="mt-3 text-ribbon">{lastError}</p> : null}
      </section>

      <section className="panel p-6">
        <h2 className="display text-2xl">Calendars</h2>
        <ul className="mt-4 divide-y divide-line border-y border-line">
          {calendars.map((calendar) => (
            <li key={calendar.href} className="flex justify-between py-3 text-sm">
              <span>
                {calendar.display_name}
                {calendar.is_default ? " · Default Google Calendar" : ""}
              </span>
              <span className="text-muted">
                {calendar.enabled ? "On" : "Off"} · {calendar.writable ? "writable" : "read-only"}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <button
        onClick={syncNow}
        disabled={pending}
        className="btn-primary w-fit px-5 py-2.5 text-sm font-medium disabled:opacity-60"
      >
        {pending ? "Syncing…" : "Sync now"}
      </button>
      {message ? <p className="text-sm text-muted">{message}</p> : null}
    </div>
  );
}
