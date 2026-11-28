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
    <main className="mx-auto flex min-h-full w-full max-w-xl flex-col gap-8 px-6 py-12">
      <h1 className="display text-4xl">Set up sync</h1>
      <OnboardingWizard
        googleConnected={Boolean(data?.google_connected)}
        googleEmail={data?.google_email ?? null}
      />
    </main>
  );
}
