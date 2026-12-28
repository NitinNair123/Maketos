"use client";

import { useEffect, useRef, useState } from "react";
import { AudioPlayerQueue, encodeWav16BitMono } from "@/lib/audio-recorder";
import { Duplex } from "@/lib/duplex";
import { connectInput, prepareInput } from "@/lib/voice-input";
import { endPauseMs } from "@/lib/turn-taking";

export default function VoiceCheck() {
  const [status, setStatus] = useState("Ready");
  const [running, setRunning] = useState(false);
  const cleanup = useRef(() => {});
  useEffect(() => () => cleanup.current(), []);

  async function run() {
    setRunning(true);
    setStatus("Checking audio playback…");
    const ctx = new AudioContext();
    const player = new AudioPlayerQueue();
    const bus = ctx.createMediaStreamDestination();
    const start = performance.now();
    let checks = 0, reductions = 0, cuts = 0, restored = false, stopped = false;
    const finish = (message: string) => {
      if (stopped) return;
      cleanup.current();
      setStatus(message);
      setRunning(false);
    };
    const fail = () => finish("Check failed. Allow audio playback, keep this tab open and retry.");
    const duplex = new Duplex(ctx.sampleRate, {
      playback: () => player.isPlaying() ? player.playingText : null,
      duck: active => {
        if (active && player.isPlaying()) reductions++;
        if (!active && checks === 1 && player.isPlaying()) restored = true;
        player.duck(active);
      },
      interrupt: () => {
        if (player.isPlaying()) cuts++;
        player.stop();
      },
      recognize: async () => ++checks === 1 ? "mm-hmm" : "Wait, what does that cost?",
      pause: text => endPauseMs(text, 1100),
      cutIn: () => false,
      send: (text, interrupted) => {
        if (restored && reductions === 2 && cuts === 1 && interrupted && !player.isPlaying() && text.startsWith("Wait")) {
          finish("Passed · Two overlaps detected. Playback continued after “mm-hmm” and stopped for “Wait”. One turn sent to the test receiver in " +
            ((performance.now() - start) / 1000).toFixed(1) + " s.");
        } else fail();
      },
      error: fail,
      status: message => { if (message === "Hearing you") setStatus(checks ? "Checking interruption…" : "Checking short acknowledgment…"); },
    });
    const timeout = setTimeout(fail, 9000);
    cleanup.current = () => {
      if (stopped) return;
      stopped = true;
      clearTimeout(timeout);
      duplex.close();
      player.stop();
      bus.stream.getTracks().forEach(track => track.stop());
      void ctx.close();
    };
    try {
      await ctx.resume();
      await prepareInput(ctx);
      connectInput(ctx, bus.stream, duplex, fail);
      // A silent WAV runs through the same HTML audio queue as streamed speech.
      const wav = encodeWav16BitMono(new Float32Array(16000 * 8));
      const bytes = new Uint8Array(await wav.arrayBuffer());
      let raw = "";
      for (let i = 0; i < bytes.length; i += 8192) raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
      if (stopped) return;
      player.enqueueChunk({ text: "Here is the standard plan", audioBase64: btoa(raw), mimeType: "audio/wav" });
      const now = ctx.currentTime;
      for (const [offset, duration] of [[0.4, 0.32], [1.9, 1.2]]) {
        const tone = ctx.createOscillator();
        tone.connect(bus);
        tone.start(now + offset);
        tone.stop(now + offset + duration);
      }
    } catch { fail(); }
  }

  return <main className="workspace-intro glass-panel animate-fade-up mx-auto mt-12 w-[92%] max-w-xl rounded-3xl p-8">
    <p className="text-sm font-semibold text-sky-300">PitchCraft / Auto voice</p>
    <h1 className="mt-4 text-3xl font-semibold">Full duplex audio check</h1>
    <p className="mt-4 text-sky-100/80">Check whether this browser can listen while the buyer speaks. This silent test uses generated audio and scripted transcripts. It uses no microphone, network transcription or call credits.</p>
    <button className="btn-primary btn-shimmer mt-8 rounded-xl px-5 py-3 font-semibold text-sky-950 disabled:opacity-50" disabled={running} onClick={run}>Run audio check</button>
    <p role="status" className="mt-5">{status}</p>
  </main>;
}
