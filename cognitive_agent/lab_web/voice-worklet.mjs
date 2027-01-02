// A silent side branch of the speaker gain. The destination still receives
// the original output directly. No pitch estimation runs on the audio thread.
class VoiceTap extends AudioWorkletProcessor {
  constructor() {
    super();
    this.port.onmessage = ({data}) => {
      const {type, id, start, end} = data;
      if (type === 'arm') {
        this.id = id;
        this.buffer = data.buffer;
        this.first = null;
        this.used = 0;
      } else if (type === 'close') {
        this.buffer = null;
        this.closed = true;
      } else if (id === this.id) {
        const buffer = this.buffer;
        this.buffer = null;
        if (type !== 'finish') return;
        // Markers can fall inside a render block. Never pad a lost beginning
        // or include the tail of a previous phrase.
        const a = start - this.first, b = end - this.first;
        const samples = buffer && a >= 0 && a < b && b <= this.used
          ? buffer.subarray(a, b) : undefined;
        this.port.postMessage({id, samples}, samples ? [samples.buffer] : []);
      }
    };
  }

  process(inputs) {
    if (this.buffer) {
      const block = inputs[0]?.[0];
      this.first ??= currentFrame;
      if (!block || currentFrame !== this.first + this.used ||
          this.used + block.length > this.buffer.length) {
        this.buffer = null;
      } else {
        this.buffer.set(block, this.used);
        this.used += block.length;
      }
    }
    return !this.closed;
  }
}

registerProcessor('lumen-voice-tap', VoiceTap);
