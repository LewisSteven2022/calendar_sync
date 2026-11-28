import Link from "next/link";
import { AuthForm } from "@/components/AuthForm";

export default function SignupPage() {
  return (
    <main className="mx-auto flex min-h-full w-full max-w-md flex-col justify-center gap-6 px-6 py-16">
      <h1 className="display text-4xl">Create your Daybridge account</h1>
      <p className="text-muted">This login is yours alone. Calendar credentials stay siloed per account.</p>
      <AuthForm mode="signup" />
      <p className="text-sm text-muted">
        Already set up? <Link href="/login" className="text-signal underline">Log in</Link>
      </p>
    </main>
  );
}
