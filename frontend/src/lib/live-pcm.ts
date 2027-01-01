/** Local endpointing for Live 1 over a scoped interaction socket. No idle
 * microphone audio is uploaded. Keep enough lead-in for soft consonants. */
export type LiveInput = { event_type: string; data?: string };

export class LiveEndpoint {
  private readonly rate: number;
  private readonly start: () => void;
  private readonly append: (frame: Float32Array) => void;
  private readonly end: () => void;
  private lead: Float32Array[] = [];
  private floor = .002;
  private onset = 0;
  private quiet = 0;
  private elapsed = 0;
  private voiced = 0;
  private lastBreak = 0;
  private lastPause = 0;
  private peak = 0;
  private lastLevel = 0;
  private fading = false;
  private releaseMs = 0;
  active = false;

  constructor(rate: number, start: () => void, append: (frame: Float32Array) => void, end: () => void) {
    this.rate = rate;
    this.start = start;
    this.append = append;
    this.end = end;
  }

  push(frame: Float32Array, playing: boolean) {
    const ms = frame.length * 1000 / this.rate;
    let power = 0, crossings = 0;
    for (let i = 0; i < frame.length; ++i) {
      const x = frame[i];
      power += x*x;
      if (i && (x < 0) !== (frame[i-1] < 0)) crossings++;
    }
    const rms = Math.sqrt(power / frame.length);
    // Follow quiet syllables once the onset is established. Keep the full
    // onset threshold for room noise, breaths and accidental interruptions.
    const voice = rms >= Math.max(this.active ? .0018 : .012, this.floor * (this.active ? 2 : 3.5));

    if (!this.active) {
      this.lead.push(frame);
      if (this.lead.length > Math.ceil(440 / ms)) this.lead.shift();
      if (!voice) this.floor += .04 * (Math.min(rms, .018) - this.floor);
      this.onset = voice ? this.onset + ms : Math.max(0, this.onset - ms * 1.5);
      if (this.onset < (playing ? 144 : 64)) return;
      this.active = true;
      this.voiced = this.elapsed = this.onset;
      this.peak = this.lastLevel = rms;
      this.start();
      for (const f of this.lead) this.append(f);
      this.lead = [];
      return;
    }

    this.append(frame);
    this.elapsed += ms;
    if (voice) {
      // Track clause boundaries even when a 250 ms gap straddles two frames.
      if (this.quiet >= 120) {
        this.lastPause = this.quiet;
        this.lastBreak = this.elapsed;
        this.peak = 0;
      }
      // A brief noisy consonant at the end of continuous speech is easy
      // to confuse with a breath. Count crossings per second, not per frame,
      // and forget the evidence as soon as a vowel resumes.
      if (this.quiet >= 60) this.releaseMs = 0;
      this.releaseMs = crossings >= ms * 1.7
        ? Math.min(65, this.releaseMs + ms) : Math.max(0, this.releaseMs - ms * 2);
      this.peak = Math.max(rms, this.peak * Math.exp(-ms / 170));
      this.fading = rms < this.peak * .52 && (rms < this.lastLevel || rms < this.peak * .16);
      this.lastLevel = rms;
      this.voiced += ms;
    }
    this.quiet = voice ? 0 : this.quiet + ms;
    // Greetings, short corrections and halting speakers often pause before
    // continuing. Give them more room than a sustained, fluent question.
    const speechMs = this.elapsed - this.quiet;
    const halting = speechMs < 980 || this.voiced < speechMs * .48;
    // A fluent final clause can follow an English/Hindi switch or a restart.
    // A long, hesitant break still protects a short correction or a clock.
    const clause = speechMs - this.lastBreak;
    const fluent = speechMs >= 2350 && clause >= 2050;
    const resumed = this.lastPause < 340 && speechMs >= 3050 && clause >= 950 && this.voiced >= 2150;
    // A brief, stressed last word can complete a longer thought after a
    // measured pause. Do not rush soft, trailing fragments or long hesitations.
    const accent = speechMs >= 2750 && this.lastPause < 300 && clause >= 430
      && this.peak > Math.max(.045, this.floor * 10);
    const clearTail = this.fading && this.floor < .006 && this.voiced >= .67 * speechMs;
    const softEnding = speechMs >= 2350 && clause < 400 && this.lastPause < 200
      && this.lastLevel < .012;
    const shortRelease = speechMs >= 1700 && !this.lastBreak && this.voiced >= .94 * speechMs
      && this.releaseMs >= 36 && this.lastLevel < .3 * this.peak && this.floor < .004;
    const patience = halting ? 485
      : clearTail && (fluent || resumed || accent || shortRelease) ? 100
      : fluent || resumed || softEnding ? 205 : 302;
    if (this.quiet >= patience || this.elapsed >= 45000) {
      this.reset();
      this.end();
    }
  }

