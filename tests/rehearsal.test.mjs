import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {execFileSync} from 'node:child_process';
import {player, readings, tour} from '../cognitive_agent/lab_web/rehearsal.mjs';
import {record} from '../cognitive_agent/lab_web/rehearsal-worker.mjs';

const run = measurements => JSON.parse(execFileSync('python3', ['-B', '-c',
  'import json,sys; from cognitive_agent.rehearsal import evaluate; print(json.dumps(evaluate(json.load(sys.stdin))))'],
  {cwd:new URL('../',import.meta.url), input:JSON.stringify({
    op:'rehearsal', version:1, listener:'Velvet', history:'different', measurements
  })}));

test('original Studio owns its comparison container independently of rehearsal cards', () => {
  const page = readFileSync(new URL('../cognitive_agent/lab_web/studio.html', import.meta.url), 'utf8');
  assert.equal(page.match(/class="twins"/g).length,1);
  assert.match(page, /class="twins" aria-label="Entity comparison"/);
  assert.match(page, /id="practice-pair" aria-label="Rehearsal comparison"/);
});

test('the short tour samples both entities, then plays their private outcomes', () => {
  const {days} = run({});
  const list = tour(days);
  assert.ok(list.length <= 8);
  assert.equal(list[0].key, 'Velvet');
  assert.deepEqual(new Set(list.slice(1,-2).map(x => x.lane)), new Set([0,1]));
  assert.deepEqual(list.slice(-2).map(x => x.key), ['Giant-down','Moth-up']);
  for (const t of list.slice(1,-2)) {
    const p = days[t.day].entities[t.lane].personal;
    assert.equal(p.last.day, t.day);
    assert.equal(p.last.candidate, t.key);
  }
});

test('only acoustic measurements cross the boundary', () => {
  const measurement = {medianHz:120};
  assert.deepEqual(readings({voice:{samples:[1], contour:[1], measurement}}), {voice:measurement});
});

test('changing the experiment while playback is starting cancels the whole queue', async () => {
  let release, starts = 0;
  const audio = player(() => ({
    resume: () => new Promise(resolve => { release = resolve; }),
    createBuffer() { starts++; }
  }));
  const pending = audio.play([{},{}], {}, () => {}, () => {});
  audio.stop();
  release();
  await pending;
  assert.equal(starts, 0);
});

test('a stopped clip cannot advance or restart a tour', async t => {
  const frames = [];
  const previous = globalThis.requestAnimationFrame;
  globalThis.requestAnimationFrame = f => frames.push(f);
  t.after(() => {
    if (previous) globalThis.requestAnimationFrame = previous;
    else delete globalThis.requestAnimationFrame;
  });
  let starts = 0, stops = 0, detached = 0;
  const samples = Float32Array.of(.25,-.25);
  const audio = player(() => ({
    currentTime:0, resume:async () => {},
    createBuffer(channels,length,rate) {
      assert.deepEqual([channels,length,rate],[1,2,48000]);
      return {duration:1,copyToChannel(data) { assert.equal(samples,data); }};
    },
    createBufferSource() {
      return {start() { starts++; }, stop() { stops++; }, connect() {}, disconnect() { detached++; }};
    }
  }));
  const playing = audio.play([{key:'a'},{key:'a'}], {a:{samples}}, () => {}, () => {});
  await Promise.resolve();
  audio.stop();
  await playing;
  frames[0]();
  assert.deepEqual([starts,stops,detached,frames.length],[1,1,1,1]);
});

test('the real nine recordings replay through the private decision model',
  {skip: !process.env.ORGANISM_WEB}, async () => {
    const {recipes, line} = run({});
    const load = name => import(pathToFileURL(resolve(process.env.ORGANISM_WEB, name + '.mjs')));
    const {clips, renderer} = await record({recipes, sentence:line, physical:false},load);
    assert.equal(renderer,'Reference');
    assert.equal(Object.keys(clips).length,9);
    const result = run(readings(clips));
    assert.equal(result.source,'measured');
    assert.deepEqual(result.days.at(-1).entities.map(e=>e.personal.preferred),['Giant-down','Moth-up']);
    for (const {key} of tour(result.days)) assert.ok(clips[key].samples.length > 0);
    await assert.rejects(record({recipes, sentence:'another input'},load));
  });
