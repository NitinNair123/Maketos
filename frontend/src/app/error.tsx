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
    <main className="min-h-screen bg-[#0a0b10] text-zinc-100 flex items-center justify-center p-6">
      <div className="max-w-md w-full rounded-2xl border border-zinc-800 bg-zinc-950/90 p-6 shadow-2xl space-y-4">
        <div className="text-xs font-semibold uppercase tracking-wider text-rose-400">
          Something went wrong
        </div>
        <h1 className="text-xl font-semibold text-white">
          Unable to load this view
        </h1>
        <p className="text-sm text-zinc-400">
          An unexpected error interrupted this page. Your saved sessions and scores are safe.
        </p>
        <div className="flex items-center gap-3 pt-2">
          <button
            type="button"
            onClick={() => reset()}
            className="rounded-lg bg-violet-600 hover:bg-violet-500 px-4 py-2 text-sm font-medium text-white transition"
          >
            Try again
          </button>
          <Link
            href="/"
            className="rounded-lg border border-zinc-700 hover:border-zinc-500 px-4 py-2 text-sm font-medium text-zinc-200 transition"
          >
            Back to Studio
          </Link>
        </div>
      </div>
    </main>
  );
}
