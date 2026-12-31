import { endPauseMs } from "./turn-taking";
/**
 * Push-to-Talk (Default) & Headphones Hands-Free Voice Capture + Streaming Audio Player.
 * Supports:
 * 1. Server STT upload (Sarvam Saarika / Groq Whisper) via MediaRecorder WebM blobs
 * 2. Zero-credit Browser SpeechRecognition (en-IN) fallback
 * 3. Base64 WAV/MP3 playback from pinned Sarvam Bulbul or ElevenLabs Flash v2.5 voices,
 *    with automatic fallback to window.speechSynthesis (en-IN / hi-IN) when in 0-credit mode.
 * 4. Sequential FIFO chunk playback (`enqueueChunk`) for sentence-level SSE streaming.
 */

export interface VoiceChunkOpts {
  text: string;
  audioBase64?: string | null;
  mimeType?: string;
  useBrowserFallback?: boolean;
  languageCode?: string;
}

interface PreparedAudioChunk {
  opts: VoiceChunkOpts;
  audio?: HTMLAudioElement;
  objectUrl?: string;
}

export class AudioPlayerQueue {
  private pcm?: AudioContext;
  private gain?: GainNode;
  private sources = new Set<AudioBufferSourceNode>();
  private nextTime = 0;

  private finalAudioTimer?: ReturnType<typeof setTimeout>;

  enablePCM() {
    if (this.pcm) this.disablePCM();
    const ctx = this.pcm = new AudioContext();
    this.gain = ctx.createGain();
    this.gain.connect(ctx.destination);
    void ctx.resume();
  }

  disablePCM(finishReply = false) {
    const ctx = this.pcm;
    if (finishReply && ctx && this.sources.size && ctx.state !== "closed") {
      // Mic teardown must be immediate. Output has its own clock: the server
      // can finish while several seconds of audio are already queued locally.
      this.duck(false);
      clearTimeout(this.finalAudioTimer);
      const remaining = Math.max(0, this.nextTime - ctx.currentTime);
      this.finalAudioTimer = setTimeout(() => {
        if (this.pcm === ctx) this.disablePCM();
      }, Math.min(60000, remaining * 1000 + 1500));
      return;
    }
    clearTimeout(this.finalAudioTimer);
    this.finalAudioTimer = undefined;
    this.stopPCM();
    if (ctx && ctx.state !== "closed") void ctx.close();
    this.pcm = undefined;
    this.gain = undefined;
  }

  private stopPCM() {
    for (const source of this.sources) {
      source.onended = null;
      source.stop();
    }
    if (this.sources.size) this.notifySpeaking(false);
    this.sources.clear();
    this.nextTime = 0;
    if (this.gain) this.gain.gain.value = 1;
    if (this.pcm?.state === "suspended") void this.pcm.resume();
  }

