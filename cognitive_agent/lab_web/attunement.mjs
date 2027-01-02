// Keep only a rolling set of pitch and quiet readings inside one recognized
// utterance. The borrowed audio buffer never leaves the microphone callback.
const unit = n => Math.max(0, Math.min(1, n));

export function utteranceMeter() {
  const points = [];
  const reset = () => { points.length = 0; };

  function read(time, level, pitch) {
    if (!Number.isFinite(time) || !Number.isFinite(level) || level < 0 || level >= 1) return reset();
    const previous = points.at(-1);
    if (previous && (time <= previous.time || time - previous.time > 120)) reset();
    const quiet = level < .008;
    const voiced = !quiet && Number.isFinite(pitch) && pitch >= 35 && pitch <= 85;
    points.push({time, quiet, pitch: voiced ? pitch : null});
    while (points.length > 360 || time - points[0].time > 8000) points.shift();
  }

  function take(now) {
    const frames = points.splice(0);
    const voiced = frames.filter(p => p.pitch !== null);
    if (voiced.length < 10 || !Number.isFinite(now)) return null;
    const first = voiced[0].time, last = voiced.at(-1).time;
    if (now < last || now - last > 1200 || last - first < 180) return null;

    let gap = 0, longest = 0, audible = 0;
    for (const point of frames) {
      if (point.time < first || point.time > last) continue;
      if (point.quiet) gap ||= point.time;
      else {
        audible++;
        if (gap) longest = Math.max(longest, point.time - gap);
        gap = 0;
      }
    }
    if (voiced.length < .35 * audible) return null;
    // Trim isolated pitch errors. Relative movement makes transposition
    // irrelevant. Leading and trailing silence never count as a pause.
    const pitches = voiced.map(p => p.pitch).sort((a,b) => a - b);
    const trim = Math.floor(pitches.length / 10);
    const span = pitches.at(-1 - trim) - pitches[trim];
    const movement = unit((span - 2) / 6);
    const pause = unit((longest - 160) / 400);
    return movement || pause ? {movement, pause} : null;
  }
  return {read, reset, take};
}

// Project only the current reply. Preserve protected caution, goals and the
// server's underlying view so the UI can return to it after playback.
export function attune(view, cue) {
  if (!cue || ![cue.movement, cue.pause].every(n => Number.isFinite(n) && n >= 0 && n <= 1))
    return view;
  const lift = cue.movement * (1 - cue.pause);
  const signals = {...view.signals,
    excitement:unit(view.signals.excitement + .12 * (lift - cue.pause)),
    curiosity:unit(view.signals.curiosity + .06 * lift + .03 * cue.pause)};
  let delivery = view.delivery;
  if (delivery !== 'cautious') {
    if (cue.pause >= .4) delivery = 'warm';
    else if (lift >= .4) delivery = signals.excitement > .45 || delivery === 'excited' ? 'excited' : 'curious';
  }
  return {...view, signals, delivery};
}

// Synthetic readings go through the same gates as microphone readings.
export function example(kind) {
  const meter = utteranceMeter();
  for (let i = 0; i < 48; i++) {
    const quiet = kind === 'pauses' && i >= 10 && i < 36;
    meter.read(i * 22, quiet ? 0 : .05, kind === 'pitch' && i >= 24 ? 66 : 58);
  }
  return meter.take(48 * 22);
}
