// Measure the finished mono rehearsal, without access to its recipe, the
// synthesizer's internal pitch or a microphone. Times refer to sample offsets.
const rate = 48000;
const windowSize = rate * .050, hop = rate * .022;
const round = x => Math.round(x * 10000) / 10000;

function acoustics(samples) {
  // A gap in *pitch* also occurs during a hiss or a breath. Count only quiet
  // stretches between audible sounds, using 10 ms blocks below .003 RMS.
  const block = rate / 100;
  let power = 0, difference = 0, energy = 0, last, pauseMs = 0;
  for (let i = 0; i < samples.length; i++) {
    const x = samples[i];
    if (!Number.isFinite(x) || Math.abs(x) >= 1) throw Error('Invalid or clipped audio.');
    power += x * x;
    if (i) difference += (x - samples[i - 1]) ** 2;
    energy += x * x;
    if ((i + 1) % block) continue;
    if (energy >= block * .003 ** 2) {
      if (last !== undefined) pauseMs = Math.max(pauseMs, 10 * ((i - last) / block - 1));
      last = i;
    }
    energy = 0;
  }
  if (!power || last === undefined) throw Error('Rehearsal is too quiet.');
  // High frequencies have larger sample-to-sample changes. Normalize by
  // signal power so turning up the gain alone cannot increase brightness.
  return {pauseMs: pauseMs >= 120 ? pauseMs : 0,
          brightness: round(Math.sqrt(difference / (4 * power)))};
}

export function listen(samples, {measurePitch, phrasingListener}) {
  if (!(samples instanceof Float32Array) || samples.length < rate / 5 || samples.length > 5 * rate)
    throw Error('Expected 0.2 to 5 seconds of mono speech at 48 kHz.');
  const features = acoustics(samples);
  const listener = phrasingListener(), pitches = [], frames = [];
  for (let end = windowSize; end <= samples.length; end += hop) {
    const point = measurePitch(samples.subarray(end - windowSize, end), rate);
    if (!point) {
      frames.push(null);
      continue;
    }
    const {pitch} = point;
    if (!Number.isFinite(pitch) || pitch < 35 || pitch > 85) throw Error('Invalid pitch.');
    const hz = 440 * 2 ** ((pitch - 69) / 12);
    frames.push(Math.round(hz * 10) / 10);
    pitches.push(hz);
    listener.observe({pitch, time: end / rate});
  }
  const voiced = pitches.length / frames.length;
  const summary = listener.take(samples.length / rate);
  if (pitches.length < 8 || voiced < .18 || !summary ||
      !Number.isInteger(summary.range) || summary.range < 0 || summary.range > 50 ||
      !Number.isInteger(summary.finalChange) || Math.abs(summary.finalChange) > 12)
    throw Error('No reliable pitch contour.');

  pitches.sort((a, b) => a - b);
  const mid = Math.floor(pitches.length / 2);
  const median = (pitches[mid] + pitches[Math.floor((pitches.length - 1) / 2)]) / 2;
  const bins = Math.min(frames.length, 128);
  const contour = Array.from({length: bins}, (_, i) => frames[Math.floor((i + .5) * frames.length / bins)]);
  return {measurement: {
    durationMs: Math.round(samples.length * 1000 / rate), medianHz: Math.round(median * 10) / 10,
    range: summary.range, finalChange: summary.finalChange, voiced: round(voiced), ...features
  }, contour};
}
