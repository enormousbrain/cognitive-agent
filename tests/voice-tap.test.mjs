// node --test tests/voice-tap.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createAudio} from '../cognitive_agent/lab_web/lumen-audio.mjs';
import {measureVoice} from '../cognitive_agent/lab_web/voice-analysis.mjs';

let Processor;
globalThis.AudioWorkletProcessor = class { port = {}; };
globalThis.registerProcessor = (name, type) => {
  assert.equal(name, 'lumen-voice-tap');
  Processor = type;
};
await import('../cognitive_agent/lab_web/voice-worklet.mjs');
delete globalThis.AudioWorkletProcessor;
delete globalThis.registerProcessor;

const ear = {
  measurePitch: () => ({pitch:57}),
  phrasingListener: () => ({observe() {}, take: () => ({range:2, finalChange:-1})})
};
const tone = (length, rate = 48000) =>
  Float32Array.from({length}, (_, i) => .2 * Math.sin(2 * Math.PI * 220 * i / rate));

test('the ear accepts native-rate mono and rejects short, long, silent or clipped output', () => {
  for (const rate of [44100, 48000, 96000]) {
    const pcm = tone(rate / 2, rate);
    const m = measureVoice(pcm, rate, ear);
    assert.equal(m.durationMs, 500);
    assert.equal(m.medianHz, 220);
    assert.ok(Math.abs(m.brightness - .0144) < .001);
    assert.equal(measureVoice(pcm.subarray(0, 20), rate, ear), undefined);
    assert.equal(measureVoice(new Float32Array(rate * 6), rate, ear), undefined);
    assert.throws(() => measureVoice(new Float32Array(rate), rate, ear), /quiet/);
    pcm[23] = 1;
    if (rate === 48000) assert.throws(() => measureVoice(pcm, rate, ear), /clipped/);
    else assert.equal(measureVoice(pcm, rate, ear), undefined);
  }
});

// Run the real tap processor in a virtual Web Audio graph. Simulate the two
// message transfers so a detached or incorrectly sliced buffer fails the test.
async function device(t, {physical = false, load, listener = ear, rate = 44100} = {}) {
  const log = {connections: [], analyses: [], progress: []};
  let connected;
  const ready = new Promise(resolve => { connected = resolve; });
  const from = structuredClone;
  class AudioContext {
    sampleRate = rate;
    currentTime = 1;
    state = 'running';
    destination = {};
    audioWorklet = {addModule() {}};
    constructor() { log.ctx = this; }
    createGain() {
      return {
        gain:{setTargetAtTime() {}},
        connect: node => log.connections.push(node),
        disconnect: node => { log.connections = log.connections.filter(n => n !== node); }
      };
    }
    async resume() {}
    async close() {}
  }
  class AudioWorkletNode {
    port = {close() {}};
    constructor(ctx, name) {
      if (name !== 'lumen-voice-tap') { log.speaker = this; return; }
      log.tap = this;
      const processor = log.processor = new Processor();
      processor.port.postMessage = (data, transfer) => this.port.onmessage({data:from(data, {transfer})});
      this.port.postMessage = (data, transfer) => processor.port.onmessage({data:from(data, {transfer})});
      setImmediate(connected);
    }
    connect(dest) { this.target = dest; }
    disconnect() { this.target = null; }
  }
  class Worker {
    constructor() { log.worker = this; }
    terminate() { log.closed = true; }
    postMessage(data, transfer) {
      const {id, samples, rate} = from(data, {transfer});
      assert.deepEqual(Object.keys(data).sort(), ['id', 'rate', 'samples']);
      log.analyses.push(samples);
      let measurement;
      try { measurement = measureVoice(samples, rate, listener); } catch {}
      if (!log.drop) this.onmessage({data:{id, measurement}});
    }
  }
  const modules = {
    'conversation-mic': {startMic(hooks) { log.mic = hooks; }},
    'load-chimera': {loadChimera: async () => ({module:{}, planner:{}})},
    dsp: {presets:{Velvet:[]}},
    'conversation-voice': {
      conversationVoice: () => ({
        play(...args) {
          log.args = args;
          const start = 1 + 31 / rate, duration = log.duration ?? .5;
          return {words:[], duration, clock:{start, end:start + duration}};
        },
        stop() {}, duck() {}
      }),
      speechProgress: () => ({elapsed:1, complete:true})
    }
  };
  const audio = createAudio({onDraft() {}, onMic() {}}, {
    env:{AudioContext, AudioWorkletNode, Worker}, load:load ?? (name => modules[name])
  });
  await audio.init(true, physical);
  t.after(() => { audio.close(); delete globalThis.currentFrame; });
  const speak = (signal = new AbortController().signal) =>
    audio.speak('I want to try that again.', 'neutral', signal, text => log.progress.push(text));
  function render(samples, frame = rate) {
    globalThis.currentFrame = frame;
    log.processor.process([[samples]]);
  }
  return {audio, log, ready, speak, render};
}

