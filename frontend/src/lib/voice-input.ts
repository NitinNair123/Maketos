import { Duplex } from "./duplex";

// The output is silent. Only the player routes sound to the speakers.
export async function connectInput(context: AudioContext, stream: MediaStream, duplex: Duplex, failed: () => void) {
  await context.audioWorklet.addModule("/duplex-capture.js");
  if (context.state === "closed") return;
  const input = context.createMediaStreamSource(stream);
  const capture = new AudioWorkletNode(context, "duplex-capture");
  capture.port.onmessage = e => duplex.push(e.data);
  capture.onprocessorerror = failed;
  input.connect(capture).connect(context.destination);
}
