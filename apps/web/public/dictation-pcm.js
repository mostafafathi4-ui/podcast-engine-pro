// Capture s16le mono at 16 kHz. MediaRecorder containers are not raw PCM.
class DictationPCM extends AudioWorkletProcessor {
  constructor() {
    super()
    this.buffer = new Int16Array(1600)
    this.used = 0
    this.closed = false
    this.port.onmessage = () => {
      this.closed = true
      if (this.used) {
        const bytes = new ArrayBuffer(this.used * 2)
        const view = new DataView(bytes)
        for (let at = 0; at < this.used; at++) view.setInt16(at * 2, this.buffer[at], true)
        this.port.postMessage(bytes, [bytes])
      }
      this.port.postMessage('closed')
    }
  }
  process(inputs) {
    if (this.closed) return false
    const channels = inputs[0]
    if (!channels?.length) return true
    for (let i = 0; i < channels[0].length; i++) {
      let value = 0
      for (const channel of channels) value += channel[i] / channels.length
      value = Math.max(-1, Math.min(1, value))
      this.buffer[this.used++] = Math.round(value * (value < 0 ? 32768 : 32767))
      if (this.used === this.buffer.length) {
        // Explicit little endian, independent of the machine's byte order.
        const bytes = new ArrayBuffer(this.used * 2)
        const view = new DataView(bytes)
        for (let at = 0; at < this.used; at++) view.setInt16(at * 2, this.buffer[at], true)
        this.port.postMessage(bytes, [bytes])
        this.used = 0
      }
    }
    return true
  }
}
registerProcessor('dictation-pcm', DictationPCM)
