import assert from 'node:assert/strict';
import test from 'node:test';
import {handoffClock} from '../cognitive_agent/lab_web/handoff-clock.mjs';

function instrument() {
  const pending = [], progress = [], checks = [];
  const state = {active: true};
  const clock = handoffClock({
    progress: (now, target) => progress.push([now, target]),
    check: event => checks.push(event),
    active: () => state.active,
    later: (f, ms) => {
      assert.equal(ms, 250);
      pending.push(f);
    },
    // Model an already queued callback that can't be unscheduled.
    clear() {}
  });
  const flush = () => { while (pending.length) pending.shift()(); };
  return {clock, state, pending, progress, checks, flush};
}

const ready = {phase: 'ready', lease: 1, elapsed: 0};
const waiting = {phase: 'waiting', lease: 1, elapsed: 6, inspection: {retry: 8}};

test('only request a recheck at the first pause and the policy retry', () => {
  const {clock, progress, checks, flush} = instrument();
  clock.start(ready);
  assert.deepEqual(progress, [[0, 6]]);
  flush();
  assert.deepEqual(checks, [['check', 1, 6]]);
  clock.start(waiting);
  flush();
  assert.deepEqual(progress.slice(-9), Array.from({length: 9}, (_, i) => [6 + i, 14]));
  assert.deepEqual(checks, [['check', 1, 6], ['check', 1, 14]]);
});

test('superseded, stopped and background callbacks cannot request a check', () => {
  const {clock, state, checks, flush} = instrument();
  clock.start(ready);
  clock.start({...ready, lease: 3});
  flush();
  clock.start(waiting);
  clock.stop();
  flush();
  clock.start(waiting);
  state.active = false;
  flush();
  state.active = true;
  flush();
  assert.deepEqual(checks, [['check', 3, 6]]);
});

test('no timer without live authorization or after the last decision', () => {
  const {clock, pending, checks, progress} = instrument();
  for (const scene of [{...ready, lease: null}, {...ready, phase: 'shared'},
    {...ready, phase: 'asked'}, {...ready, phase: 'reflect'}, {...ready, phase: 'revoked'},
    {...waiting, inspection: {retry: 0}}, {...waiting, inspection: {retry: 55}}]) {
    clock.start(scene);
  }
  assert.deepEqual([pending, checks, progress], [[], [], []]);
});