test('opt-in captures the exact post-gain interval and applies the requested style', {timeout:3000}, async t => {
  const {audio, log, ready, speak, render} = await device(t, {physical:true});
  await audio.prepare('Velvet', 1);
  assert.equal(await speak(), undefined);
  assert.equal(log.tap, undefined);
  await audio.prepare('Velvet', 1.25, {observe:true, ending:'rising', expression:'calmer'});
  await ready;
  assert.deepEqual(log.connections, [log.ctx.destination, log.tap]);
  assert.equal(log.tap.target, log.ctx.destination);
  const playing = speak();
  assert.deepEqual(log.args.slice(1), ['neutral', 1.25, {ending:'rising', expression:'calmer'}, 'conversational']);
  const pcm = tone(22500, 44100);
  pcm[0] = pcm[22499] = 1; // Outside both score markers.
  render(pcm.subarray(0, 128));
  render(pcm.subarray(128), 44100 + 128);
  const result = await playing;
  assert.equal(result.renderer, 'Chimera');
  assert.equal(result.measurement.durationMs, 500);
  assert.deepEqual(log.analyses, [pcm.slice(31, 22081)]);
  await audio.prepare('Velvet', 1, {ending:'level', expression:'natural'});
  assert.equal(log.closed, true);
  assert.deepEqual(log.connections, [log.ctx.destination]);
  assert.equal(await speak(), undefined);
  assert.equal(log.args[3], undefined);
});

test('barge-in, ducking, clock gaps, missing edges and overlong speech cannot teach the ear', {timeout:3000}, async t => {
  const {audio, log, ready, speak, render} = await device(t);
  await audio.prepare('Velvet', 1, {observe:true});
  await ready;
  await audio.startMic(false);
  const pcm = tone(22500, 44100);
  const controller = new AbortController();
  const stopped = speak(controller.signal);
  render(pcm);
  controller.abort();
  await assert.rejects(stopped, {name:'AbortError'});
  const ducked = speak();
  render(pcm);
  log.mic.onSpeech();
  assert.equal(await ducked, undefined);
  const lost = speak();
  render(pcm.subarray(0, 128));
  render(pcm, 44100 + 256);
  assert.equal(await lost, undefined);
  const late = speak();
  render(pcm, 44100 + 32);
  assert.equal(await late, undefined);
  log.duration = 6;
  const long = speak();
  render(pcm);
  assert.equal(await long, undefined);
  assert.equal(log.analyses.length, 0);
  assert.equal(log.processor.buffer, null);
});

test('a stalled or failed ear never holds up subsequent speech or reuses an old observation', {timeout:3000}, async t => {
  const {audio, log, ready, speak, render} = await device(t);
  await audio.prepare('Velvet', 1, {observe:true});
  await ready;
  log.drop = true;
  const first = speak();
  render(tone(22500, 44100));
  assert.equal(await first, undefined);
  log.drop = false;
  const next = speak();
  log.worker.onmessage({data:{id:1, measurement:{durationMs:999}}});
  render(tone(22500, 44100));
  assert.equal((await next).measurement.durationMs, 500);
  log.worker.onerror();
  assert.equal(await speak(), undefined);
  assert.equal(log.progress.length, 3);
});

test('withdrawing observation mid-phrase discards the capture without stopping speech', {timeout:3000}, async t => {
  const {audio, log, ready, speak, render} = await device(t);
  await audio.prepare('Velvet', 1, {observe:true});
  await ready;
  const playing = speak();
  render(tone(22500, 44100));
  audio.stopObservation();
  assert.equal(log.processor.buffer, null);
  assert.equal(log.closed, true);
  assert.deepEqual(log.connections, [log.ctx.destination]);
  assert.equal(await playing, undefined);
  assert.equal(log.analyses.length, 0);
  assert.deepEqual(log.progress, ['I want to try that again.']);
});

test('the live tap measures a rendered Organism reference phrase', {skip: !process.env.ORGANISM_WEB, timeout:10000}, async t => {
  const load = name => import(pathToFileURL(resolve(process.env.ORGANISM_WEB, name + '.mjs')).href);
  const {measurePitch} = await load('melody'), {phrasingListener} = await load('listening');
  const {createReferenceProcessor} = await load('worklet');
  const rate = 48000;
  const {audio, log, ready, speak, render} = await device(t, {load, rate, listener:{measurePitch, phrasingListener}});
  await audio.prepare('Velvet', 1.25, {observe:true, ending:'rising'});
  await ready;
  const Voice = createReferenceProcessor(class {
    port = {postMessage: data => log.speaker.port.onmessage({data})};
  }, rate);
  const voice = new Voice();
  log.speaker.port.postMessage = data => voice.port.onmessage({data});
  const playing = speak();
  const block = new Float32Array(128);
  for (let frame = rate; frame < 4 * rate; frame += block.length) {
    globalThis.currentFrame = frame;
    voice.process([], [[block]]);
    render(block.map(x => x * log.speaker.target.gain.value), frame);
    log.ctx.currentTime = (frame + block.length) / rate;
  }
  const result = await playing;
  assert.equal(result.renderer, 'Reference');
  assert.ok(result.measurement.voiced >= .18);
  assert.ok(result.measurement.durationMs > 1000);
  assert.deepEqual(log.progress, ['I want to try that again.']);
});
