import Link from "next/link";
import { AuthForm } from "@/components/AuthForm";

export default function LoginPage() {
  return (
    <main className="mx-auto flex min-h-full w-full max-w-md flex-col justify-center gap-6 px-6 py-16">
      <h1 className="display text-4xl">Log in</h1>
      <AuthForm mode="login" />
      <p className="text-sm text-muted">
        New here? <Link href="/signup" className="text-signal underline">Create an account</Link>
      </p>
    </main>
  );
}
