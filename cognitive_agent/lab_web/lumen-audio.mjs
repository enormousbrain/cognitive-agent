// The local host optionally mounts an operator-owned Organism checkout. Nothing
// is fetched from a CDN and no microphone is opened as a side effect of setup.
const moduleURL = name => '/organism/' + name + '.mjs';
const packError = 'On-device English recognition is unavailable. Type instead or explicitly allow browser recognition.';
const aborted = () => new DOMException('Audio stopped', 'AbortError');
const clean = text => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const stopWords = /^(?:stop|pause|cancel|hold on|wait|stop talking|be quiet)$/;
const intentions = {
  warm: 'affection', curious: 'curiosity', cautious: 'confusion', excited: 'excitement', neutral: 'neutral'
};

async function attachInstrument(env, ctx, api, physical, captureVoice, current) {
  let physicalModel;
  if (physical) {
    try {
      const {loadChimera} = await api.load('load-chimera');
      physicalModel = await loadChimera();
      await ctx.audioWorklet.addModule(moduleURL('physical-worklet'));
    } catch {
      physicalModel = null; // The reference processor also works without the optional WASM build.
    }
  }
  if (!physicalModel) await ctx.audioWorklet.addModule(moduleURL('worklet'));
  if (!current()) throw aborted();
  const processor = physicalModel ? 'organism-physical' : 'organism';
  const node = new env.AudioWorkletNode(ctx, processor, {
    numberOfInputs: 0, outputChannelCount: [1],
    processorOptions: physicalModel ? {module: physicalModel.module} : {}
  });
  const output = ctx.createGain();
  const level = .6;
  output.gain.value = level;
  node.connect(output);
  output.connect(ctx.destination);
  const planner = physicalModel?.planner;
  const synth = api.voice.conversationVoice({
    ctx, planner, current,
    captureVoice: () => api.project.presetVoice(captureVoice(), {engine: planner ? 'physical' : 'reference'}),
    setLevel: value => output.gain.setTargetAtTime(level * value, ctx.currentTime, .012),
    send(command) {
      if (planner && command.type === 'params') {
        command = {...command, posture: planner.posture(command.vowel, 'male')};
      }
      node.port.postMessage(command);
    }
  });
  node.port.onmessage = event => synth.onSpeech(event.data);
  return {synth, output, renderer: planner ? 'Chimera' : 'Reference', dictionary: !!physicalModel?.dictionary};
}

async function localVoice(env) {
  const synth = env.speechSynthesis;
  if (!synth || !env.SpeechSynthesisUtterance) throw Error('Speech playback is unavailable. You can still use text.');
  if (!synth.getVoices().length) {
    await new Promise(resolve => {
      const ready = () => {
        clearTimeout(timer);
        synth.removeEventListener('voiceschanged', ready);
        resolve();
      };
      const timer = setTimeout(ready, 1200);
      synth.addEventListener('voiceschanged', ready);
    });
  }
  const voice = synth.getVoices().find(v => v.localService && /^en\b/i.test(v.lang));
  if (!voice) throw Error('No local English voice available. Use text or connect Organism.');
  return voice;
}

