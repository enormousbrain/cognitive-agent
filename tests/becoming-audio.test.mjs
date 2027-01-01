import test from 'node:test';
import assert from 'node:assert/strict';
import {setImmediate as tick} from 'node:timers/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createAudition} from '../cognitive_agent/lab_web/becoming-audio.mjs';

const clip = (preset, rate = 1.2) => ({
  preset, rate, delivery: 'neutral', text: 'I wonder what happens next.', label: preset + ' trial'
});
const sequence = [clip('Velvet'), clip('Giant', 1), clip('Moth', 1.4)];

function setup() {
  const states = [], spoken = [];
  const env = {
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    speechSynthesis: {
      getVoices: () => [{lang: 'en-US', localService: false}, {lang: 'en-US', localService: true}],
      speak: utterance => spoken.push(utterance),
      cancel() { this.cancelled = true; }
    },
    AudioContext: class {
      state = 'running';
      sampleRate = 48000;
      currentTime = 0;
      audioWorklet = {addModule() {}};
      createGain() { return {gain: {setTargetAtTime() {}}, connect() {}}; }
      async resume() {}
      async close() { this.state = 'closed'; }
    }
  };
  const initialize = (load, report = () => {}) => createAudition({
    onState(state) { states.push(state); report(state); }
  }, {env, load});
  return {states, spoken, env, initialize};
}

test('a local approximation changes the same phrase and plays each sample only after its predecessor', async () => {
  const {spoken, states, initialize} = setup();
  const audition = initialize();
  await audition.init({organism: false});
  assert.equal(spoken.length, 0);
  const finished = audition.play(sequence);
  for (const [i, sample] of sequence.entries()) {
    await tick();
    assert.equal(spoken.length, i + 1);
    assert.equal(spoken[i].text, sample.text);
    assert.equal(spoken[i].rate, sample.rate);
    assert.equal(spoken[i].voice.localService, true);
    assert.equal(states.at(-1).index, i);
    assert.match(states.at(-1).message, /approximate/);
    spoken[i].onend();
  }
  await finished;
  assert.ok(spoken[1].pitch < spoken[0].pitch && spoken[0].pitch < spoken[2].pitch);
  assert.equal(states.at(-1).phase, 'idle');
  audition.dispose();
});

test('scrub, replace, dispose and late completion cannot restart a cancelled sequence', async () => {
  const {states, spoken, env, initialize} = setup();
  const audition = initialize();
  await audition.init({});
  const first = audition.play(sequence);
  await tick();
  const second = audition.play([clip('Moth')]);
  await first;
  await tick();
  assert.ok(env.speechSynthesis.cancelled);
  spoken[0].onend();
  await tick();
  assert.equal(spoken.length, 2);
  assert.equal(states.at(-1).phase, 'playing');
  assert.match(states.at(-1).message, /Moth/);
  audition.stop();
  await second;
  assert.equal(states.at(-1).phase, 'idle');
  const third = audition.play(sequence);
  await tick();
  spoken[2].onend();
  audition.dispose();
  const count = states.length;
  await third;
  assert.equal(states.length, count);
  assert.equal(spoken.length, 3);
});

test('missing modules, unsupported presets and worklet failures use only local English speech', async () => {
  for (const failure of ['module', 'preset', 'worklet']) {
    const {env, states, spoken, initialize} = setup();
    const audition = initialize(async name => {
      if (failure === 'module') throw Error('Missing module');
      if (name === 'dsp') return {presets: failure === 'preset' ? {} : {Velvet: [], Giant: [], Moth: []}};
    });
    await audition.init({organism: true});
    const finished = audition.play([clip('Giant')]);
    await tick();
    assert.equal(spoken[0].voice.localService, true);
    assert.match(states.at(-1).message, /approximate/);
    spoken[0].onend();
    await finished;
    env.speechSynthesis.getVoices = () => [{lang: 'en', localService: false}, {lang: 'fr', localService: true}];
    await audition.play(sequence);
    assert.equal(states.at(-1).phase, 'error');
    assert.equal(spoken.length, 1);
    audition.dispose();
  }
});

test('a cancelled preparation cannot start or supersede a later preview', async () => {
  const {env, states, spoken, initialize} = setup();
  let release;
  const ready = new Promise(resolve => { release = resolve; });
  env.AudioContext = class extends env.AudioContext {
    audioWorklet = {addModule: () => ready};
  };
  const audition = initialize(async name => name === 'dsp' && {presets: {Velvet: [], Giant: [], Moth: []}});
  await audition.init({organism: true});
  const abandoned = audition.play(sequence);
  audition.stop();
  await abandoned;
  await audition.init({organism: false});
  const active = audition.play([clip('Velvet')]);
  release();
  await tick();
  assert.equal(spoken.length, 1);
  assert.equal(states.at(-1).phase, 'playing');
  spoken[0].onend();
  await active;
  audition.dispose();
});

test('unavailable devices and unsupported voice requests end in a readable error', async () => {
  const {env, states, spoken, initialize} = setup();
  const audition = initialize();
  await audition.init({});
  for (const clips of [[clip('unknown')], [clip('Velvet', Infinity)], []]) {
    await audition.play(clips);
    assert.equal(states.at(-1).phase, 'error');
  }
  delete env.speechSynthesis;
  await audition.play(sequence);
  assert.equal(states.at(-1).phase, 'error');
  assert.equal(spoken.length, 0);
  audition.dispose();
});

// Optional integration. Exercise the mounted reference renderer with an
// in-process audio clock. No external assets or samples are part of this test.
test('one Organism instrument renders all three presets for identical words and tempo',
  {skip: !process.env.ORGANISM_WEB}, async t => {
    const {env, states, spoken, initialize} = setup();
    const load = name => import(pathToFileURL(resolve(process.env.ORGANISM_WEB, name + '.mjs')).href);
    const {createReferenceProcessor} = await load('worklet');
    const voices = new Set(), peaks = [];
    let nodes = 0;
    env.AudioWorkletNode = class {
      constructor(ctx) {
        nodes++;
        const port = this.port = {};
        const Processor = createReferenceProcessor(class {
          port = {postMessage: data => port.onmessage({data})};
        }, ctx.sampleRate);
        const processor = new Processor();
        port.postMessage = data => {
          processor.port.onmessage({data});
          if (data.type === 'params') voices.add(JSON.stringify(data.values));
          if (data.type !== 'score') return;
          const samples = new Float32Array(128);
          const end = ctx.currentTime + 5;
          let peak = 0;
          while (ctx.currentTime < end) {
            processor.process([], [[samples]]);
            ctx.currentTime += samples.length / ctx.sampleRate;
            for (const s of samples) peak = Math.max(peak, Math.abs(s));
          }
          peaks.push(peak);
        };
      }
      connect() {}
    };
    const audition = initialize(load);
    t.after(() => audition.dispose());
    await audition.init({organism: true});
    await audition.play(sequence.map(c => clip(c.preset)));
    assert.equal(states.at(-1).phase, 'idle');
    assert.equal(nodes, 1);
    assert.equal(voices.size, 3);
    assert.deepEqual(states.filter(s => s.phase === 'playing').map(s => s.index), [0, 1, 2]);
    assert.equal(peaks.length, 3);
    assert.ok(peaks.every(p => Number.isFinite(p) && p > 0 && p <= 1));
    assert.equal(spoken.length, 0);
  });
