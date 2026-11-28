import Link from "next/link";
import { requireUser } from "@/lib/require-user";
import { DashboardClient } from "./DashboardClient";

export default async function DashboardPage() {
  const { supabase, user } = await requireUser();
  const { data: rows } = await supabase.rpc("connection_status_for_user");
  const connection = (Array.isArray(rows) ? rows[0] : rows) as {
    google_connected: boolean;
    icloud_connected: boolean;
    status: string;
    google_email: string | null;
    icloud_apple_id: string | null;
    last_sync_at: string | null;
    last_error: string | null;
  } | null;

  if (!connection?.google_connected || !connection?.icloud_connected || connection.status === "onboarding") {
    return (
      <main className="mx-auto max-w-xl px-6 py-16">
        <h1 className="display text-4xl">Finish setup</h1>
        <p className="mt-3 text-muted">Connect Google and iCloud before the first sync.</p>
        <Link href="/onboarding" className="mt-6 inline-block rounded-md bg-ink px-5 py-2.5 text-white">
          Continue onboarding
        </Link>
      </main>
    );
  }

  const { data: calendars } = await supabase
    .from("calendars")
    .select("href, display_name, writable, enabled, is_default")
    .eq("user_id", user.id)
    .order("display_name");

  return (
    <main className="mx-auto min-h-full w-full max-w-2xl px-6 py-12">
      <DashboardClient
        googleEmail={connection.google_email}
        appleId={connection.icloud_apple_id}
        status={connection.status}
        lastSync={connection.last_sync_at}
        lastError={connection.last_error}
        calendars={calendars ?? []}
      />
    </main>
  );
}
