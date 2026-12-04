"use client";

import type { EnvironmentError } from "@/hooks/useEnvironment";

/** Full-height placeholder shown while the environment loads. */
export function LoadingView(): React.JSX.Element {
  return (
    <div className="flex h-full min-h-[320px] flex-col items-center justify-center gap-3 rounded-xl border border-surface-700 bg-surface-900">
      <div
        aria-hidden
        className="h-8 w-8 animate-spin rounded-full border-2 border-surface-600 border-t-accent"
      />
      <p className="text-sm text-slate-400">Loading hospital environment…</p>
    </div>
  );
}

/** Full-height error panel with a retry action. */
export function ErrorView({
  error,
  onRetry,
}: {
  error: EnvironmentError;
  onRetry: () => void;
}): React.JSX.Element {
  return (
    <div
      role="alert"
      className="flex h-full min-h-[320px] flex-col items-center justify-center gap-3 rounded-xl border border-rose-900/60 bg-rose-950/20 p-6 text-center"
    >
      <p className="text-sm font-semibold text-rose-300">{error.title}</p>
      <p className="max-w-md text-xs leading-relaxed text-slate-300">{error.message}</p>
      {error.hint ? (
        <p className="max-w-md text-xs leading-relaxed text-slate-500">{error.hint}</p>
      ) : null}
      <button
        type="button"
        onClick={onRetry}
        className="mt-1 rounded-md border border-rose-700 bg-rose-900/40 px-3 py-1.5 text-xs text-rose-100 transition hover:border-rose-400"
      >
        Try again
      </button>
    </div>
  );
}