  enqueuePCM(text: string, data: string) {
    const ctx = this.pcm;
    if (!ctx || !this.gain) return;
    const bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0));
    // G.711 mu-law, 16 kHz mono. Decode directly into the scheduled buffer.
    const samples = bytes;
    const buffer = ctx.createBuffer(1, samples.length, 16000);
    const output = buffer.getChannelData(0);
    for (let i = 0; i < samples.length; i++) {
      const u = 255 ^ samples[i];
      const magnitude = (((u & 15) * 8 + 132) << ((u >> 4) & 7)) - 132;
      output[i] = (u & 128 ? -magnitude : magnitude) / 32768;
    }
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.gain);
    source.onended = () => {
      this.sources.delete(source);
      if (!this.sources.size && this.finalAudioTimer !== undefined && this.pcm === ctx) {
        this.disablePCM();
      }
      if (!this.sources.size && !this.draining) this.notifySpeaking(false);
    };
    this.playingText = text;
    this.sources.add(source);
    this.nextTime = Math.max(this.nextTime, ctx.currentTime);
    source.start(this.nextTime);
    this.nextTime += buffer.duration;
    this.notifySpeaking(true);
  }

  private reduced = false;
  playingText = "";
  private held: HTMLAudioElement | null = null;

  holdOverlap() {
    if (this.reduced && this.pcm && this.sources.size) void this.pcm.suspend();
    if (!this.reduced || !this.currentAudio || this.currentAudio.paused) return;
    this.held = this.currentAudio;
    this.held.pause();
  }

  duck(reduced: boolean) {
    this.reduced = reduced;
    if (this.gain) this.gain.gain.value = reduced ? .25 : 1;
    if (!reduced && this.pcm?.state === "suspended") void this.pcm.resume();
    if (!reduced) {
      const held = this.held;
      this.held = null;
      if (held && held === this.currentAudio) void held.play().catch(() => held.onerror?.(new Event("error")));
      if (!this.draining && this.queue.length) void this.drainQueue();
    }
    if (this.currentAudio) this.currentAudio.volume = reduced ? 0.25 : 1;
    if (this.currentUtterance && typeof window !== "undefined") {
      if (reduced) window.speechSynthesis.pause();
      else window.speechSynthesis.resume();
    }
  }

  private currentAudio: HTMLAudioElement | null = null;
  private currentObjectUrl: string | null = null;
  private currentUtterance: SpeechSynthesisUtterance | null = null;
  private pendingResolve: (() => void) | null = null;
  private safetyTimer: number | null = null;
  private playbackGeneration = 0;
  private queue: PreparedAudioChunk[] = [];
  private draining = false;
  private onSpeakingChangeCb: ((playing: boolean) => void) | null = null;

  private revokeUrl(url?: string | null): void {
    if (!url || typeof URL === "undefined" || typeof URL.revokeObjectURL !== "function") return;
    try {
      URL.revokeObjectURL(url);
    } catch {
      // Ignore revoke errors
    }
  }

  private prepareChunk(opts: VoiceChunkOpts): PreparedAudioChunk {
    if (opts.audioBase64 && !opts.useBrowserFallback) {
      const mime = opts.mimeType || "audio/mpeg";
      if (
        typeof atob === "function" &&
        typeof URL !== "undefined" &&
        typeof URL.createObjectURL === "function" &&
        typeof Audio !== "undefined"
      ) {
        try {
          const binary = atob(opts.audioBase64);
          const bytes = new Uint8Array(binary.length);
          for (let i = 0; i < binary.length; i++) {
            bytes[i] = binary.charCodeAt(i);
          }
          const blob = new Blob([bytes], { type: mime });
          const objectUrl = URL.createObjectURL(blob);
          const audio = new Audio(objectUrl);
          audio.preload = "auto";
          return { opts, audio, objectUrl };
        } catch {
          // Fall back gracefully to data URL in playSingle
        }
      }
    }
    return { opts };
  }

  setOnSpeakingChange(cb: ((playing: boolean) => void) | null): void {
    this.onSpeakingChangeCb = cb;
  }

  private notifySpeaking(playing: boolean): void {
    try {
      this.onSpeakingChangeCb?.(playing);
    } catch {
      // Ignore listener errors
    }
  }

  private clearPending(): void {
    if (this.safetyTimer !== null && typeof window !== "undefined") {
      window.clearTimeout(this.safetyTimer);
      this.safetyTimer = null;
    }
    const resolve = this.pendingResolve;
    this.pendingResolve = null;
    if (resolve) resolve();
  }

  stop(): void {
    if (this.finalAudioTimer !== undefined) this.disablePCM();
    else this.stopPCM();
    if (this.reduced && this.currentUtterance) window.speechSynthesis.resume();
    this.held = null;
    this.reduced = false;
    this.playbackGeneration += 1;
    for (const item of this.queue) {
      if (item.audio) {
        item.audio.onended = null;
        item.audio.onerror = null;
        item.audio.pause();
      }
      this.revokeUrl(item.objectUrl);
    }
    this.queue = [];
    this.draining = false;
    if (this.currentAudio) {
      this.currentAudio.onended = null;
      this.currentAudio.onerror = null;
      this.currentAudio.pause();
      this.currentAudio.currentTime = 0;
      this.currentAudio = null;
    }
    if (this.currentObjectUrl) {
      this.revokeUrl(this.currentObjectUrl);
      this.currentObjectUrl = null;
    }
    if (this.currentUtterance) {
      this.currentUtterance.onend = null;
      this.currentUtterance.onerror = null;
      this.currentUtterance = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore browser speechSynthesis cancel errors
      }
    }
    this.clearPending();
    this.notifySpeaking(false);
  }

  isPlaying(): boolean {
    if (this.sources.size) return true;
    if (this.draining || this.queue.length > 0) return true;
    if (this.currentAudio && !this.currentAudio.paused) return true;
    if (
      typeof window !== "undefined" &&
      "speechSynthesis" in window &&
      (window.speechSynthesis.speaking || window.speechSynthesis.pending)
    ) {
      return true;
    }
    return this.pendingResolve !== null;
  }

  enqueueChunk(opts: VoiceChunkOpts): void {
    if (!opts.audioBase64 && !opts.text.trim()) return;
    this.queue.push(this.prepareChunk(opts));
    if (!this.draining && !this.reduced) {
      void this.drainQueue();
    }
  }

  private async drainQueue(): Promise<void> {
    if (this.draining) return;
    const drainGen = this.playbackGeneration;
    this.draining = true;
    this.notifySpeaking(true);
    try {
      while (!this.reduced && this.queue.length > 0 && this.playbackGeneration === drainGen) {
        const nextChunk = this.queue.shift();
        if (!nextChunk) break;
        await this.playSingle(nextChunk, drainGen);
      }
    } finally {
      if (this.playbackGeneration === drainGen) {
        this.draining = false;
        this.notifySpeaking(false);
      }
    }
  }

  private async playSingle(prepared: PreparedAudioChunk, myGen: number): Promise<void> {
    const { opts } = prepared;
    if (this.playbackGeneration !== myGen) {
      this.revokeUrl(prepared.objectUrl);
      return;
    }

    this.playingText = opts.text;
    if (opts.audioBase64 && !opts.useBrowserFallback) {
      const mime = opts.mimeType || "audio/mpeg";
      const audio = prepared.audio || new Audio(`data:${mime};base64,${opts.audioBase64}`);
      const objectUrl = prepared.objectUrl || null;
      audio.volume = this.reduced ? 0.25 : 1;
      this.currentAudio = audio;
      this.currentObjectUrl = objectUrl;
      await new Promise<void>((resolve) => {
        let settled = false;
        let audioTimer: number | null = null;
        const done = () => {
          if (settled) return;
          settled = true;
          if (audioTimer !== null && typeof window !== "undefined") {
            window.clearTimeout(audioTimer);
            audioTimer = null;
          }
          if (this.safetyTimer !== null && typeof window !== "undefined") {
            window.clearTimeout(this.safetyTimer);
            this.safetyTimer = null;
          }
          if (objectUrl) {
            this.revokeUrl(objectUrl);
          }
          if (this.currentObjectUrl === objectUrl) {
            this.currentObjectUrl = null;
          }
          if (this.playbackGeneration === myGen) {
            this.currentAudio = null;
            this.pendingResolve = null;
          }
          resolve();
        };
        this.pendingResolve = done;
        audio.onended = done;
        audio.onerror = done;
        if (typeof window !== "undefined") {
          audioTimer = window.setTimeout(done, 20000);
          this.safetyTimer = audioTimer;
        }
        audio.play().catch(done);
      });
      return;
    }

    if (typeof window !== "undefined" && "speechSynthesis" in window && opts.text.trim()) {
      await new Promise<void>((resolve) => {
        let settled = false;
        const done = () => {
          if (settled) return;
          settled = true;
          if (this.safetyTimer !== null) {
            window.clearTimeout(this.safetyTimer);
            this.safetyTimer = null;
          }
          if (this.playbackGeneration === myGen) {
            this.currentUtterance = null;
            this.pendingResolve = null;
          }
          resolve();
        };

        this.pendingResolve = done;
        const utter = new SpeechSynthesisUtterance(opts.text);
        utter.lang = opts.languageCode || "en-IN";
        utter.rate = 1.03;

        const voices = window.speechSynthesis.getVoices();
        const targetLang = (opts.languageCode || "en-IN").toLowerCase();
        const targetPrefix = targetLang.split("-")[0];
        const indianVoice =
          voices.find((v) => v.lang.toLowerCase() === targetLang) ||
          voices.find(
            (v) =>
              v.lang.toLowerCase() === targetPrefix ||
              v.lang.toLowerCase().startsWith(`${targetPrefix}-`)
          ) ||
          voices.find((v) => v.lang.toLowerCase().includes("-in")) ||
          voices.find((v) => v.lang.toLowerCase().startsWith("en"));
        if (indianVoice) utter.voice = indianVoice;

        // Retain reference so Chromium does not GC the utterance before onend fires
        this.currentUtterance = utter;
        utter.onend = done;
        utter.onerror = done;

        // Guard against Chromium speechSynthesis occasionally stalling without firing onend
        const maxDurationMs = Math.min(45000, Math.max(8000, opts.text.length * 140));
        this.safetyTimer = window.setTimeout(done, maxDurationMs);

        try {
          window.speechSynthesis.speak(utter);
          if (this.reduced) window.speechSynthesis.pause();
        } catch {
          done();
        }
      });
    }
  }

  async playCustomerVoice(opts: VoiceChunkOpts): Promise<void> {
    this.stop();
    const myGen = this.playbackGeneration;
    this.notifySpeaking(true);
    try {
      await this.playSingle(this.prepareChunk(opts), myGen);
    } finally {
      if (this.playbackGeneration === myGen) {
        this.notifySpeaking(false);
      }
    }
  }
}

