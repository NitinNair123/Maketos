type Hooks = {
  stream?: {
    start(frames: Float32Array[], resume?: boolean): boolean;
    write(frame: Float32Array): void;
    finish(signal: AbortSignal, interrupted?: boolean): Promise<string | null>;
    partial: string;
    capture?: number;
  };
  early?: (id: number, frames: Float32Array[], interrupted: boolean) => boolean;
  playback: () => string | null;
  duck: (active: boolean) => void;
  interrupt: () => void;
  hold?: () => void;
  recognize: (frames: Float32Array[], prewarm: boolean, signal: AbortSignal) => Promise<string>;
  pause: (text: string) => number;
  cutIn: (text: string, seconds: number) => boolean;
  send: (text: string, interrupted: boolean, cut: boolean, frames: Float32Array[]) => void;
  status: (message: string) => void;
  error: () => void;
};

function clean(text: string) {
  return text.toLowerCase().replace(/[^\p{L}\p{N}\p{M}]+/gu, " ").trim();
}

export function takesFloor(text: string, playback: string | null) {
  const words = clean(text);
  if (!words) return false;
  if (playback === null) return true;
  if (/^(?:(?:m+|h+m+|mm hmm|uh huh|aha|right|okay|ok|yes|yeah|yep|sure|i see|got it|haan|han|ji|achha|accha|हां|हाँ|जी|अच्छा|ठीक है|ஆமா|சரி|అవును|సరే|ಹೌದು|ಸರಿ|അതെ|ശരി|হ্যাঁ|আচ্ছা|હા|હં|हो|बरं|ହଁ|ଆଚ୍ଛା|ਹਾਂ|ਜੀ)\s*){1,3}$/u.test(words)) return false;
  return !words.includes(" ") || !(" " + clean(playback) + " ").includes(" " + words + " ");
}

// Brief pauses after introductions and requests for the floor are common.
// Keep recognition incremental while delaying only the decision to reply.
export function waitingForClock(text: string) {
  const words = clean(text);
  // Partial code-mixed recognition often stays in Devanagari until the
  // final. Keep the same recognition segment open across a date/time pause.
  return /(?:call (?:you|me)|कॉल यू|फोन कर|फ़ोन कर|मैं आपको)/u.test(words) &&
    /(?:^| )(?:today|tomorrow|tonight|morning|evening|afternoon|at|कल|आज|सुबह|शाम|दोपहर|टु[मॉोा]+\S*|इव\S*|मॉर्निंग|आफ्टरनून)$/u.test(words);
}

export function streamPause(text: string, pending: boolean) {
  const words = clean(text);
  // Incomplete thoughts need another beat, even during a quick correction.
  if (/(?:^| )(?:but|because|and|actually|i mean|lekin|aur|kyunki|kyonki|mera matlab|matlab|nahi mera matlab|लेकिन|और|क्योंकि|मेरा मतलब|दरअसल)$/u.test(words)) return 900;
  if (/(?:^| )(?:classes|क्लासेज|क्लासेज़|fees|फीस|sirf|सिर्फ|सिर्फ़|main clear kar doon|मैं क्लियर कर दूँ)$/u.test(words)) return 750;
  if (/[?？]$/.test(text.trim())) return 205;
  if (/(?:^| )(?:kitne baje|kitna hai|kya hai|baat kar sakte hain|theek hai na|कितने बजे|कितना है|क्या है|बात कर सकते हैं|ठीक है ना)$/u.test(words)) return 220;
  if (/^(?:rukiye|rukiyega|ek minute|ek second|suniye|रुकिए|रुकिये|एक मिनट|एक सेकंड|सुनिए)(?: |$)/u.test(words)
      && words.split(" ").length <= 4) return 850;
  if (/^(?:namaste|namaskar|नमस्ते|नमस्कार|हेलो|हैलो)(?: |$)/u.test(words)
      && words.split(" ").length <= 10) return 950;
  if (/^(?:hi|hey|hello|good morning|good afternoon|good evening|this is|my name is|i am calling)\b/.test(words)
      && words.split(" ").length <= 12 && !/[?？]$/.test(text)) return 950;
  if (/^(?:wait|no|but|actually)\b.*\b(?:not|isn t|is|was|costs?)\b.+\S$/u.test(words)
      && words.split(" ").length >= 5 && !/\b(?:the|a|an|to|for|of|is|not)$/.test(words)) return 250;
  if (/^(?:wait|hold on|one second|just a moment|let me|actually|sorry|but)\b/.test(words)
      && (words.split(" ").length <= 4 || /\b(?:clarify|explain|finish|add|say)$/.test(words))) return 850;
  if (/[?？]$/.test(text) || /^(?:how|what|why|where|when|which|who|can you|could you|do you|is it)\b/.test(words)) return 205;
  return pending ? 560 : 520;
}

