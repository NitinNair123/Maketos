/** Mic PCM only. Keep a bounded lead-in for recognition lag, then retain
 * only windows attributed to confirmed trainee speech. Never mix remote audio. */
export class LiveReview {
  private frames: Float32Array[] = [];
  private count = 0;
  private speaking = false;
  private enabled = true;
  private readonly rate: number;
  private readonly submit: (frames: Float32Array[]) => void;

  constructor(rate: number, submit: (frames: Float32Array[]) => void) {
    this.rate = rate;
    this.submit = submit;
  }

  push(frame: Float32Array) {
    if (!this.enabled) return;
    this.frames.push(frame);
    this.count += frame.length;
    const limit = this.rate * (this.speaking ? 45 : 0.6);
    while (this.count > limit && this.frames.length > 1) {
      this.count -= this.frames.shift()!.length;
    }
  }

  start() {
    if (this.enabled) this.speaking = true;
  }

  finish(confirmed: boolean) {
    const keep = this.enabled && this.speaking && confirmed && this.count > 0;
    const frames = this.frames;
    this.frames = [];
    this.count = 0;
    this.speaking = false;
    if (keep) this.submit(frames);
  }

  setMuted(muted: boolean) {
    this.enabled = !muted;
    this.finish(false);
  }
}
