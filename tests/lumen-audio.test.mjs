// node --test tests/lumen-audio.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createAudio} from '../cognitive_agent/lab_web/lumen-audio.mjs';

function fixture(load) {
  const log = {mic: [], draft: [], errors: [], turns: [], interrupts: 0, stops: 0, activity: 0, progress: [], nodes: []};
  class Recognition {
    constructor() { log.reader = this; }
    start() { this.onstart(); }
    abort() { log.aborted = true; }
    emit(...segments) {
      this.onresult({results: segments.map(([transcript, isFinal]) => ({0: {transcript}, isFinal}))});
    }
  }
  class AudioContext {
    state = 'running';
    currentTime = 0;
    sampleRate = 48000;
    audioWorklet = {addModule: path => { log.module = path; }};
    constructor() { log.ctx = this; }
    createGain() {
      return {gain: {setTargetAtTime: value => { log.gain = value; }}, connect() {}};
    }
    async resume() {}
    async close() { log.closed = true; }
  }
  class AudioWorkletNode {
    port = {};
    constructor(ctx, name) { log.nodes.push(name); log.node = this; }
    connect() {}
  }
  const env = {
    AudioContext, AudioWorkletNode, SpeechRecognition: Recognition,
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    speechSynthesis: {
      getVoices: () => [{lang: 'en-US', localService: false}, {lang: 'en-US', localService: true}],
      speak(utterance) { log.speech = utterance; },
      cancel() { log.cancelled = true; }
    }
  };
  const audio = createAudio({
    onDraft: text => log.draft.push(text),
    onTurn: text => log.turns.push(text),
    onMic: active => log.mic.push(active),
    onActivity: () => log.activity++,
    onInterrupt: () => log.interrupts++,
    onStopCommand: () => log.stops++,
    onError: text => log.errors.push(text)
  }, {env, load});
  const speak = (signal = new AbortController().signal) =>
    audio.speak('One two three', 'curious', signal, words => log.progress.push(words));
  return {audio, env, log, speak};
}

test('no capture during setup and no automatic fallback to browser recognition or remote voices', async () => {
  const {audio, env, log} = fixture();
  await audio.init(false);
  await audio.prepare('Browser', 1);
  assert.equal(log.reader, undefined);
  await audio.startMic(false);
  assert.equal(log.reader, undefined);
  assert.match(log.errors[0], /on-device/i);
  assert.deepEqual(log.mic, [false]);
  env.speechSynthesis.getVoices = () => [{lang: 'en-GB', localService: false}];
  await assert.rejects(audio.prepare('Browser', 1), /local English/);
  audio.close();
});

test('barge-in cuts at the latest word boundary and final recognition is committed only once', async () => {
  const {audio, log, speak} = fixture();
  await audio.init(false);
  await audio.startMic(true);
  await audio.prepare('Browser', 1);
  const speaking = speak();
  assert.ok(log.speech.voice.localService);
  log.speech.onboundary({charIndex: 4});
  log.reader.emit(['one two', false]); // Echo.
  log.reader.emit(['yeah', true]);
  assert.equal(log.interrupts, 0);
  log.reader.emit(['yeah', true], ['actually I', false]);
  assert.deepEqual(log.progress, ['One']);
  await assert.rejects(speaking, {name: 'AbortError'});
  assert.equal(log.interrupts, 1);
  assert.equal(log.cancelled, true);
  log.speech.onend(); // A late cancellation event cannot complete the old phrase.
  assert.deepEqual(log.progress, ['One']);
  const results = [['yeah', true], ['actually I meant the garden', true]];
  log.reader.emit(...results);
  log.reader.emit(...results);
  assert.deepEqual(log.turns, ['actually I meant the garden']);
  const late = log.reader.onresult;
  audio.stopMic();
  late({results: [null, null, {0: {transcript: 'stale'}, isFinal: true}]});
  assert.deepEqual(log.turns, ['actually I meant the garden']);
  assert.deepEqual(log.mic, [true, false]);
  assert.ok(log.aborted);
  audio.close();
});

test('stop is a playback command, not a forwarded transcript, and abort cannot add unsaid text', async () => {
  const {audio, log, speak} = fixture();
  await audio.prepare('Browser', 1.25);
  await audio.startMic(true);
  const first = speak();
  log.reader.emit(['stop', false]);
  assert.equal(log.stops, 0);
  log.reader.emit(['stop', true]);
  assert.equal(log.stops, 1);
  await assert.rejects(first, {name: 'AbortError'});
  assert.equal(log.interrupts, 1);
  assert.deepEqual(log.turns, []);
  const controller = new AbortController();
  const next = speak(controller.signal);
  controller.abort();
  await assert.rejects(next, {name: 'AbortError'});
  assert.deepEqual(log.progress, []);
  const last = speak();
  log.speech.onend();
  await last;
  assert.deepEqual(log.progress, ['One two three']);
  audio.close();
});

