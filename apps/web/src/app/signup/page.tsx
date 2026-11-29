import Link from "next/link";
import { AuthForm } from "@/components/AuthForm";

export default function SignupPage() {
  return (
    <main className="app-shell flex min-h-full items-center justify-center">
      <section className="panel w-full max-w-lg p-7 sm:p-9">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-muted">Start Daybridge</p>
        <h1 className="display mt-3 text-4xl">Create your account</h1>
        <p className="mt-3 text-sm text-muted">
          This login is yours alone and keeps your calendar credentials isolated.
        </p>
        <div className="mt-7">
          <AuthForm mode="signup" />
        </div>
        <p className="mt-6 text-sm text-muted">
          Already set up?{" "}
          <Link href="/login" className="text-signal underline underline-offset-4">
            Log in
          </Link>
        </p>
      </section>
    </main>
  );
}
