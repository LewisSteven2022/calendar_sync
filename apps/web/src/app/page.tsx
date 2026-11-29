import Link from "next/link";

export default function Home() {
  return (
    <main className="app-shell flex min-h-full flex-col justify-center gap-10">
      <section className="panel p-7 sm:p-10">
        <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_15.5rem]">
          <div>
            <p className="text-xs font-medium uppercase tracking-[0.18em] text-muted">Daybridge</p>
            <h1 className="display mt-4 max-w-2xl text-4xl leading-[1.05] sm:text-6xl">
              iCloud and Gmail in perfect event sync.
            </h1>
            <p className="mt-6 max-w-xl text-base leading-relaxed text-muted sm:text-lg">
              Daybridge mirrors your Apple Calendar events to Gmail, including shared calendars.
              Set it once and your timeline stays aligned without keeping a browser open.
            </p>
            <div className="mt-9 flex flex-wrap gap-3">
              <Link href="/signup" className="btn-primary px-5 py-2.5 text-sm font-medium">
                Create account
              </Link>
              <Link href="/login" className="btn-secondary px-5 py-2.5 text-sm font-medium">
                Log in
              </Link>
            </div>
          </div>
          <aside className="rounded-2xl border border-line/80 bg-surface-soft/70 p-5">
            <p className="text-xs font-medium uppercase tracking-[0.14em] text-muted">Sync preview</p>
            <ul className="mt-5 space-y-3 text-sm">
              <li className="rounded-xl border border-line/80 bg-surface-elevated p-3">
                <p className="font-medium">Design review</p>
                <p className="mt-1 text-xs text-muted">Shared from iCloud Family calendar</p>
              </li>
              <li className="rounded-xl border border-line/80 bg-surface-elevated p-3">
                <p className="font-medium">Client kickoff</p>
                <p className="mt-1 text-xs text-muted">Written to Default Google Calendar</p>
              </li>
              <li className="rounded-xl border border-line/80 bg-surface-elevated p-3">
                <p className="font-medium">Travel day</p>
                <p className="mt-1 text-xs text-muted">Updates stay synced both directions</p>
              </li>
            </ul>
          </aside>
        </div>
      </section>
    </main>
  );
}
