import test from 'node:test';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRenderer, line} from '../cognitive_agent/lab_web/rehearsal-render.mjs';

const standard = {preset: 'Velvet', rate: 1.3, ending: 'level', expression: 'natural'};

function fixture({missing, duration = 512 / 48000, fail} = {}) {
  const log = {plays: [], commands: [], disposed: 0, blocks: 0};
  const factory = (Base, hz) => class extends Base {
    constructor() {
      super();
      assert.equal(hz, 48000);
      this.port.onmessage = ({data}) => log.commands.push(data);
    }
    process(_, [[samples]]) {
      log.blocks++;
      if (fail === 'engine') this.port.postMessage({type: 'physicalError'});
      this.port.postMessage({type: 'speechBoundary', ended: log.blocks === 5});
      samples.fill(fail === 'samples' ? NaN : .5);
    }
    dispose() { log.disposed++; }
  };
  const modules = {
    'load-chimera': {loadChimera: () => ({module: {}, planner: {posture: () => 'ready'}})},
    'physical-worklet': {createPhysicalProcessor: factory},
    worklet: {createReferenceProcessor: factory},
    project: {presetVoice: (preset, {engine}) => ({preset, engine})},
    'conversation-voice': {conversationVoice({captureVoice, send, ctx}) {
      const clock = {};
      return {
        play(...args) {
          log.plays.push([captureVoice(), ...args]);
          send({type: 'params'});
          return {clock, duration};
        },
        onSpeech({ended}) {
          if (!ended) clock.start = 0;
          else if (fail !== 'unfinished') clock.end = ctx.currentTime;
        }
      };
    }}
  };
  return {log, load: async name => {
    if (missing === name) throw Error('Missing module');
    return modules[name];
  }};
}

test('rehearsals render only the common sentence through a local processor', async () => {
  const {log, load} = fixture();
  const engine = await createRenderer({load, physical: true});
  assert.equal(engine.renderer, 'Chimera');
  const audio = engine.render({...standard, ending: 'falling', expression: 'calmer'});
  assert.deepEqual(log.plays, [[{preset: 'Velvet', engine: 'physical'}, line, 'neutral', 1.3,
    {ending: 'falling', expression: 'calmer'}, 'conversational']]);
  assert.equal(log.commands[0].posture, 'ready');
  assert.equal(log.disposed, 1);
  assert.equal(log.blocks, 5);
  assert.equal(audio.length, 512);
  assert.equal(audio[0], Math.fround(.3));
  assert.equal(audio.at(-1), 0);
});

test('missing Chimera assets select the reference engine before the first take', async () => {
  for (const missing of ['load-chimera', 'physical-worklet']) {
    const {log, load} = fixture({missing});
    const engine = await createRenderer({load, physical: true});
    assert.equal(engine.renderer, 'Reference');
    engine.render(standard);
    assert.deepEqual(log.plays[0], [{preset: 'Velvet', engine: 'reference'}, line, 'neutral', 1.3,
      {}, 'conversational']);
  }
  await assert.rejects(createRenderer(fixture({missing: 'worklet'})), /Missing module/);
});

test('unsupported recipes and failed or incomplete renders never return a take', async () => {
  const {log, load} = fixture();
  const engine = await createRenderer({load});
  for (const patch of [{rate: NaN}, {rate: 0}, {rate: 2}, {preset: 'custom'},
                       {expression: 'unknown'}, {ending: 'unknown'}])
    assert.throws(() => engine.render({...standard, ...patch}), /recipe/);
  assert.equal(log.plays.length, 0);
  for (const bad of [{duration: Infinity}, {duration: 120}, {fail: 'samples'},
                     {fail: 'unfinished'}, {fail: 'engine'}]) {
    const f = fixture(bad);
    const instrument = await createRenderer({load: f.load, physical: true});
    assert.throws(() => instrument.render(standard), /rehearsal/);
    assert.equal(f.log.disposed, 1);
  }
});

test('real reference output changes with preset, speed and inflection, independently of earlier takes',
  {skip: !process.env.ORGANISM_WEB}, async () => {
    const load = name => import(pathToFileURL(resolve(process.env.ORGANISM_WEB, name + '.mjs')).href);
    const {render} = await createRenderer({load});
    const first = render(standard);
    assert.ok(first instanceof Float32Array && first.length > 48000);
    assert.ok(first.every(s => Number.isFinite(s) && Math.abs(s) < 1));
    assert.ok(first.some(s => Math.abs(s) > .01));
    for (const patch of [{preset: 'Moth'}, {preset: 'Giant'}, {ending: 'rising'}, {expression: 'livelier'}]) {
      const other = render({...standard, ...patch});
      assert.equal(other.length, first.length);
      assert.ok(other.some((s, i) => Math.abs(s - first[i]) > .01));
    }
    assert.ok(render({...standard, rate: 1}).length > first.length);
    assert.deepEqual(render(standard), first);
  });
