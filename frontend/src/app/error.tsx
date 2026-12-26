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
    <main className="flex min-h-screen items-center justify-center bg-[#F6F8FB] p-6 text-slate-900">
      <div className="w-full max-w-md space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_8px_24px_-12px_rgba(15,23,42,0.08)]">
        <div className="text-xs font-semibold uppercase tracking-wider text-rose-600">
          Something went wrong
        </div>
        <h1 className="text-xl font-semibold text-slate-900">
          Unable to load this view
        </h1>
        <p className="text-sm text-slate-600">
          An unexpected error interrupted this page. Your saved sessions and scores are safe.
        </p>
        <div className="flex items-center gap-3 pt-2">
          <button
            type="button"
            onClick={() => reset()}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-800"
          >
            Try again
          </button>
          <Link
            href="/"
            className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
          >
            Back to Studio
          </Link>
        </div>
      </div>
    </main>
  );
}