test('confirmed quiet commands withdraw initiative permission even between utterances', async () => {
  for (const text of ['Be quiet.', 'Stop talking!', 'hold on', 'wait', 'cancel', 'pause']) {
    const {audio, log} = fixture();
    await audio.startMic(true);
    log.reader.emit([text, true]);
    assert.equal(log.stops, 1);
    assert.deepEqual(log.turns, []);
    audio.close();
  }
});

test('cancelled permission checks cannot activate a stopped listener', async () => {
  const {audio, env, log} = fixture();
  env.SpeechRecognition.prototype.processLocally = false;
  env.SpeechRecognition.available = async () => 'available';
  const starting = audio.startMic(false);
  audio.stopMic();
  await starting;
  assert.equal(log.reader, undefined);
  await audio.startMic(false);
  assert.equal(log.reader.processLocally, true);
  log.reader.onerror({error: 'not-allowed'});
  assert.equal(log.mic.at(-1), false);
  assert.ok(log.errors.length);
  audio.close();
});

test('a single word answering a recent choice is not suppressed as echo', async () => {
  const {audio, log, speak} = fixture();
  await audio.prepare('Browser', 1);
  await audio.startMic(true);
  const options = speak();
  log.speech.onend();
  await options;
  log.reader.emit(['one two three', true]);
  log.reader.emit(['one two three', true], ['two', true]);
  assert.deepEqual(log.turns, ['two']);
  audio.close();
});

test('a delayed backchannel belongs to the phrase it overlapped, not the next turn', async () => {
  const {audio, log, speak} = fixture();
  await audio.prepare('Browser', 1);
  await audio.startMic(true);
  const saying = speak();
  log.reader.onspeechstart();
  log.speech.onend();
  await saying;
  log.reader.emit(['yeah', true]); // ASR result arrives between phrases.
  assert.equal(log.activity, 0);
  assert.deepEqual(log.turns, []);
  assert.equal(log.interrupts, 0);
  log.reader.emit(['yeah', true], ['yeah', true]); // A new answer after playback.
  assert.deepEqual(log.turns, ['yeah']);
  audio.close();
});

test('native speech onset signals activity before any words, without forcing an interruption', async () => {
  const {audio, log} = fixture();
  await audio.startMic(true);
  const onset = log.reader.onspeechstart;
  onset();
  assert.equal(log.activity, 1);
  assert.equal(log.interrupts, 0);
  assert.deepEqual(log.turns, []);
  assert.deepEqual(log.draft, []);
  audio.stopMic();
  onset();
  assert.equal(log.activity, 1);
});

test('Organism flags significant mic activity during setup and leaves playback to duplex policy', async () => {
  let hooks;
  const {audio, log, speak} = fixture(async name => ({
    'conversation-mic': {startMic: options => { hooks = options; }},
    'conversation-voice': {
      conversationVoice: () => ({
        play: () => ({words: []}), stop() {}, duck: value => { log.ducked = value; }
      }),
      speechProgress: () => ({elapsed: 0})
    },
    dsp: {presets: {Velvet: []}}
  })[name]);
  await audio.init(true, false);
  await audio.startMic(false);
  hooks.onLevel(.005);
  assert.equal(log.activity, 0);
  hooks.onLevel(.08);
  hooks.onLevel(.09); // Closely spaced meter readings are a single activity signal.
  assert.equal(log.activity, 1);
  hooks.onSpeech();
  assert.equal(log.activity, 2);
  assert.deepEqual(log.mic, []);
  hooks.onReady();
  await audio.prepare('Velvet', 1);
  const playing = speak();
  hooks.onSpeech();
  hooks.onLevel(.08);
  assert.equal(log.ducked, true);
  assert.equal(log.interrupts, 0);
  assert.equal(log.activity, 2);
  audio.close();
  await assert.rejects(playing, {name: 'AbortError'});
  hooks.onSpeech();
  hooks.onLevel(.08);
  assert.equal(log.activity, 2);
});

test('reset clears the prior session echo filter, even during playback', async () => {
  const {audio, log, speak} = fixture();
  await audio.prepare('Browser', 1);
  const saying = speak();
  log.speech.onboundary({charIndex: 8});
  audio.close();
  await assert.rejects(saying, {name: 'AbortError'});
  await audio.startMic(true);
  log.reader.emit(['one two', true]);
  assert.deepEqual(log.turns, ['one two']);
  audio.close();
});

