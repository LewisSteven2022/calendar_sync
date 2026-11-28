import Link from "next/link";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-full w-full max-w-3xl flex-col justify-center gap-10 px-6 py-16">
      <p className="text-sm text-muted">Daybridge</p>
      <div className="flex gap-8">
        <div className="hidden w-16 shrink-0 flex-col border-r border-line pr-4 pt-2 text-right text-xs text-muted sm:flex">
          <span>09:00</span>
          <span className="mt-8">09:30</span>
          <span className="mt-8">10:00</span>
        </div>
        <div>
          <h1 className="display max-w-xl text-4xl leading-tight sm:text-5xl">
            Your iCloud meetings, on Gmail. Shared calendars included.
          </h1>
          <p className="mt-5 max-w-lg text-lg text-muted">
            Connect once. Stay out of the app. Apple Calendar and Gmail keep the
            same appointments even when your Mac is asleep.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/signup" className="rounded-md bg-ink px-5 py-2.5 text-white">
              Create an account
            </Link>
            <Link href="/login" className="rounded-md border border-line px-5 py-2.5">
              Log in
            </Link>
          </div>
        </div>
      </div>
    </main>
  );
}