// Browser-only fallback. Never retry a local-only request in service mode.
async function nativeMic(env, browser, hooks) {
  const types = [env.SpeechRecognition, env.webkitSpeechRecognition].filter(Boolean);
  const Reader = browser ? types[0] : types.find(t => t.available && 'processLocally' in t.prototype);
  if (!Reader) throw Error(browser ? 'This browser does not support voice input.' : packError);
  if (!browser) {
    const available = await Reader.available({langs: ['en-US'], processLocally: true});
    if (available !== 'available') throw Error(packError);
  }
  if (hooks.signal.aborted) return;
  const input = new Reader();
  input.lang = 'en-US';
  input.continuous = input.interimResults = true;
  if (!browser) {
    input.processLocally = true;
    if (!input.processLocally) throw Error(packError);
  }
  let committed = 0;
  let retry, startup, started;
  hooks.signal.addEventListener('abort', () => {
    clearTimeout(retry);
    clearTimeout(startup);
    input.onend = input.onresult = input.onstart = input.onerror = input.onspeechstart = null;
    input.abort();
  });
  function listen() {
    if (hooks.signal.aborted) return;
    committed = 0;
    started = performance.now();
    startup = setTimeout(() => hooks.onError('Speech recognition took too long to start.'), 30000);
    try { input.start(); } catch { hooks.onError('Could not start speech recognition.'); }
  }
  input.onstart = () => { clearTimeout(startup); hooks.onReady(); };
  input.onspeechstart = hooks.onSpeech;
  input.onerror = event => {
    if (event.error !== 'no-speech') hooks.onError('Speech recognition failed (' + event.error + ').');
  };
  input.onend = () => {
    clearTimeout(startup);
    if (hooks.signal.aborted) return;
    if (performance.now() - started < 1000) hooks.onError('Speech recognition stopped. Check microphone access.');
    else retry = setTimeout(listen, 250);
  };
  input.onresult = ({results}) => {
    const batch = Array.from(results).slice(committed);
    const finals = batch.filter(r => r.isFinal);
    committed += finals.length;
    const text = parts => parts.map(r => r[0].transcript).join(' ').trim();
    if (finals.length) hooks.onTranscript(text(finals), true);
    if (batch.length > finals.length) hooks.onTranscript(text(batch.slice(finals.length)), false);
  };
  listen();
}

