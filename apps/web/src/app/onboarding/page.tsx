import { requireUser } from "@/lib/require-user";
import { OnboardingWizard } from "./OnboardingWizard";

type ConnectionStatus = {
  google_connected: boolean;
  google_email: string | null;
};

export default async function OnboardingPage() {
  const { supabase } = await requireUser();
  const { data: rows } = await supabase.rpc("connection_status_for_user");
  const data = (Array.isArray(rows) ? rows[0] : rows) as ConnectionStatus | null;

  return (
    <main className="app-shell flex min-h-full flex-col gap-8">
      <header className="max-w-2xl">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-muted">Onboarding</p>
        <h1 className="display mt-3 text-4xl sm:text-5xl">Set up sync</h1>
        <p className="mt-3 text-sm text-muted sm:text-base">
          Connect Google, add your iCloud app password, then choose which calendars Daybridge should mirror.
        </p>
      </header>
      <section className="panel p-6 sm:p-8">
        <OnboardingWizard
          googleConnected={Boolean(data?.google_connected)}
          googleEmail={data?.google_email ?? null}
        />
      </section>
    </main>
  );
}
