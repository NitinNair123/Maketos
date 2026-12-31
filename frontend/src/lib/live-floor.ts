/**
 * A1 playback priority. Leave capture and the remote stream running.
 * A sustained local utterance takes the floor even when network VAD is late.
 * Short blips never take the floor. No PCM is retained.
 */
export class LiveFloor {
  private level = 0.003;
  private talk = 0;
  private quiet = 0;
  private held = false;
  private readonly hz: number;
  private readonly hold: (muted: boolean) => void;

  constructor(hz: number, hold: (muted: boolean) => void) {
    this.hz = hz;
    this.hold = hold;
  }

  push(frame: Float32Array) {
    const ms = frame.length * 1000 / this.hz;
    let energy = 0;
    for (const sample of frame) energy += sample * sample;
    const rms = Math.sqrt(energy / frame.length);
    if (rms > Math.max(.015, this.level * 3.5)) {
      this.talk += ms;
      this.quiet = 0;
      if (!this.held && this.talk >= 155) {
        this.held = true;
        this.hold(true);
      }
    } else {
      this.level += 0.04 * (rms - this.level);
      this.quiet += ms;
      if (this.quiet >= 105) this.talk = 0;
      if (this.held && this.quiet >= 265) this.reset();
    }
  }

  reset() {
    this.talk = this.quiet = 0;
    if (this.held) this.hold(false);
    this.held = false;
  }
}
