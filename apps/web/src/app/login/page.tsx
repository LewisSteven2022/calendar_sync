import Link from "next/link";
import { AuthForm } from "@/components/AuthForm";

export default function LoginPage() {
  return (
    <main className="app-shell flex min-h-full items-center justify-center">
      <section className="panel w-full max-w-lg p-7 sm:p-9">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-muted">Welcome back</p>
        <h1 className="display mt-3 text-4xl">Log in</h1>
        <p className="mt-3 text-sm text-muted">Resume syncing calendars across iCloud and Gmail.</p>
        <div className="mt-7">
          <AuthForm mode="login" />
        </div>
        <p className="mt-6 text-sm text-muted">
          New here?{" "}
          <Link href="/signup" className="text-signal underline underline-offset-4">
            Create an account
          </Link>
        </p>
      </section>
    </main>
  );
}
