// Batch render quanta so the main thread receives ~20 ms of mono PCM per message.
class DuplexCapture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.frame = new Float32Array(1024)
    this.offset = 0
  }
  process(inputs) {
    const samples = inputs[0]?.[0]
    if (samples) for (const sample of samples) {
      this.frame[this.offset++] = sample
      if (this.offset === this.frame.length) {
        this.port.postMessage(this.frame, [this.frame.buffer])
        this.frame = new Float32Array(1024)
        this.offset = 0
      }
    }
    return true
  }
}
registerProcessor("duplex-capture", DuplexCapture)
