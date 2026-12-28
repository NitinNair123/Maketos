import { encodeWav16BitMono } from "./audio-recorder";
import { fitTurns, REVIEW_FRAMES } from "./delivery-selection";

// Retain submitted mic turns only. Thin very long calls evenly before
// decoding so a busy tab cannot accumulate unlimited recording data.
export function keepTurn(samples: Blob[], blob: Blob) {
  samples.push(blob);
  if (samples.length > 240 || samples.reduce((n, b) => n + b.size, 0) > 24 * 1024 * 1024) {
    return samples.filter((_, i) => i % 2 === 0 || i === samples.length - 1);
  }
  return samples;
}

export async function deliveryWav(samples: Blob[], joins: number[]) {
  if (!samples.length) return "";
  const decoder = new OfflineAudioContext(1, 1, 16000);
  let turns: Float32Array[] = [];
  let total = 0;
  for (const sample of samples) {
    try {
      const decoded = await decoder.decodeAudioData(await sample.arrayBuffer());
      const frames = decoded.getChannelData(0);
      const start = frames.findIndex(value => Math.abs(value) > .01);
      if (start < 0) continue;
      let end = frames.length - 1;
      while (end > start && Math.abs(frames[end]) <= .01) end--;
      // Remove edge silence only. Pauses within the turn are useful evidence.
      const speech = frames.slice(Math.max(0, start - 1600), end + 3201);
      turns.push(speech);
      total += speech.length;
      if (total > REVIEW_FRAMES * 1.25) {
        turns = fitTurns(turns);
        total = turns.reduce((n, t) => n + t.length, 0);
      }
    } catch { /* Preserve the debrief if a browser cannot decode a turn. */ }
  }
  if (!total) return "";
  const selected = fitTurns(turns);
  const pcm = new Float32Array(selected.reduce((n, t) => n + t.length, 0));
  let offset = 0;
  for (const turn of selected) {
    if (offset) joins.push(offset);
    pcm.set(turn, offset);
    offset += turn.length;
  }
  // FileReader avoids creating a large intermediate binary string in JS.
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(encodeWav16BitMono(pcm));
  });
}
