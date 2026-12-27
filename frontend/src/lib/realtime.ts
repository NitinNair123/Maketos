import { downsampleTo16k } from "./audio-recorder";

// One authenticated channel per Auto session. A late connection joins only
// at the next utterance boundary. Never submit a partial as a completed turn.
export class LiveVoice {
  private ws?: WebSocket;
  private retry?: number;
  private closed = false;
  private frames: Float32Array[] = [];
  private capturing = false;
  private waiting?: (text: string | null) => void;
  private retries = 0;
  private rate: number;
  capture = 0;
  channel = "";
  turn = "";
  private firstPlayed = "";

  mute() {
    if (this.turn && this.ws?.readyState === WebSocket.OPEN) this.ws.send("mute:" + this.turn);
    this.turn = "";
  }

  acceptFrame(turn: string, text: string, data: string, first: boolean) {
    if (!turn || this.turn !== turn || this.closed) return;
    if (first && this.firstPlayed === turn) return;
    if (first) this.firstPlayed = turn;
    this.onAudio(text, data);
  }
  partial = "";
  onAudio: (text: string, data: string) => void;

  constructor(url: string, rate: number, audio: (text: string, data: string) => void) {
    this.rate = rate;
    this.onAudio = audio;
    const connect = () => {
      if (this.closed) return;
      const ws = this.ws = new WebSocket(url);
      ws.onmessage = ({ data }) => {
        if (this.closed || ws !== this.ws) return;
        const event = JSON.parse(data);
        if (event.capture !== undefined && event.capture !== this.capture) return;
        if (event.type === "ready") {
          this.capture = 0;
          this.channel = event.channel;
          this.retries = 0;
        } else if (event.type === "mulaw" && event.turn === this.turn) {
          this.acceptFrame(event.turn, event.text, event.audio, event.first === true);
        } else if (event.type === "partial" && this.capturing) {
          this.partial = event.text;
        } else if (event.type === "final") {
          this.waiting?.(event.text);
          this.capturing = false;
        }
      };
      ws.onclose = () => {
        this.channel = "";
        this.capturing = false;
        this.waiting?.(null);
        if (!this.closed && this.retries++ < 3) this.retry = window.setTimeout(connect, 1000 * this.retries);
      };
    };
    connect();
  }

  // The HTTP trainee event can beat the websocket final on a congested link.
  // It contains the same server-confirmed words. Release only that capture.
  confirm(id: number, text: string) {
    if (this.capture !== id || !this.waiting) return;
    this.waiting(text);
    this.capturing = false;
  }

  start(frames: Float32Array[], resume = false) {
    if (!this.channel || this.ws?.readyState !== WebSocket.OPEN || this.waiting || this.capturing) return false;
    if (resume && !this.capture) return false;
    this.partial = "";
    this.capturing = true;
    this.capture++;
    this.ws.send(resume ? "resume" : "start");
    this.frames = frames.slice();
    this.flush();
    return true;
  }

  private flush() {
    if (!this.frames.length || !this.capturing || this.ws?.readyState !== WebSocket.OPEN) return;
    const samples = downsampleTo16k(this.frames, this.rate);
    this.frames = [];
    const pcm = Int16Array.from(samples, x => Math.max(-32768, Math.min(32767, x * 32768)));
    // Bound each frame, including buffered speech resumed after a short pause.
    for (let i = 0; i < pcm.length; i += 3200) this.ws.send(pcm.slice(i, i + 3200).buffer);
  }

  write(frame: Float32Array) {
    if (!this.capturing || this.waiting) return;
    if ((this.ws?.bufferedAmount ?? 0) > 64000) { this.ws?.close(); return; }
    this.frames.push(frame);
    if (this.frames.length * frame.length >= this.rate * .04) this.flush();
  }

  async finish(signal: AbortSignal, interrupted = false): Promise<string | null> {
    if (!this.capturing || this.ws?.readyState !== WebSocket.OPEN) return null;
    this.flush();
    const ws = this.ws;
    return new Promise(resolve => {
      const cancel = () => {
        ws.close();
        this.waiting?.(null);
      };
      const timer = window.setTimeout(cancel, 2700);
      this.waiting = text => {
        clearTimeout(timer);
        signal.removeEventListener("abort", cancel);
        this.waiting = undefined;
        resolve(text);
      };
      signal.addEventListener("abort", cancel, { once: true });
      ws.send(interrupted ? "end-interrupt" : "end");
    });
  }

  close() {
    this.closed = true;
    clearTimeout(this.retry);
    this.ws?.close();
    this.waiting?.(null);
  }
}
