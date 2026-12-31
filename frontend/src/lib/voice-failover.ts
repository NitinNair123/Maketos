export type FailureStage = "microphone" | "bootstrap" | "transport" | "transcript";

// Account errors, expired sessions and local mic issues must stay visible.
// Only the provider's own 429 is eligible, never a practice or account limit.
export function canFailOver(stage: FailureStage, message: string, status?: number): boolean {
  if (stage === "microphone" || stage === "transcript") return false;
  if (status === 429) return /gemini live.*(?:creation|auth.token|mint)/i.test(message);
  if (status !== undefined) return status >= 500 && status < 600;
  if (/permission|notallowed|notfounderror|microphone|access denied/i.test(message)) return false;
  return stage === "transport" || /network|fetch|timeout|timed out|aborted/i.test(message);
}

export function mayResumeMic(opts: {
  automatic: boolean; synced: boolean; muted: boolean; hidden: boolean;
  cowork: boolean; sarvam: boolean; ended: boolean;
}) {
  return opts.automatic && opts.synced && opts.sarvam &&
    !opts.muted && !opts.hidden && !opts.cowork && !opts.ended;
}
