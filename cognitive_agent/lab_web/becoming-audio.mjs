// Audition the selected journal frame only. There is no input device, event
// writer or feedback channel here. Listening again cannot teach either entity.
import {createAudio} from './lumen-audio.mjs';

// One local browser voice can approximate pitch and speed, but not timbre.
const localPitch = {Velvet: 1, Giant: .78, Moth: 1.22};
const localLabel = 'Local speech (approximate)';
const styles = ['neutral', 'curious', 'warm', 'cautious', 'excited'];

function valid(clip) {
  return clip && typeof clip.preset === 'string' && Object.hasOwn(localPitch, clip.preset)
    && styles.includes(clip.delivery)
    && Number.isFinite(clip.rate) && clip.rate >= .75 && clip.rate <= 1.75
    && typeof clip.label === 'string' && typeof clip.text === 'string' && clip.text.trim();
}

async function timed(promise) {
  let timer;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => reject(Error('Voice preparation timed out.')), 15000);
  });
  try { return await Promise.race([promise, deadline]); }
  finally { clearTimeout(timer); }
}

export function createAudition({onState}, options) {
  let device, active;

  function cancel() {
    active?.abort();
    active = null;
  }

  function stop() {
    if (!active) return;
    cancel();
    onState({phase: 'idle', message: 'Playback stopped.'});
  }

  function dispose() {
    cancel();
    device?.audio.close();
    device = null;
  }

  function useLocal() {
    device?.audio.close();
    // A new adapter ensures no stale Organism player can capture the fallback.
    device = {audio: createAudio({}, options), local: true, ready: true};
  }

  // Preload modules without creating or resuming an AudioContext. The first
  // prepare() must run in the original play gesture, especially on mobile.
  async function init(metadata) {
    dispose();
    if (metadata?.organism === true) {
      const source = device = {audio: createAudio({}, options)};
      onState({phase: 'loading', message: 'Loading voice presets…'});
      let available;
      try {
        const {voices} = await timed(source.audio.init(true, metadata.physical === true));
        available = Object.keys(localPitch).every(name => voices.includes(name));
      } catch { available = false; }
      if (device !== source) return;
      if (available) source.ready = true;
      else useLocal();
    } else useLocal();
    onState({phase: 'idle', message: device.local ? localLabel : 'Organism voices ready.'});
  }

  async function play(clips) {
    cancel();
    if (!device?.ready || !Array.isArray(clips) || !clips.length || !clips.every(valid)) {
      onState({phase: 'error', message: 'This voice preview is unavailable.'});
      return;
    }

    const run = active = new AbortController();
    const {signal} = run;
    const stopped = new Promise(resolve => signal.addEventListener('abort', resolve, {once: true}));
    let renderer;
    try {
      for (const [index, clip] of clips.entries()) {
        if (signal.aborted) return;
        const {label, preset, rate, text, delivery} = clip;
        onState({phase: 'loading', index, message: 'Preparing ' + label + '…'});
        if (signal.aborted) return;
        const prepare = () => timed(Promise.race([device.audio.prepare(preset, rate), stopped]));
        let info;
        try {
          info = await prepare();
        } catch (error) {
          if (signal.aborted || device.local) throw error;
          // Worklet support can fail even when the module inventory loaded.
          useLocal();
          info = await prepare();
        }
        if (signal.aborted) return;
        renderer = device.local ? localLabel : info.renderer;
        onState({phase: 'playing', index, message: label + ' · ' + renderer});
        if (signal.aborted) return;
        await device.audio.speak(text, delivery, signal, () => {}, localPitch[preset]);
      }
      if (signal.aborted) return;
      active = null;
      onState({phase: 'idle', message: 'Preview complete · ' + renderer});
    } catch {
      if (signal.aborted) return;
      active = null;
      onState({phase: 'error', message: device.local
        ? 'No local English speech available. Connect Organism to hear the voices.'
        : 'Playback failed. Check device audio and try again.'});
    }
  }

  return {init, play, stop, dispose};
}
