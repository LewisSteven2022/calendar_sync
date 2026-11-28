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
    setMessage(`Synced ${data.actions ?? 0} change(s).`);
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
      <header className="flex items-start justify-between gap-4">
        <div>
          <p className="text-sm text-muted">Daybridge</p>
          <h1 className="display text-4xl">You&apos;re live</h1>
          <p className="mt-2 text-muted">
            Status: {status}
            {lastSync ? ` · last sync ${new Date(lastSync).toLocaleString()}` : ""}
          </p>
        </div>
        <button onClick={signOut} className="text-sm text-muted underline">
          Sign out
        </button>
      </header>

      <section className="rounded-lg border border-line bg-card p-5 text-sm">
        <p>Gmail: {googleEmail ?? "not connected"}</p>
        <p className="mt-1">iCloud: {appleId ?? "not connected"}</p>
        {lastError ? <p className="mt-3 text-ribbon">{lastError}</p> : null}
      </section>

      <section>
        <h2 className="display text-2xl">Calendars</h2>
        <ul className="mt-3 divide-y divide-line border-y border-line">
          {calendars.map((calendar) => (
            <li key={calendar.href} className="flex justify-between py-3 text-sm">
              <span>
                {calendar.display_name}
                {calendar.is_default ? " · Gmail-created events" : ""}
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
        className="w-fit rounded-md bg-ink px-5 py-2.5 text-white disabled:opacity-60"
      >
        {pending ? "Syncing…" : "Sync now"}
      </button>
      {message ? <p className="text-sm text-muted">{message}</p> : null}
    </div>
  );
}
