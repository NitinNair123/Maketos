"use client";

export type AudioContextCtor = typeof AudioContext;

function getAudioContextClass(): AudioContextCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    AudioContext?: AudioContextCtor;
    webkitAudioContext?: AudioContextCtor;
  };
  return win.AudioContext ?? win.webkitAudioContext ?? null;
}

function createAudioContext(): AudioContext | null {
  const Ctor = getAudioContextClass();
  if (!Ctor) return null;
  try {
    const ctx = new Ctor();
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => {});
    }
    return ctx;
  } catch {
    return null;
  }
}

function safeClose(ctx: AudioContext | null): void {
  if (!ctx) return;
  try {
    if (ctx.state !== "closed") {
      void ctx.close().catch(() => {});
    }
  } catch {
    // ignore close errors
  }
}

function schedulePickupClick(ctx: AudioContext, startTime: number, gainLevel = 0.09): void {
  const durationSec = 0.02; // crisp 20ms click
  const sampleCount = Math.max(1, Math.floor(ctx.sampleRate * durationSec));
  const buffer = ctx.createBuffer(1, sampleCount, ctx.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < sampleCount; i++) {
    const env = Math.exp((-i / sampleCount) * 8);
    data[i] = (Math.random() * 2 - 1) * env;
  }
  const source = ctx.createBufferSource();
  source.buffer = buffer;

  const filter = ctx.createBiquadFilter();
  filter.type = "highpass";
  filter.frequency.setValueAtTime(600, startTime);

  const gain = ctx.createGain();
  gain.gain.setValueAtTime(gainLevel, startTime);
  gain.gain.exponentialRampToValueAtTime(0.0001, startTime + durationSec);

  source.connect(filter);
  filter.connect(gain);
  gain.connect(ctx.destination);
  source.start(startTime);
  source.stop(startTime + durationSec);
}

export interface RingbackHandle {
  promise: Promise<void>;
  cancel: () => void;
}

/**
 * Plays authentic Indian dual-tone ringback (400 Hz + 425 Hz).
 * Cadence per cycle: 0.4s ON / 0.2s OFF / 0.4s ON, followed by a crisp 20ms pickup click.
 * 100% Web Audio API, zero external assets, SSR-safe.
 */
export function playIndianRingback(cycles = 1): RingbackHandle {
  const totalCycles = Math.max(1, Math.floor(cycles));
  let cancelled = false;
  let timerId: number | null = null;
  let ctx: AudioContext | null = null;
  let resolveFn: (() => void) | null = null;

  const cleanup = () => {
    if (timerId !== null && typeof window !== "undefined") {
      window.clearTimeout(timerId);
      timerId = null;
    }
    safeClose(ctx);
    ctx = null;
  };

  const promise = new Promise<void>((resolve) => {
    resolveFn = resolve;
    ctx = createAudioContext();
    if (!ctx) {
      resolve();
      return;
    }

    const baseTime = ctx.currentTime + 0.02;
    const toneGainPeak = 0.055;
    const ramp = 0.012;
    let cursor = baseTime;

    const scheduleDualToneBurst = (start: number, duration: number) => {
      if (!ctx) return;
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.linearRampToValueAtTime(toneGainPeak, start + ramp);
      gain.gain.setValueAtTime(toneGainPeak, Math.max(start + ramp, start + duration - ramp));
      gain.gain.linearRampToValueAtTime(0.0001, start + duration);
      gain.connect(ctx.destination);

      for (const freq of [400, 425]) {
        const osc = ctx.createOscillator();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, start);
        osc.connect(gain);
        osc.start(start);
        osc.stop(start + duration + 0.01);
      }
    };

    for (let c = 0; c < totalCycles; c++) {
      // 0.4s ON / 0.2s OFF / 0.4s ON
      scheduleDualToneBurst(cursor, 0.4);
      cursor += 0.6;
      scheduleDualToneBurst(cursor, 0.4);
      cursor += 0.4;
      if (c < totalCycles - 1) {
        cursor += 1.0; // inter-cycle pause if multiple cycles requested
      }
    }

    // Crisp 20ms pickup click shortly after final ring burst
    cursor += 0.06;
    schedulePickupClick(ctx, cursor, 0.085);
    const totalMs = Math.ceil((cursor + 0.05 - ctx.currentTime) * 1000);

    timerId = window.setTimeout(() => {
      timerId = null;
      if (!cancelled) {
        cleanup();
        resolve();
      }
    }, Math.max(50, totalMs));
  });

  const cancel = () => {
    if (cancelled) return;
    cancelled = true;
    cleanup();
    resolveFn?.();
  };

  return { promise, cancel };
}

