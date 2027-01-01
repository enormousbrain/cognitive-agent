import test from 'node:test';
import assert from 'node:assert/strict';
import {frames, returnPause} from '../cognitive_agent/lab_web/private.mjs';

function setup(results) {
  const calls = [], outcomes = [], failures = [];
  let now = 0, timer, active = true, discarded = 0;
  const pause = returnPause({
    allowed: () => active, clock: () => now,
    later(callback, duration) { timer = {callback,duration}; },
    clear() { timer = null; },
    check: quiet => { calls.push(quiet); return results.shift(); },
    decide: result => outcomes.push(result.decision.action),
    discard: () => { discarded++; },
    failure: err => failures.push(err.message)
  });
  return {
    calls, outcomes, failures, pause,
    get discarded() { return discarded; },
    get next() { return timer?.duration; },
    hide() { active = false; },
    async advance(ms = timer.duration) {
      const {callback} = timer;
      timer = null;
      now += ms;
      callback();
      await new Promise(resolve => setImmediate(resolve));
    }
  };
}

const speak = {decision:{action:'speak',question:'How did the test go?'}};

test('a return uses a fresh pause, obeys the policy retry and asks at most once', async () => {
  const lab = setup([{decision:{action:'wait',retry:8}}, speak]);
  assert.equal(lab.next, 6000);
  await lab.advance();
  assert.equal(lab.next, 8000);
  await lab.advance();
  assert.deepEqual(lab.calls, [6,14]);
  assert.deepEqual(lab.outcomes, ['wait','speak']);
  assert.equal(lab.next, undefined);
  assert.equal(lab.discarded, 0);
});

test('a suspended or cancelled return produces no request or delivery', async () => {
  const hidden = setup([speak]);
  hidden.hide();
  await hidden.advance();
  assert.deepEqual(hidden.calls, []);
  const expired = setup([speak]);
  await expired.advance(61000);
  assert.deepEqual(expired.calls, []);
  const cancelled = setup([speak]);
  await cancelled.pause.cancel();
  assert.equal(cancelled.next, undefined);
  assert.deepEqual(cancelled.calls, []);
});

test('typing during a check settles the reservation and never delivers the question', async () => {
  let resolve;
  const lab = setup([new Promise(r => { resolve = r; })]);
  await lab.advance();
  const pending = lab.pause.cancel();
  resolve(speak);
  await pending;
  assert.deepEqual(lab.calls, [6]);
  assert.deepEqual(lab.outcomes, []);
  assert.equal(lab.discarded, 1);
  assert.equal(lab.next, undefined);
});

test('no second attempt on a private hold or a lost lease', async () => {
  const hold = setup([{decision:{action:'hold'}}]);
  await hold.advance();
  assert.equal(hold.next, undefined);
  let reject;
  const lost = setup([new Promise((_, r) => { reject = r; })]);
  await lost.advance();
  reject(Error('lease lost'));
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(lost.failures, ['lease lost']);
  assert.deepEqual(lost.outcomes, []);
  assert.equal(lost.next, undefined);
});

test('streaming handles split Unicode, multiple frames, and an unterminated final frame', async () => {
  const messages = [{view:{delivery:'warm'}}, {text:'What’s new?'}, {done:true}];
  const bytes = new TextEncoder().encode(messages.map(m => JSON.stringify(m)).join('\n'));
  const body = new ReadableStream({
    start(ctl) {
      for (let i = 0; i < bytes.length; i += 2) ctl.enqueue(bytes.slice(i,i+2));
      ctl.close();
    }
  });
  const output = [];
  for await (const item of frames({body})) output.push(item);
  assert.deepEqual(output, messages);
  assert.equal(body.locked, false);
});