// Fast endpoints are reserved for complete questions. A recognizer may insert
// punctuation mid-sentence, especially after a price or during a correction.
export function minimumQuiet(text: string, interrupted: boolean, spokenMs: number) {
  if (interrupted || spokenMs < 1200 || streamPause(text, true) > 250) return 380;
  const words = clean(text);
  return words.split(/\s+/).length >= 5 &&
    /(?:^| )(?:hain|hai|hoga|karun|karoon|chahiye|चाहिए|है|हैं|होगा|करूँ|करूं|रहेगा|work for you|do you think|is that okay)$/u.test(words)
    ? 285 : 380;
}

// All timing uses samples, so slow rendering doesn't count as a pause.
export class Duplex {
  private h: Hooks;
  private rate: number;
  private pre: Float32Array[] = [];
  private audio: Float32Array[] = [];
  private floor = .003;
  private onset = 0;
  private quiet = 0;
  private age = 0;
  private playback: string | null = null;
  private interrupted = false;
  private version = 0;
  private pending?: AbortController;
  private sentVersion = 0;
  private shortReleased = false;
  private held = false;
  private checked = -1;
  private text = "";
  private lastCheck = -5000;
  private streaming = false;
  private fastFinal = false;
  private sentBoundary = 0;
  private prefix = "";
  private closed = false;
  private epoch = 0;

  constructor(rate: number, hooks: Hooks) {
    this.rate = rate;
    this.h = hooks;
  }

  close() {
    this.closed = true;
    this.reset();
  }

  private reset() {
    this.epoch++;
    this.streaming = this.fastFinal = false;
    this.sentBoundary = 0;
    this.prefix = "";
    this.pre = [];
    this.audio = [];
    this.age = this.quiet = this.onset = this.version = 0;
    this.pending?.abort();
    this.pending = undefined;
    this.interrupted = this.shortReleased = this.held = false;
    this.checked = -1;
    this.lastCheck = -5000;
    this.playback = null;
    this.text = "";
    this.h.duck(false);
    if (!this.closed) this.h.status("Listening");
  }

  private finish(cut = false) {
    const { text, interrupted, playback, audio } = this;
    this.reset();
    if (takesFloor(text, playback)) this.h.send(text, interrupted, cut, audio);
  }

  private async check(limit = false) {
    const boundary = this.audio.length;
    const { epoch, version } = this;
    const request = this.pending = new AbortController();
    this.sentVersion = version;
    this.lastCheck = this.age;
    try {
      const streamed = this.streaming ? await this.h.stream?.finish(request.signal, this.interrupted) : null;
      if (epoch !== this.epoch || request.signal.aborted) return;
      this.streaming = false;
      this.fastFinal = !!streamed;
      this.sentBoundary = boundary;
      const result = streamed ? (this.prefix + " " + streamed).trim() : await this.h.recognize(this.audio.slice(), this.playback === null && this.quiet >= 360, request.signal);
      if (epoch !== this.epoch || request.signal.aborted) return;
      this.checked = version;
      this.text = result.trim();
      if (takesFloor(result, this.playback)) {
        if (this.playback !== null && !this.interrupted) {
          this.interrupted = true;
          this.h.interrupt();
        }
        if (!this.interrupted && this.quiet < 350 && this.h.cutIn(result, this.age / 1000)) {
          this.split(boundary, true);
          return;
        }
      } else if (streamed && version !== this.version) {
        // A delayed acknowledgment can finish during the next sentence. Replay
        // only the unrecognized tail so its silence and onset clocks start fresh.
        this.split(boundary, false);
        return;
      } else if (version === this.version && this.quiet >= 200) {
        this.reset();
        return;
      }
      this.pending = undefined;
      if (limit) this.split(boundary, false);
    } catch {
      if (epoch === this.epoch && !request.signal.aborted) {
        this.reset();
        this.h.error();
      }
    }
  }

