import { encodeWav16BitMono } from "./audio-recorder";

// Keep the first and two most recent submitted turns in this tab only.
export async function deliveryWav(samples: Blob[]) {
  if (!samples.length) return "";
  const decoder = new OfflineAudioContext(1, 1, 16000);
  const pcm = new Float32Array(18 * 16000);
  let offset = 0;
  for (const sample of samples) {
    try {
      const decoded = await decoder.decodeAudioData(await sample.arrayBuffer());
      const frames = decoded.getChannelData(0);
      const start = frames.findIndex(value => Math.abs(value) > .01);
      if (start < 0) continue;
      const first = Math.max(0, start - 1600);
      const length = Math.min(frames.length - first, Math.floor(pcm.length / samples.length), pcm.length - offset);
      pcm.set(frames.subarray(first, first + length), offset);
      offset += length;
    } catch { /* Skip unsupported recordings, preserving the regular debrief. */ }
  }
  if (!offset) return "";
  const bytes = new Uint8Array(await encodeWav16BitMono(pcm.subarray(0, offset)).arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(binary);
}
