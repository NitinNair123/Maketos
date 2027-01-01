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
  active = false;

  constructor(rate: number, start: () => void, append: (frame: Float32Array) => void, end: () => void) {
    this.rate = rate;
    this.start = start;
    this.append = append;
    this.end = end;
  }

  push(frame: Float32Array, playing: boolean) {
    const ms = frame.length * 1000 / this.rate;
    let power = 0;
    for (const x of frame) power += x*x;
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
      this.start();
      for (const f of this.lead) this.append(f);
      this.lead = [];
      return;
    }

    this.append(frame);
    this.elapsed += ms;
    if (voice) {
      if (this.quiet >= 250) this.lastBreak = this.elapsed;
      this.voiced += ms;
    }
    this.quiet = voice ? 0 : this.quiet + ms;
    // Greetings, short corrections and halting speakers often pause before
    // continuing. Give them more room than a sustained, fluent question.
    const speechMs = this.elapsed - this.quiet;
    const halting = speechMs < 980 || this.voiced < speechMs * .48;
    // Be conservative while a phrase is forming, especially after a gap.
    // A fluent stretch can yield sooner without splitting a greeting or date.
    const fluent = speechMs >= 2350 && speechMs - this.lastBreak >= 2000;
    const patience = halting ? 485 : fluent ? 210 : 302;
    if (this.quiet >= patience || this.elapsed >= 45000) {
      this.reset();
      this.end();
    }
  }

  reset() {
    this.lead = [];
    this.active = false;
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