export interface BrowserSpeechHandle {
  stop: () => void;
  abort: () => void;
}

export interface BrowserSpeechOptions {
  microPauseMs?: number;
  autoSendPauseMs?: number;
  minWordsForMicroPause?: number;
  onMicroPause?: (partialText: string) => void;
  onSpeechActivity?: () => void;
}

const _LANG_TO_BCP47: Record<string, string> = {
  hinglish: "en-IN",
  english: "en-IN",
  hindi: "hi-IN",
  tamil: "ta-IN",
  telugu: "te-IN",
  kannada: "kn-IN",
  bengali: "bn-IN",
  marathi: "mr-IN",
  gujarati: "gu-IN",
  malayalam: "ml-IN",
  punjabi: "pa-IN",
  odia: "or-IN",
};

export interface PcmRecorderHandle {
  stop: (send: boolean) => void;
}

export interface PcmRecorderOptions {
  onLevel?: (level: number) => void;
  onDurationSec?: (sec: number) => void;
  autoSendSilenceMs?: number;
  onSpeechDetected?: () => void;
  onSilenceAfterSpeech?: () => void;
  onComplete: (result: { wavBlob: Blob; durationSec: number; peakRms: number }) => void;
}

export function downsampleTo16k(chunks: Float32Array[], inputSampleRate: number, targetSampleRate = 16000): Float32Array {
  let totalLength = 0;
  for (const c of chunks) totalLength += c.length;
  if (totalLength === 0) return new Float32Array(0);

  const merged = new Float32Array(totalLength);
  let offset = 0;
  for (const c of chunks) {
    merged.set(c, offset);
    offset += c.length;
  }

  if (inputSampleRate === targetSampleRate) return merged;
  const ratio = inputSampleRate / targetSampleRate;
  const newLength = Math.max(1, Math.round(merged.length / ratio));
  const result = new Float32Array(newLength);
  for (let i = 0; i < newLength; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(merged.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += merged[j];
      count += 1;
    }
    result[i] = count > 0 ? sum / count : merged[Math.min(merged.length - 1, start)];
  }
  return result;
}

