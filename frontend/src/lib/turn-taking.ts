// Conservative end-of-turn hints. Use only the current speech segment.
const cowork = /^(?:(?:hey|hi|ok(?:ay)?|yo|hello|excuse me)[,\s]+)?co[\s-]?work(?:er)?\b/i;
const trailing = /(?:\b(?:and|or|but|because|so|if|the|a|with|for|at|to|actually|um|uh|aur|lekin|matlab|ki|toh)|और|लेकिन|क्योंकि|அதாவது|மற்றும்|\.{2,}|[,—-])$/iu;

export function endPauseMs(transcript: string, fallback: number): number {
  const text = transcript.trim();
  if (!text) return fallback;
  if (trailing.test(text) || (cowork.test(text) && text.split(/\s+/).length < 4)) return 1950;
  if (/[?!।]$/.test(text)) return 800;
  if (/[.]$/.test(text) && !/\d[.]$/.test(text)) return 950;
  return fallback;
}

export function shouldCutIn(text: string, elapsed: number, threshold: number, active: boolean) {
  const speech = text.trim();
  // With no transcript we cannot distinguish dictation from a pitch.
  if (!active || elapsed < threshold || !speech || cowork.test(speech)) return false;
  if (trailing.test(speech) || /[?？]$/.test(speech)) return false;
  return speech.split(/\s+/).length >= Math.max(14, Math.floor(threshold * 1.65));
}
