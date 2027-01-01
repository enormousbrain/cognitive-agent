import test from 'node:test';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {listen} from '../cognitive_agent/lab_web/rehearsal-ear.mjs';

const tone = (ms, hz = 220) => Float32Array.from({length: ms * 48},
  (_, i) => .1 * Math.sin(2 * Math.PI * hz * i / 48000));

function ear() {
  return {
    measurePitch(frame, rate) {
      assert.equal(rate, 48000);
      assert.equal(frame.length, 2400);
      return frame.some(x => x !== 0) ? {pitch: 57} : null;
    },
    phrasingListener() {
      let count = 0;
      return {
        observe({time}) {
          assert.ok(time >= .05);
          count++;
        },
        take(now) {
          assert.ok(now >= .05 + .022 * (count - 1) - 1e-6);
          return {range: 3, finalChange: -2, pauseMs: 900};
        }
      };
    }
  };
}

test('only sustained internal silence counts as a pause, with gaps visible in the contour', () => {
  const samples = new Float32Array(48000 * 2);
  for (const at of [400, 640, 1140]) samples.set(tone(200), at * 48);
  const {measurement: m, contour} = listen(samples, ear());
  assert.equal(m.durationMs, 2000);
  assert.equal(m.pauseMs, 300);
  assert.equal(m.medianHz, 220);
  assert.equal(m.range, 3);
  assert.equal(m.finalChange, -2);
  assert.ok(m.voiced > .3 && m.voiced < .4);
  assert.equal(contour.length, 89);
  assert.deepEqual(new Set(contour), new Set([220, null]));
});

test('a missed pitch with audible energy leaves a gap in the contour only', () => {
  const samples = tone(5000);
  const adapter = ear();
  let index = 0;
  adapter.measurePitch = () => (++index > 70 && index < 95 ? null : {pitch: 57});
  const {measurement: m, contour} = listen(samples, adapter);
  assert.equal(m.pauseMs, 0);
  assert.equal(contour.length, 128);
  assert.ok(contour.includes(null));
  const quieter = listen(samples.map(x => x / 2), ear()).measurement;
  assert.equal(m.brightness, quieter.brightness);
  assert.ok(listen(tone(800, 880), ear()).measurement.brightness > m.brightness);
});

test('invalid, silent, clipped and untrackable takes cannot provide evidence', () => {
  for (const samples of [null, [], tone(150), tone(5001), new Float32Array(48000)])
    assert.throws(() => listen(samples, ear()));
  const samples = tone(500);
  for (const value of [-1, 1, Infinity, NaN]) {
    samples[samples.length - 1] = value;
    assert.throws(() => listen(samples, ear()));
  }
  for (const point of [null, {pitch: NaN}, {pitch: 200}])
    assert.throws(() => listen(tone(500), {...ear(), measurePitch: () => point}));
  const broken = () => ({observe() {}, take: () => ({range: 1, finalChange: Infinity})});
  assert.throws(() => listen(tone(500), {...ear(), phrasingListener: broken}));
});

test('Bot hears different endings in actual reference speech at fixed words and speed',
  {skip: !process.env.ORGANISM_WEB}, async () => {
    const {createRenderer} = await import('../cognitive_agent/lab_web/rehearsal-render.mjs');
    const load = name => import(pathToFileURL(resolve(process.env.ORGANISM_WEB, name + '.mjs')).href);
    const {measurePitch} = await load('melody');
    const {phrasingListener} = await load('listening');
    const renderer = await createRenderer({load});
    const take = async (preset, ending) => listen(
      await renderer.render({preset, rate: 1.3, ending, expression: 'natural'}),
      {measurePitch, phrasingListener}).measurement;
    const a = await take('Velvet', 'falling'), b = await take('Velvet', 'rising');
    const c = await take('Giant', 'falling');
    assert.equal(a.durationMs, b.durationMs);
    assert.ok(a.finalChange < 0 && b.finalChange > 0);
    assert.ok(c.medianHz + 20 < a.medianHz);
    assert.ok(c.brightness > a.brightness);
  });