  // Preserve audio that arrived while the provider was processing the snapshot.
  private split(boundary: number, cut: boolean) {
    const tail = this.audio.slice(boundary);
    this.finish(cut);
    for (const frame of tail) this.push(frame);
  }

  push(frame: Float32Array) {
    if (this.closed) return;
    const ms = frame.length * 1000 / this.rate;
    let energy = 0;
    for (const x of frame) energy += x * x;
    const rms = Math.sqrt(energy / frame.length);
    const voiced = rms > Math.max(.011, this.floor * 3);
    if (!this.audio.length) {
      if (!voiced) this.floor += .035 * (rms - this.floor);
      this.pre.push(frame);
      if (this.pre.length > Math.ceil(320 / ms)) this.pre.shift();
      if (voiced && !this.onset) this.playback = this.h.playback();
      this.onset = voiced ? this.onset + ms : Math.max(0, this.onset - ms * 2);
      if (this.onset < 110) return;
      this.audio = this.pre;
      this.streaming = this.h.stream?.start(this.audio) ?? false;
      this.pre = [];
      this.age = this.onset;
      this.h.status("Hearing you");
      if (this.playback !== null) this.h.duck(true);
    } else {
      this.audio.push(frame);
      if (this.streaming) this.h.stream?.write(frame);
      this.age += ms;
    }
    // If speech resumed while a final was in flight, stream only the continuation.
    // Keep all PCM until commit in case the socket fails and we need one WAV.
    if (this.fastFinal && !this.pending && !this.streaming && (voiced || this.checked !== this.version)) {
      this.prefix = takesFloor(this.text, this.playback) ? this.text : "";
      this.streaming = this.h.stream?.start(this.audio.slice(this.sentBoundary), !!this.prefix) ?? false;
      this.fastFinal = false;
    }
    this.quiet = voiced ? 0 : this.quiet + ms;
    if (voiced) this.version++;
    // Pause sustained overlap reversibly, even if recognition is still in flight.
    if (this.playback !== null && !this.interrupted) {
      if (this.shortReleased && voiced) {
        this.shortReleased = false;
        this.h.duck(true);
      }
      // age includes the speech that opened the mic. version starts after
      // onset, so counting only version made us wait for the same 110 ms twice.
      // This hold is reversible. Only the recognized words can cancel a reply.
      const voicedMs = this.onset + Math.max(0, this.version - 1) * ms;
      if (!this.held && !this.shortReleased && voiced && voicedMs >= 170) {
        this.held = true;
        this.h.hold?.();
      }
      // Never leave a short acknowledgment holding the queue during a network stall.
      if ((!this.held || voicedMs < 325) && !this.shortReleased && this.quiet >= 520) {
        this.held = false;
        this.shortReleased = true;
        this.h.duck(false);
      }
    }
    if (this.streaming && this.playback !== null && !this.interrupted && this.h.stream?.partial &&
        takesFloor(this.h.stream.partial, this.playback) &&
        (/^(?:wait|stop|hold on|listen|no|rukiye|suniye|ruk jao|nahi|रुकिए|रुकिये|सुनिए|नहीं)(?: |$)/u.test(clean(this.h.stream.partial)) ||
          this.h.stream.partial.split(/\s+/).length >= 3)) {
      this.interrupted = true;
      this.h.interrupt();
    }
    if (this.streaming && !this.pending && this.age < 30000) {
      const partial = this.h.stream?.partial || "";
      const cut = !this.interrupted && this.quiet < 150 && partial && this.h.cutIn(partial, this.age / 1000);
      const brief = this.age - this.quiet < 800;
      // A delayed "Wait" partial should not stall endpointing after a longer
      // phrase. Recognition may finalize early, but the turn still waits below.
      const onsetOnly = /^(wait|hold on|no)\b/i.test(clean(partial)) &&
        !/\b(let me|clarify|explain|finish)\b/i.test(clean(partial)) && this.age - this.quiet > 1200;
      const continuing = !onsetOnly && streamPause(partial, true) >= 850;
      const fast = streamPause(partial, true) <= 250 || this.interrupted || !!this.prefix;
      const endpoint = continuing ? 680 : brief ? 420 : waitingForClock(partial) ? 320 : fast ? 85 : 105;
      if (this.quiet >= endpoint || cut) void this.check();
      return;
    }
    if (this.age >= 30000 && !this.pending && this.checked !== this.version) {
      void this.check(true);
      return;
    }
    if (this.age > 45000) { this.reset(); this.h.error(); return; }
    if (this.pending) {
      // Confirm the endpoint while the final travels back. Never submit partial words.
      const stream = this.h.stream;
      const partial = stream?.partial || "";
      const spokenMs = this.age - this.quiet;
      const correction = this.interrupted && spokenMs >= 1400 &&
        /\b(not|never|wrong|incorrect|isn.t|don.t|didn.t)\b/i.test(partial) && !/\b(let me|clarify|explain)\b/i.test(partial);
      const pause = streamPause(partial, true);
      // Starting recognition early is safe. Committing an unfinished clause
      // after only 205 ms lost "sirf weekends" and the end of a price question.
      const minimum = minimumQuiet(partial, this.interrupted, spokenMs);
      const threshold = Math.max(minimum, correction && pause <= 560 ? 380 :
        (pause <= 560 && spokenMs >= 1500 && partial.split(/\s+/).length >= 4 ? minimum : pause));
      if (this.streaming && stream?.capture && this.version === this.sentVersion &&
          this.quiet >= threshold && spokenMs >= 950 &&
          (this.playback === null || this.interrupted) &&
          (stream.partial.trim().split(/\s+/).length >= 3 || this.interrupted ||
            /^(how much|how many|what is|what are|can you|do you)\b/i.test(stream.partial)) &&
          (correction || this.h.pause(partial) <= 1100) && !/co[ -]?work/i.test(this.prefix + " " + partial) &&
          this.h.early?.(stream.capture, this.audio.slice(), this.interrupted)) {
        this.pending = undefined; // let recognition complete on the same socket
        this.reset();
        return;
      }
      // A live final is bounded by the socket timeout and its continuation
      // has a separate capture. Don't abort the socket to retry an older WAV.
      if (this.streaming) return;
      // A newer snapshot includes the old speech. Discard the stale result even
      // when the transport cannot cancel a transcription already in progress.
      if (this.age >= 30000 || this.version === this.sentVersion ||
          this.age - this.lastCheck < 1000 || this.quiet < 460) return;
      this.pending.abort();
      void this.check();
      return;
    }
    if (this.checked === this.version) {
      const pause = this.h.pause(this.text);
      if (this.quiet >= (this.fastFinal && pause <= 1100 ? Math.max(minimumQuiet(this.text, this.interrupted, this.age - this.quiet), streamPause(this.text, false)) : pause)) this.finish();
      return;
    }
    const probe = this.playback !== null && this.lastCheck < 0 && this.age >= 650;
    const longPitch = this.age >= 8000 && this.age - this.lastCheck >= 5000;
    const overlap = this.playback !== null && !this.interrupted;
    const pause = overlap ? 220 : this.interrupted ? 550 : 460;
    if (probe || longPitch || (this.quiet >= pause && this.age - this.lastCheck >= 500)) void this.check();
  }
}
