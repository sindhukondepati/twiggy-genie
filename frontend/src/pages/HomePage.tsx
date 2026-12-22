export function HomePage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center px-6 py-12">
      <div className="rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <p className="text-sm font-medium uppercase tracking-wide text-emerald-600">
          Phase 1 Initialized
        </p>
        <h1 className="mt-2 text-3xl font-bold text-slate-900">Twiggy Genie</h1>
        <p className="mt-3 text-slate-600">
          Frontend workspace scaffold (React, Vite, TypeScript, Tailwind CSS, React
          Router, Zustand, Axios). Application features will be added in subsequent phases.
        </p>
      </div>
    </main>
  );
}