export function encodeWav16BitMono(samples: Float32Array, sampleRate = 16000): Blob {
  const dataLength = samples.length * 2;
  const buffer = new ArrayBuffer(44 + dataLength);
  const view = new DataView(buffer);

  const writeString = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  writeString(0, "RIFF");
  view.setUint32(4, 36 + dataLength, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // Mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true); // Byte rate
  view.setUint16(32, 2, true); // Block align
  view.setUint16(34, 16, true); // Bits per sample
  writeString(36, "data");
  view.setUint32(40, dataLength, true);

  let pos = 44;
  for (let i = 0; i < samples.length; i++, pos += 2) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(pos, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}

export function startPcmWavRecorder(stream: MediaStream, opts: PcmRecorderOptions): PcmRecorderHandle | null {
  if (typeof window === "undefined") return null;
  const AudioCtx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtx) return null;

  const ctx = new AudioCtx();
  const source = ctx.createMediaStreamSource(stream);
  // ScriptProcessorNode works cleanly across all Chromium/Edge/embedded webviews with zero worklet file setup
  const processor = ctx.createScriptProcessor(4096, 1, 1);
  const muteGain = ctx.createGain();
  muteGain.gain.value = 0; // Zero feedback!

  const chunks: Float32Array[] = [];
  const sampleRate = ctx.sampleRate || 48000;
  let totalSamples = 0;
  let peakRms = 0;
  let stopped = false;

  // Adaptive noise floor + hysteresis VAD
  let noiseFloor = 0.008;
  let noiseSum = 0;
  let noiseSamples = 0;
  let speechActiveMs = 0;
  let speechDetected = false;
  let silenceAccumMs = 0;
  let silenceFired = false;
  let lastDurationEmitMs = 0;

  processor.onaudioprocess = (e: AudioProcessingEvent) => {
    if (stopped) return;
    const input = e.inputBuffer.getChannelData(0);
    const copy = new Float32Array(input.length);
    copy.set(input);
    chunks.push(copy);
    totalSamples += copy.length;

    let sumSq = 0;
    for (let i = 0; i < copy.length; i++) {
      sumSq += copy[i] * copy[i];
    }
    const rms = Math.sqrt(sumSq / copy.length);
    if (rms > peakRms) peakRms = rms;

    const elapsedMs = (totalSamples / sampleRate) * 1000;
    const dtMs = (copy.length / sampleRate) * 1000;

    opts.onLevel?.(Math.min(1, Math.max(0, rms * 5.0)));
    if (elapsedMs - lastDurationEmitMs >= 150) {
      lastDurationEmitMs = elapsedMs;
      opts.onDurationSec?.(elapsedMs / 1000);
    }

    if (elapsedMs < 300) {
      noiseSum += rms;
      noiseSamples += 1;
      noiseFloor = Math.min(0.03, Math.max(0.004, noiseSum / noiseSamples));
    }

    const startThreshold = Math.max(0.028, noiseFloor * 2.4);
    const continueThreshold = Math.max(0.012, noiseFloor * 1.4);

    if (!speechDetected) {
      if (rms >= startThreshold) {
        speechActiveMs += dtMs;
        if (speechActiveMs >= 350) {
          speechDetected = true;
          silenceAccumMs = 0;
          opts.onSpeechDetected?.();
        }
      } else {
        speechActiveMs = Math.max(0, speechActiveMs - dtMs * 0.5);
        if (elapsedMs >= 300) {
          noiseFloor = Math.min(0.03, Math.max(0.004, noiseFloor * 0.96 + rms * 0.04));
        }
      }
    } else if (rms >= continueThreshold) {
      silenceAccumMs = 0;
    } else if (!silenceFired && opts.autoSendSilenceMs && opts.autoSendSilenceMs > 0) {
      silenceAccumMs += dtMs;
      if (silenceAccumMs >= opts.autoSendSilenceMs) {
        silenceFired = true;
        opts.onSilenceAfterSpeech?.();
      }
    }
  };

  source.connect(processor);
  processor.connect(muteGain);
  muteGain.connect(ctx.destination);

  return {
    stop: (send: boolean) => {
      if (stopped) return;
      stopped = true;
      try {
        processor.disconnect();
      } catch {
        // ignore
      }
      try {
        source.disconnect();
      } catch {
        // ignore
      }
      try {
        muteGain.disconnect();
      } catch {
        // ignore
      }
      stream.getTracks().forEach((t) => t.stop());
      try {
        void ctx.close();
      } catch {
        // ignore
      }
      opts.onLevel?.(0);
      if (send) {
        const downsampled = downsampleTo16k(chunks, sampleRate, 16000);
        const wavBlob = encodeWav16BitMono(downsampled, 16000);
        const durationSec = totalSamples / sampleRate;
        opts.onComplete({ wavBlob, durationSec, peakRms });
      }
    },
  };
}

export function pickSupportedAudioMimeType(): string | undefined {
  if (typeof window === "undefined" || typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported) {
    return undefined;
  }
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  return candidates.find((c) => MediaRecorder.isTypeSupported(c));
}

export interface MicLevelMonitorHandle {
  stop: () => void;
}

export interface MicLevelMonitorOptions {
  onLevel: (level: number) => void;
  speechThreshold?: number;
  microPauseMs?: number;
  autoSendSilenceMs?: number;
  currentTranscript?: () => string;
  onSpeechDetected?: () => void;
  onSpeechActivity?: () => void;
  onMicroPause?: () => void;
  onSilenceAfterSpeech?: () => void;
}

export function startMicLevelMonitor(
  stream: MediaStream,
  opts: MicLevelMonitorOptions
): MicLevelMonitorHandle | null {
  if (typeof window === "undefined") return null;
  const AudioCtx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtx) return null;

  let ctx: AudioContext | null = null;
  let source: MediaStreamAudioSourceNode | null = null;
  let analyser: AnalyserNode | null = null;
  let rafId: number | null = null;
  let silenceSince: number | null = null;
  let microPauseTimer: number | null = null;
  let stopped = false;
  let speechDetected = false;
  let silenceFired = false;
  let microPauseFired = false;
  let lastEmitTs = 0;

  try {
    ctx = new AudioCtx();
    source = ctx.createMediaStreamSource(stream);
    analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    source.connect(analyser);
  } catch {
    try {
      ctx?.close();
    } catch {
      // ignore
    }
    return null;
  }

  const data = new Uint8Array(analyser.fftSize);
  let startTs: number | null = null;
  let lastFrameTs: number | null = null;
  let noiseFloor = 0.008;
  let noiseSamples = 0;
  let noiseSum = 0;
  let speechActiveMs = 0;

  const baseSpeechThreshold = opts.speechThreshold ?? 0.032;

  const tick = (ts: number) => {
    if (stopped || !analyser) return;
    if (startTs === null) startTs = ts;
    const dt = lastFrameTs === null ? 16 : Math.min(100, Math.max(0, ts - lastFrameTs));
    lastFrameTs = ts;

    analyser.getByteTimeDomainData(data);
    let sumSq = 0;
    for (let i = 0; i < data.length; i++) {
      const v = (data[i] - 128) / 128;
      sumSq += v * v;
    }
    const rms = Math.sqrt(sumSq / data.length);
    const normalized = Math.min(1, Math.max(0, rms * 5.0));

    if (ts - lastEmitTs >= 45) {
      lastEmitTs = ts;
      opts.onLevel(normalized);
    }

    // Calibrate adaptive noise floor during first ~250ms, then track slowly while quiet
    if (ts - startTs < 250) {
      noiseSum += rms;
      noiseSamples += 1;
      noiseFloor = Math.min(0.03, Math.max(0.004, noiseSum / noiseSamples));
    }

    const startThreshold = Math.max(baseSpeechThreshold, noiseFloor * 2.4);
    const continueThreshold = Math.max(0.014, noiseFloor * 1.5);

    if (!speechDetected) {
      if (rms >= startThreshold) {
        speechActiveMs += dt;
        if (speechActiveMs >= 220) {
          speechDetected = true;
          opts.onSpeechDetected?.();
        }
      } else {
        speechActiveMs = Math.max(0, speechActiveMs - dt * 0.5);
        if (ts - startTs >= 250) {
          noiseFloor = Math.min(0.03, Math.max(0.004, noiseFloor * 0.96 + rms * 0.04));
        }
      }
    } else if (rms >= continueThreshold) {
      opts.onSpeechActivity?.();
      microPauseFired = false;
      if (microPauseTimer !== null) {
        window.clearTimeout(microPauseTimer);
        microPauseTimer = null;
      }
      silenceSince = null;
    } else {
      if (!microPauseFired && opts.microPauseMs && opts.microPauseMs > 0 && opts.onMicroPause && microPauseTimer === null) {
        microPauseTimer = window.setTimeout(() => {
          microPauseTimer = null;
          if (!stopped && !microPauseFired && !silenceFired) {
            microPauseFired = true;
            opts.onMicroPause?.();
          }
        }, opts.microPauseMs);
      }
      if (!silenceFired && opts.autoSendSilenceMs && opts.autoSendSilenceMs > 0) {
        silenceSince ??= ts;
        // An interim transcript may arrive during the pause. Re-evaluate it
        // without restarting the silence clock or using an earlier utterance.
        if (ts - silenceSince >= endPauseMs(opts.currentTranscript?.() ?? "", opts.autoSendSilenceMs)) {
          silenceFired = true;
          opts.onSilenceAfterSpeech?.();
        }
      }
    }

    rafId = window.requestAnimationFrame(tick);
  };

  rafId = window.requestAnimationFrame(tick);

  return {
    stop: () => {
      if (stopped) return;
      stopped = true;
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      if (microPauseTimer !== null) {
        window.clearTimeout(microPauseTimer);
        microPauseTimer = null;
      }
      try {
        source?.disconnect();
      } catch {
        // ignore
      }
      try {
        analyser?.disconnect();
      } catch {
        // ignore
      }
      try {
        ctx?.close();
      } catch {
        // ignore
      }
      opts.onLevel(0);
    },
  };
}

