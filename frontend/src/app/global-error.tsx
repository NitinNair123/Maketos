"use client";

export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en" className="dark">
      <body className="flex min-h-screen items-center justify-center bg-[#060d1a] p-6 text-slate-100 antialiased">
        <div className="surface-card w-full max-w-md space-y-4 rounded-3xl p-6">
          <div className="text-xs font-semibold uppercase tracking-wider text-rose-300">
            PitchCraft Error
          </div>
          <h1 className="text-xl font-semibold text-white">
            The application hit an unexpected error
          </h1>
          <p className="text-sm leading-relaxed text-slate-300">
            Reload or return to the Studio to continue your practice session.
          </p>
          <div className="flex flex-wrap items-center gap-3 pt-2">
            <button
              type="button"
              onClick={() => reset()}
              className="btn-primary rounded-xl px-4 py-2 text-sm"
            >
              Try again
            </button>
            <a
              href="/"
              className="btn-glass rounded-xl px-4 py-2 text-sm font-medium"
            >
              Back to Studio
            </a>
          </div>
        </div>
      </body>
    </html>
  );
}
