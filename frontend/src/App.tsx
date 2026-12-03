import { SystemStatusPage } from './pages/SystemStatusPage';

export function App() {
  return (
    <div className="min-h-screen bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <header className="border-b border-slate-200 dark:border-slate-800">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <h1 className="text-xl font-bold">NTN IoT Planner</h1>
          <a className="text-sm underline underline-offset-2 hover:no-underline" href="/docs">
            API docs
          </a>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-6">
        <p className="mb-6 max-w-prose text-slate-600 dark:text-slate-300">
          Plan NB-IoT devices on LEO satellite networks (3GPP NTN, Release 17+): when your device
          can reach a satellite, how late its data arrives, and how long its battery lasts.
        </p>
        <SystemStatusPage />
      </main>
    </div>
  );
}