export function createAudio({onDraft, onTurn, onInterrupt, onError, onMic, onActivity, onStopCommand}, {
  env = globalThis, load = name => import(moduleURL(name))
} = {}) {
  let api, physical, context, setup, player, preset, speed, browserVoice;
  let observation, preferences;
  let mic, speaking, duckTimer, lastSpoken = '', echoUntil = 0;

  async function init(useOrganism, physicalAvailable) {
    if (!useOrganism) {
      env.speechSynthesis?.getVoices(); // Start loading the voice inventory without playing anything.
      return {engine: 'Browser', voices: ['Browser']};
    }
    const [input, policy, voice, project, dsp] = await Promise.all(
      ['conversation-mic', 'conversation-policy', 'conversation-voice', 'project', 'dsp'].map(load)
    );
    api = {input, policy, voice, project, load};
    physical = physicalAvailable;
    return {engine: 'Organism', voices: Object.keys(dsp.presets)};
  }

  function audioContext() {
    if (!context || context.state === 'closed') {
      const Context = env.AudioContext || env.webkitAudioContext;
      if (!Context) throw Error('Web Audio is unavailable.');
      context = new Context();
    }
    return context;
  }

  function stopObservation() {
    observation?.tap?.close();
    observation = null;
  }

  function observeOutput(ctx, {renderer, output}) {
    if (!observation || observation.ctx === ctx) return;
    observation?.tap?.close();
    const slot = observation = {ctx, renderer};
    // Don't hold up playback while the optional worklet and worker load.
    import('./voice-tap.mjs').then(async ({createVoiceTap}) => {
      if (slot !== observation) return;
      const tap = await createVoiceTap(env, ctx, output);
      if (slot === observation) slot.tap = tap;
      else tap?.close();
    }).catch(() => {}); // Playback still works without acoustic observations.
  }

  async function prepare(voiceName, rate, {observe, ending, expression} = {}) {
    if (observe === true && api && env.Worker) observation ??= {};
    else stopObservation();
    preferences = undefined;
    if (['rising', 'falling'].includes(ending)) preferences = {ending};
    if (['calmer', 'livelier'].includes(expression)) preferences = {...preferences, expression};
    speed = Number.isFinite(rate) ? Math.min(1.75, Math.max(.75, rate)) : 1;
    if (!api) {
      browserVoice = await localVoice(env);
      return;
    }
    preset = voiceName || 'Velvet';
    const ctx = audioContext();
    const current = () => ctx === context;
    if (!setup) setup = attachInstrument(env, ctx, api, physical, () => preset, current);
    try {
      const [ready] = await Promise.all([setup, ctx.resume()]);
      if (!current()) throw aborted();
      if (ctx.state !== 'running') throw Error('Resume audio before speaking.');
      player = ready.synth;
      observeOutput(ctx, ready);
      return {renderer: ready.renderer, dictionary: ready.dictionary};
    } catch (error) {
      if (current()) setup = null;
      throw error;
    }
  }

  // One phrase at a time. A cancellation samples the audio clock synchronously
  // so unplayed words never enter the conversation history.
  function speak(phrase, delivery, signal, onProgress, browserPitch = 1) {
    stop();
    return new Promise((resolve, reject) => {
      if (signal.aborted) return reject(aborted());
      let prefix = '', score, utterance, poll, timeout;
      const cancel = () => finish(aborted());
      const turn = speaking = {cancel, text: clean(phrase)};
      const update = heard => {
        if (turn === speaking && heard.length > prefix.length) {
          prefix = heard;
          onProgress(heard);
        }
      };
      const sample = () => {
        const progress = api.voice.speechProgress(context, score);
        const count = score.words.filter(word => word.end <= progress.elapsed).length;
        if (count) update(phrase.trim().split(/\s+/).slice(0, count).join(' '));
        return progress;
      };
      function finish(error) {
        if (turn !== speaking) return;
        if (error && score) sample();
        if (!error) update(phrase);
        speaking = null;
        clearInterval(poll);
        clearTimeout(timeout);
        clearTimeout(duckTimer);
        signal.removeEventListener('abort', cancel);
        lastSpoken = clean(prefix);
        turn.endedAt = performance.now();
        echoUntil = turn.endedAt + 500;
        if (score) player.stop(!!error);
        if (utterance && error) env.speechSynthesis.cancel();
        if (error) {
          turn.tap?.discard();
          reject(error);
        } else if (score && turn.tap) {
          resolve(turn.tap.finish(score).then(measurement =>
            measurement && !signal.aborted && turn.tap === observation?.tap
              ? {measurement, renderer:turn.renderer} : undefined));
        } else resolve();
      }
      signal.addEventListener('abort', cancel, {once: true});
      timeout = setTimeout(() => finish(Error('Speech playback timed out.')), 90000);
      try {
        if (api) {
          turn.tap = observation?.tap;
          turn.renderer = observation?.renderer;
          turn.tap?.start();
          score = player.play(phrase, intentions[delivery] || 'neutral', speed, preferences, 'conversational');
          if (score.duration > 5) turn.tap?.discard();
          poll = setInterval(() => {
            const progress = sample();
            if (progress.stalled) finish(Error('Organism playback stalled.'));
            else if (progress.complete) finish();
          }, 30);
        } else {
          if (!browserVoice) throw Error('Enable a local voice before playback.');
          utterance = new env.SpeechSynthesisUtterance(phrase);
          utterance.voice = browserVoice;
          utterance.rate = speed;
          const pitch = ({curious: 1.1, excited: 1.2, warm: .95, cautious: .9})[delivery] || 1;
          utterance.pitch = Math.max(.1, Math.min(2, browserPitch * pitch));
          // Boundary points are starts. The previous word is the last safe one.
          utterance.onboundary = e => {
            if (Number.isInteger(e.charIndex) && e.charIndex > 0 && e.charIndex < phrase.length) {
              update(phrase.slice(0, e.charIndex).trimEnd());
            }
          };
          utterance.onend = () => finish();
          utterance.onerror = () => finish(Error('The browser could not play this voice.'));
          env.speechSynthesis.speak(utterance);
        }
      } catch (error) { finish(error); }
    });
  }

  function stop() {
    speaking?.cancel();
    observation?.tap?.discard(); // The audio may have ended while analysis is still pending.
  }

  function duck() {
    if (!speaking || !player) return;
    speaking.tap?.discard();
    player.duck(true);
    clearTimeout(duckTimer);
    duckTimer = setTimeout(() => player?.duck(false), 350);
  }

  function stopMic() {
    if (!mic) return;
    const controller = mic;
    mic = null;
    controller.abort();
    clearTimeout(duckTimer);
    player?.duck(false);
    onDraft('');
    onMic(false);
  }

  async function startMic(allowBrowser, meter = null) {
    stopMic();
    const controller = mic = new AbortController();
    const {signal} = controller;
    const browser = allowBrowser === true;
    let began = 0, overlap = null, yielded = false, nextMeterNotice = 0;
    let measurePitch, sensing = false;
    if (meter) signal.addEventListener('abort', meter.reset, {once:true});
    function endInput() {
      sensing = false;
      meter?.reset();
      began = 0;
      overlap = null;
      yielded = false;
      onDraft('');
    }
    function fail(message) {
      if (signal.aborted) return;
      stopMic();
      onError(message);
    }
    function hear(text, final) {
      if (signal.aborted) return;
      const words = clean(text);
      if (!words) { endInput(); return; }
      const isStop = stopWords.test(words);
      const now = performance.now();
      const echo = [speaking?.text, now < echoUntil && lastSpoken];
      // Single words are often answers to a choice Lumen just offered.
      const matches = line => line === words ||
        (line && words.includes(' ') && (' ' + line + ' ').includes(' ' + words + ' '));
      if (!isStop && echo.some(matches)) {
        if (final) endInput();
        return;
      }
      // ASR can finalize in the gap between phrases. Count time spent talking
      // over playback, excluding recognition latency after the phrase ended.
      overlap = speaking || overlap;
      const overlapMs = began && overlap ? (overlap.endedAt ?? now) - began : 0;
      const decision = api ? api.policy.decide({text, final, speaking: !!overlap, overlapMs})
        : !overlap ? 'answer' : /^(yes|yeah|okay|mm+h?m+|right|uh huh)$/.test(words) ? 'continue'
        : final || isStop || words.includes(' ') || /^(?:actually|no|sorry)$/.test(words) ? 'yield' : 'duck';
      if (!isStop && decision === 'continue') {
        player?.duck(false);
        if (final) endInput();
        return;
      }
      if (decision === 'duck') duck();
      if (!yielded && (decision === 'yield' || isStop)) {
        yielded = true;
        onInterrupt(!isStop);
        stop();
      }
      if (!final) { onDraft(text); return; }
      const cue = sensing && !isStop && !overlap && now >= echoUntil ? meter.take(now) : null;
      endInput();
      // A final stop command also withdraws permission for future initiatives.
      // An interim "stop" might become a longer sentence.
      if (isStop) onStopCommand?.();
      else onTurn(text.trim(), cue);
    }
    const hooks = {
      signal, onTranscript: hear, onError: fail, onStatus() {},
      onReady: () => { if (!signal.aborted) onMic(true); },
      onSpeech: () => {
        if (signal.aborted) return;
        began = performance.now();
        overlap = speaking;
        meter?.reset();
        sensing = !!meter && !overlap && began >= echoUntil;
        yielded = false;
        if (speaking) duck();
        else onActivity?.();
      },
      onLevel: (level, samples, rate) => {
        if (signal.aborted) return;
        const now = performance.now();
        if (sensing) {
          if (speaking || now < echoUntil) {
            sensing = false;
            meter.reset();
          } else if (samples instanceof Float32Array && Number.isFinite(rate) && rate > 0) {
            const point = level >= .008 && measurePitch(samples, rate);
            meter.read(now, level, point?.pitch);
          }
        }
        if (!(level > .025)) return;
        if (speaking) return duck();
        // Only guard silence. Ignore the speaker tail and coalesce frequent
        // meter readings, while still reporting sustained speech before ASR.
        if (now < echoUntil || now < nextMeterNotice) return;
        nextMeterNotice = now + 250;
        onActivity?.();
      }
    };
    try {
      if (api) {
        const ctx = audioContext();
        if (meter) {
          if (ctx.state === 'suspended') await ctx.resume();
          const analysis = await api.load('melody').catch(() => null);
          if (signal.aborted) return;
          measurePitch = analysis?.measurePitch;
          if (typeof measurePitch !== 'function')
            return fail('Pitch analysis unavailable. Turn off voice attunement to use the mic.');
        }
        const release = await api.input.startMic({...hooks, ctx, withPitch:!!meter, mode: browser ? 'browser' : 'local'});
        if (signal.aborted) release?.();
        else if (release) signal.addEventListener('abort', release, {once: true});
      } else await nativeMic(env, browser, hooks);
    } catch (error) {
      fail(api?.input.LocalUnavailable && error instanceof api.input.LocalUnavailable ? packError : error.message);
    }
  }

  function close() {
    stopMic();
    stop();
    stopObservation();
    lastSpoken = '';
    echoUntil = 0;
    context?.close().catch(() => {});
    setup = player = context = browserVoice = null;
  }

  return {init, prepare, speak, stop, stopObservation, startMic, stopMic, close};
}