test('Organism microphone and overlap decisions are delegated to the configured modules', async () => {
  let hooks;
  const {audio, log} = fixture(async name => ({
    'conversation-mic': {startMic: options => { hooks = options; options.onReady(); }},
    'conversation-policy': {decide: ({text}) => text === 'hmm' ? 'continue' : 'answer'},
    dsp: {presets: {Velvet: []}}
  })[name]);
  const info = await audio.init(true, false);
  assert.deepEqual(info, {engine: 'Organism', voices: ['Velvet']});
  await audio.startMic(false);
  assert.equal(hooks.mode, 'local');
  hooks.onTranscript('hmm', true);
  hooks.onTranscript('are you curious', true);
  audio.close();
  assert.ok(hooks.signal.aborted);
  hooks.onTranscript('old', true);
  assert.deepEqual(log.turns, ['are you curious']);
  assert.ok(log.closed);
});

// Optional integration against a checkout supplied at runtime. No private
// modules, generated audio, model credentials or network services in this repo.
test('Organism hears overlap during real reference-worklet rendering', {skip: !process.env.ORGANISM_WEB}, async t => {
  const load = name => import(pathToFileURL(resolve(process.env.ORGANISM_WEB, name + '.mjs')).href);
  const {audio, env, log, speak} = fixture(load);
  const page = new EventTarget();
  // Organism owns its ASR lifetime and looks up browser APIs globally.
  for (const [key, api] of Object.entries({
    SpeechRecognition: env.SpeechRecognition,
    addEventListener: page.addEventListener.bind(page),
    removeEventListener: page.removeEventListener.bind(page)
  })) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key);
    t.after(() => previous ? Object.defineProperty(globalThis, key, previous) : delete globalThis[key]);
    Object.defineProperty(globalThis, key, {value: api, configurable: true});
  }
  await audio.init(true, false);
  await audio.prepare('Velvet', 1.3);
  await audio.startMic(true);
  assert.deepEqual(log.mic, [true]);
  assert.equal(log.module, '/organism/worklet.mjs');

  // Run the actual reference processor against a virtual audio clock, with
  // both halves of the MessagePort in this process.
  const {createReferenceProcessor} = await load('worklet');
  const Processor = createReferenceProcessor(class {
    port = {postMessage: data => log.node.port.onmessage({data})};
  }, log.ctx.sampleRate);
  const processor = new Processor();
  log.node.port.postMessage = data => processor.port.onmessage({data});
  const samples = new Float32Array(128);
  function render(seconds) {
    const until = log.ctx.currentTime + seconds;
    let peak = 0;
    while (log.ctx.currentTime < until) {
      processor.process([], [[samples]]);
      log.ctx.currentTime += samples.length / log.ctx.sampleRate;
      for (const s of samples) peak = Math.max(peak, Math.abs(s));
    }
    assert.ok(peak > 0 && Number.isFinite(peak));
  }
  const playing = speak();
  render(.32);
  log.reader.onspeechstart();
  assert.ok(log.gain < .55);
  log.reader.emit(['yeah', true]);
  assert.equal(log.interrupts, 0);
  log.reader.emit(['yeah', true], ['actually', false]);
  assert.equal(log.interrupts, 1);
  assert.deepEqual(log.progress, ['One']);
  await assert.rejects(playing, {name: 'AbortError'});
  log.reader.emit(['yeah', true], ['actually four', true]);
  assert.deepEqual(log.turns, ['actually four']);
  const next = speak();
  render(3);
  log.reader.onspeechstart();
  await next;
  log.reader.emit(['yeah', true], ['actually four', true], ['yeah', true]);
  assert.deepEqual(log.turns, ['actually four']);
  assert.equal(log.progress.at(-1), 'One two three');
  assert.deepEqual(log.nodes, ['organism']);
  audio.close();
  assert.equal(log.aborted, true);
});

test('a prepared voice reports the physical renderer, dictionary status or actual fallback', async () => {
  for (const mode of ['dictionary', 'spelling', 'unavailable']) {
    const planner = {};
    let capture;
    const {audio, log} = fixture(async name => ({
      'conversation-voice': {conversationVoice: options => { capture = options; return {}; }},
      'load-chimera': {loadChimera: async () => {
        if (mode === 'unavailable') throw Error('Synthetic missing WASM');
        return {planner, module: {}, dictionary: mode === 'dictionary'};
      }},
      project: {presetVoice: (name, options) => ({name, ...options})},
      dsp: {presets: {Velvet: []}}
    })[name]);
    await audio.init(true, true);
    const info = await audio.prepare('Velvet', 1.35);
    const loaded = mode !== 'unavailable';
    assert.equal(info.renderer, loaded ? 'Chimera' : 'Reference');
    assert.equal(info.dictionary, mode === 'dictionary');
    assert.equal(log.module, loaded ? '/organism/physical-worklet.mjs' : '/organism/worklet.mjs');
    assert.deepEqual(log.nodes, [loaded ? 'organism-physical' : 'organism']);
    assert.equal(capture.planner, loaded ? planner : undefined);
    assert.deepEqual(capture.captureVoice(), {name: 'Velvet', engine: loaded ? 'physical' : 'reference'});
    audio.close();
  }
});
