// Only the post-gain mono signal and sample rate enter this module. Return
// acoustic features and let the worker release the audio and pitch contour.
import {listen} from './rehearsal-ear.mjs';

export function measureVoice(samples, rate, ear) {
  if (!(samples instanceof Float32Array) || !(rate >= 8000 && rate <= 192000) ||
      samples.length < rate * .2 || samples.length > rate * 5) return;
  if (rate !== 48000) {
    // Check before interpolation too. A clipped frame may disappear between
    // resampled points. Common phone hardware runs at 44.1 kHz.
    if (samples.some(x => !Number.isFinite(x) || Math.abs(x) >= 1)) return;
    const converted = new Float32Array(Math.round(samples.length * 48000 / rate));
    for (let i = 0; i < converted.length; i++) {
      const at = i * rate / 48000, j = Math.floor(at);
      const a = samples[j], b = samples[j + 1] ?? a;
      converted[i] = a + (b - a) * (at - j);
    }
    samples = converted;
  }
  return listen(samples, ear).measurement;
}

if (typeof self !== 'undefined' && typeof document === 'undefined') {
  let ear;
  Promise.all([import('/organism/melody.mjs'), import('/organism/listening.mjs')])
    .then(([{measurePitch}, {phrasingListener}]) => { ear = {measurePitch, phrasingListener}; })
    .catch(() => self.postMessage({unavailable:true}));
  self.onmessage = ({data: {id, samples, rate}}) => {
    let measurement;
    try {
      if (ear) measurement = measureVoice(samples, rate, ear);
    } catch { /* No reliable evidence for this phrase. */ }
    self.postMessage({id, measurement});
  };
}