  reset() {
    this.lead = [];
    this.active = false;
    this.releaseMs = this.lastPause = this.peak = this.lastLevel = 0;
    this.fading = false;
    this.onset = this.elapsed = this.quiet = this.voiced = this.lastBreak = 0;
  }
}

/** A single ordered Web Audio timeline. Cancel queued audio on a genuine
 * interruption. Preserve silence within a reply, including thinking pauses. */
export class LivePlayback {
  private readonly context: AudioContext;
  private readonly speaking: (active: boolean) => void;
  private sources = new Set<AudioBufferSourceNode>();
  private next = 0;
  private first = true;
  private silentTail = new Int16Array(0);
  private sampleRate = 24000;

  constructor(context: AudioContext, speaking: (active: boolean) => void) {
    this.context = context;
    this.speaking = speaking;
  }

  get playing() { return this.sources.size > 0; }

  begin(mime?: string) {
    const hz = Number(mime?.match(/rate=(\d+)/)?.[1] || 24000);
    if (hz < 8000 || hz > 48000) throw Error("Unexpected audio sample rate");
    this.sampleRate = hz;
    this.first = true;
    this.silentTail = new Int16Array(0);
  }

  append(base64: string) {
    const ctx = this.context;
    const bytes = Uint8Array.from(atob(base64), c => c.charCodeAt(0));
    let pcm: Int16Array = new Int16Array(bytes.buffer);
    if (!pcm.length || ctx.state === "closed") return;
    if (this.first) {
      const lead = Math.round(this.sampleRate * .014);
      const start = pcm.findIndex(x => Math.abs(x) > 90);
      if (start === -1) {
        this.silentTail = pcm.slice(-lead);
        return;
      }
      const prefix = this.silentTail.subarray(Math.min(0, start - lead));
      if (start < lead && prefix.length) {
        const merged = new Int16Array(prefix.length + pcm.length);
        merged.set(prefix);
        merged.set(pcm, prefix.length);
        pcm = merged;
      } else {
        pcm = pcm.subarray(Math.max(0, start - lead));
      }
      this.silentTail = new Int16Array(0);
    }
    const buffer = ctx.createBuffer(1, pcm.length, this.sampleRate);
    const channel = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; ++i) channel[i] = pcm[i] / 32768;
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);
    source.onended = () => {
      source.disconnect();
      if (this.sources.delete(source) && !this.playing) this.speaking(false);
    };
    if (!this.playing) this.speaking(true);
    this.sources.add(source);
    this.next = Math.max(this.next, ctx.currentTime + (this.first ? .009 : 0));
    source.start(this.next);
    this.next += buffer.duration;
    this.first = false;
  }

  interrupt() {
    for (const source of this.sources) {
      source.onended = null;
      source.stop();
      source.disconnect();
    }
    if (this.playing) this.speaking(false);
    this.sources.clear();
    this.next = 0;
    this.first = true;
    this.silentTail = new Int16Array(0);
  }
}
