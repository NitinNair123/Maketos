"use client";

import Link from "next/link";
import { useEffect } from "react";

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("PitchCraft route error:", error);
  }, [error]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#060d1a] p-6 text-slate-100">
      <div className="surface-card w-full max-w-md space-y-4 rounded-3xl p-6">
        <div className="text-xs font-semibold uppercase tracking-wider text-rose-300">
          Something went wrong
        </div>
        <h1 className="text-xl font-semibold text-white">
          Unable to load this view
        </h1>
        <p className="text-sm leading-relaxed text-slate-300">
          An unexpected error interrupted this page. Your saved sessions and scores are safe.
        </p>
        <div className="flex flex-wrap items-center gap-3 pt-2">
          <button
            type="button"
            onClick={() => reset()}
            className="btn-primary rounded-xl px-4 py-2 text-sm"
          >
            Try again
          </button>
          <Link
            href="/"
            className="btn-glass rounded-xl px-4 py-2 text-sm font-medium"
          >
            Back to Studio
          </Link>
        </div>
      </div>
    </main>
  );
}