/**
 * Plays a crisp disconnect click followed by two 400 Hz (0.3s) disconnect beeps.
 * Safely no-ops if Web Audio API is unavailable (including SSR).
 */
export function playHangupTone(): void {
  const ctx = createAudioContext();
  if (!ctx) return;

  const baseTime = ctx.currentTime + 0.01;
  schedulePickupClick(ctx, baseTime, 0.09);

  const scheduleBeep = (start: number, duration: number) => {
    const osc = ctx.createOscillator();
    osc.type = "sine";
    osc.frequency.setValueAtTime(400, start);

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.linearRampToValueAtTime(0.05, start + 0.01);
    gain.gain.setValueAtTime(0.05, start + duration - 0.015);
    gain.gain.linearRampToValueAtTime(0.0001, start + duration);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(start);
    osc.stop(start + duration + 0.01);
  };

  // Two 400 Hz 0.3s disconnect beeps with a short 0.15s gap
  scheduleBeep(baseTime + 0.05, 0.3);
  scheduleBeep(baseTime + 0.5, 0.3);

  const closeDelayMs = 950;
  if (typeof window !== "undefined") {
    window.setTimeout(() => safeClose(ctx), closeDelayMs);
  }
}

/**
 * Subtle toggleable phone-line comfort noise filtered through a 300-3400 Hz
 * telephony passband at ultra-low gain (0.004).
 */
export class TelephonyAmbience {
  private ctx: AudioContext | null = null;
  private source: AudioBufferSourceNode | null = null;
  private running = false;

  start(): void {
    if (this.running) return;
    const ctx = createAudioContext();
    if (!ctx) return;

    try {
      const sampleRate = ctx.sampleRate;
      const durationSec = 2.0;
      const length = Math.max(1, Math.floor(sampleRate * durationSec));
      const buffer = ctx.createBuffer(1, length, sampleRate);
      const data = buffer.getChannelData(0);

      for (let i = 0; i < length; i++) {
        data[i] = Math.random() * 2 - 1;
      }

      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.loop = true;

      // 300–3400 Hz authentic PSTN / telephony passband
      const highpass = ctx.createBiquadFilter();
      highpass.type = "highpass";
      highpass.frequency.setValueAtTime(300, ctx.currentTime);
      highpass.Q.setValueAtTime(0.707, ctx.currentTime);

      const lowpass = ctx.createBiquadFilter();
      lowpass.type = "lowpass";
      lowpass.frequency.setValueAtTime(3400, ctx.currentTime);
      lowpass.Q.setValueAtTime(0.707, ctx.currentTime);

      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.004, ctx.currentTime);

      source.connect(highpass);
      highpass.connect(lowpass);
      lowpass.connect(gain);
      gain.connect(ctx.destination);
      source.start();

      this.ctx = ctx;
      this.source = source;
      this.running = true;
    } catch {
      safeClose(ctx);
      this.ctx = null;
      this.source = null;
      this.running = false;
    }
  }

  stop(): void {
    if (!this.running && !this.ctx) return;
    try {
      this.source?.stop();
      this.source?.disconnect();
    } catch {
      // ignore if already stopped
    }
    safeClose(this.ctx);
    this.source = null;
    this.ctx = null;
    this.running = false;
  }

  isRunning(): boolean {
    return this.running;
  }
}
