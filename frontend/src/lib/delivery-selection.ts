export const REVIEW_FRAMES = 240 * 16000;

// Allocate a fair share to each turn. Short answers give unused time back
// to longer turns. Keep the opening and the ends of subsequent turns.
export function fitTurns(turns: Float32Array[], budget = REVIEW_FRAMES) {
  let left = budget;
  let remaining = turns.length;
  for (const turn of [...turns].sort((a, b) => a.length - b.length)) {
    if (turn.length * remaining > left) break;
    left -= turn.length;
    remaining--;
  }
  if (!remaining) return turns;
  const cap = Math.floor(left / remaining);
  return turns.map((turn, i) => turn.length <= cap ? turn :
    i === 0 ? turn.slice(0, cap) : turn.slice(turn.length - cap));
}
