"use client";

export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#0a0b10] text-zinc-100 flex items-center justify-center p-6">
        <div className="max-w-md w-full rounded-2xl border border-zinc-800 bg-zinc-950 p-6 shadow-2xl space-y-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-rose-400">
            PitchCraft Error
          </div>
          <h1 className="text-xl font-semibold text-white">
            The application hit an unexpected error
          </h1>
          <p className="text-sm text-zinc-400">
            Reload or return to the Studio to continue your practice session.
          </p>
          <div className="flex items-center gap-3 pt-2">
            <button
              type="button"
              onClick={() => reset()}
              className="rounded-lg bg-violet-600 hover:bg-violet-500 px-4 py-2 text-sm font-medium text-white transition"
            >
              Try again
            </button>
            <a
              href="/"
              className="rounded-lg border border-zinc-700 hover:border-zinc-500 px-4 py-2 text-sm font-medium text-zinc-200 transition"
            >
              Back to Studio
            </a>
          </div>
        </div>
      </body>
    </html>
  );
}