export function startBrowserSpeechCapture(
  lang: string,
  onInterim: (txt: string) => void,
  onFinal: (txt: string) => void,
  onError: (msg: string) => void,
  options?: BrowserSpeechOptions
): BrowserSpeechHandle | null {
  if (typeof window === "undefined") return null;
  const SpeechRec =
    (window as unknown as { SpeechRecognition?: new () => SpeechRecognitionInstance }).SpeechRecognition ||
    (window as unknown as { webkitSpeechRecognition?: new () => SpeechRecognitionInstance }).webkitSpeechRecognition;

  if (!SpeechRec) {
    onError("Browser Speech Recognition not supported in this browser; use Server Mic Audio or type.");
    return null;
  }

  const rec = new SpeechRec();
  rec.lang = _LANG_TO_BCP47[(lang || "hinglish").toLowerCase()] || "en-IN";
  rec.interimResults = true;
  rec.continuous = true;

  let latestTranscript = "";
  let lastSpeculatedText = "";
  let hasFinalOnly = false;
  let finished = false;
  let hadFatalError = false;
  let fallbackTimer: number | null = null;
  let microPauseTimer: number | null = null;
  let autoSendTimer: number | null = null;

  const clearTimers = () => {
    if (fallbackTimer !== null) {
      window.clearTimeout(fallbackTimer);
      fallbackTimer = null;
    }
    if (microPauseTimer !== null) {
      window.clearTimeout(microPauseTimer);
      microPauseTimer = null;
    }
    if (autoSendTimer !== null) {
      window.clearTimeout(autoSendTimer);
      autoSendTimer = null;
    }
  };

  const finalize = () => {
    if (finished) return;
    finished = true;
    clearTimers();
    const text = latestTranscript.trim();
    // Do not overwrite a real mic/permission error with an empty-transcript warning
    if (hadFatalError && !text) return;
    onFinal(text);
  };

  rec.onresult = (event: SpeechRecognitionEventLike) => {
    const finalizedParts: string[] = [];
    const interimParts: string[] = [];
    for (let i = 0; i < event.results.length; i++) {
      const piece = event.results[i][0]?.transcript?.trim();
      if (!piece) continue;
      if (event.results[i].isFinal) {
        finalizedParts.push(piece);
      } else {
        interimParts.push(piece);
      }
    }
    const nextTranscript = [...finalizedParts, ...interimParts].join(" ").trim();
    hasFinalOnly = finalizedParts.length > 0 && interimParts.length === 0;

    if (nextTranscript && nextTranscript !== latestTranscript) {
      latestTranscript = nextTranscript;
      options?.onSpeechActivity?.();

      if (microPauseTimer !== null) {
        window.clearTimeout(microPauseTimer);
        microPauseTimer = null;
      }
      if (autoSendTimer !== null) {
        window.clearTimeout(autoSendTimer);
        autoSendTimer = null;
      }

      const wordCount = nextTranscript.split(/\s+/).filter(Boolean).length;
      const minWords = options?.minWordsForMicroPause ?? 4;
      if (options?.onMicroPause && wordCount >= minWords && nextTranscript !== lastSpeculatedText) {
        microPauseTimer = window.setTimeout(() => {
          microPauseTimer = null;
          if (!finished && latestTranscript && latestTranscript !== lastSpeculatedText) {
            lastSpeculatedText = latestTranscript;
            options.onMicroPause?.(latestTranscript);
          }
        }, options.microPauseMs ?? 450);
      }

      if (options?.autoSendPauseMs && options.autoSendPauseMs > 0) {
        autoSendTimer = window.setTimeout(() => {
          autoSendTimer = null;
          if (!finished && latestTranscript.trim()) {
            try {
              rec.stop();
            } catch {
              // ignore
            }
            finalize();
          }
        }, endPauseMs(latestTranscript, options.autoSendPauseMs));
      }
    }

    onInterim(latestTranscript);
  };

  rec.onerror = (ev: { error?: string }) => {
    if (ev.error && ev.error !== "aborted" && ev.error !== "no-speech") {
      hadFatalError = true;
      const friendly =
        ev.error === "not-allowed" || ev.error === "service-not-allowed"
          ? "Microphone permission denied. Allow mic access in browser settings or type your reply."
          : ev.error === "audio-capture"
          ? "No microphone detected. Check your audio input device or type your reply."
          : ev.error === "network"
          ? "Browser speech recognition network error. Switch to Server STT or type your reply."
          : `Mic error: ${ev.error}`;
      onError(friendly);
    }
    if (
      ev.error === "not-allowed" ||
      ev.error === "service-not-allowed" ||
      ev.error === "audio-capture" ||
      ev.error === "network"
    ) {
      finalize();
    }
  };

  rec.onend = () => {
    finalize();
  };

  try {
    rec.start();
  } catch (err) {
    onError(err instanceof Error ? err.message : "Could not start browser microphone.");
    return null;
  }

  return {
    stop: () => {
      try {
        rec.stop();
      } catch {
        // ignore
      }
      // If a final transcript already arrived with no pending interim words, finalize immediately (0ms)
      if (hasFinalOnly && latestTranscript.trim()) {
        finalize();
        return;
      }
      // Snappy 150ms fallback if browser delays or skips onend after PTT release
      if (fallbackTimer === null && !finished) {
        fallbackTimer = window.setTimeout(() => finalize(), 150);
      }
    },
    abort: () => {
      finished = true;
      clearTimers();
      try {
        rec.stop();
      } catch {
        // ignore
      }
    },
  };
}

interface SpeechRecognitionResultItem {
  0: { transcript: string };
  isFinal: boolean;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultItem>;
}

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}
