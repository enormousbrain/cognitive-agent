// Virtual monotonic time. No browser, real delays, microphone or provider required.
import test from 'node:test';
import assert from 'node:assert/strict';
import {checkInitiative, createPause} from '../cognitive_agent/lab_web/initiative.mjs';

test('live slider edits cannot invalidate an earlier question on replay', async () => {
  const traits = {curiosity: .95, caution: .15, confidence: .90};
  const turns = [{at: 0, done: 2, message: 'A robot.', reply: 'Interesting.', cut: false}];
  let body;
  const post = async request => {
    body = JSON.stringify(request);
    return {json: async () => ({decision: {action: 'speak', topic: 'Robotics'}})};
  };
  const check = checkInitiative(post, {turns, now: 8, quiet: 6, traits,
    model: 'mock', history: false, generate: false});
  traits.confidence = 0;
  const delivered = await check;
  traits.caution = 1;
  assert.deepEqual(delivered.traits, JSON.parse(body).traits);
  assert.equal(delivered.traits.confidence, .9);
  assert.equal(delivered.quiet, 6);
});

function trial(evaluate) {
  const events = new Map();
  let tick = 0, next = 0;
  const state = {enabled: true, results: [], calls: [], messages: []};
  const pause = createPause({
    allowed: () => state.enabled,
    evaluate: (quiet, signal) => {
      state.calls.push({quiet, signal});
      return evaluate(quiet, signal);
    },
    result: data => state.results.push(data.decision.action),
    status: line => state.messages.push(line),
    clock: () => tick,
    later: (fn, ms) => { events.set(++next, {time: tick + ms, fn}); return next; },
    clear: id => events.delete(id)
  });
  async function advance(ms) {
    const end = tick + ms;
    while (true) {
      const entry = Array.from(events).sort((a, b) => a[1].time - b[1].time)[0];
      if (!entry || entry[1].time > end) break;
      const [id, {time, fn}] = entry;
      events.delete(id);
      tick = time;
      await fn();
    }
    tick = end;
  }
  return {pause, advance, state};
}
const ask = {decision: {action: 'speak'}};

test('a pause needs a completed turn, eligibility and continuous quiet', async () => {
  const {pause, advance, state} = trial(() => ask);
  await advance(30000);
  assert.equal(state.calls.length, 0);
  state.enabled = false;
  pause.arm();
  await advance(10000);
  state.enabled = true;
  pause.arm();
  await advance(5500);
  pause.activity();
  await advance(5900);
  assert.equal(state.calls.length, 0);
  await advance(120000);
  assert.deepEqual(state.calls.map(x => x.quiet), [6]);
  assert.deepEqual(state.results, ['speak']);
});

test('wait rechecks once at the requested pause and reflect is terminal', async () => {
  for (const verdict of ['speak', 'reflect', 'hold']) {
    const {pause, advance, state} = trial(q => q < 14 ? {decision: {action: 'wait', retry: 8}}
      : {decision: {action: verdict}});
    pause.arm();
    await advance(100000);
    assert.deepEqual(state.results, ['wait', verdict]);
    assert.deepEqual(state.calls.map(x => x.quiet), [6, 14]);
  }
});

test('no polling through long absences or loss of attention', async () => {
  const {pause, advance, state} = trial(() => ({decision: {action: 'wait', retry: 600}}));
  pause.arm();
  await advance(700000);
  assert.equal(state.calls.length, 1);
  pause.arm();
  state.enabled = false;
  await advance(8000);
  assert.equal(state.calls.length, 1);
  state.enabled = true;
  pause.arm();
  pause.cancel();
  await advance(8000);
  assert.equal(state.calls.length, 1);
});

test('ignore late results after speech onset, opt out, focus loss or a new exchange', async () => {
  for (const change of ['activity', 'cancel', 'blur', 'arm']) {
    let resolve;
    const deferred = new Promise(done => { resolve = done; });
    const {pause, advance, state} = trial(() => deferred);
    pause.arm();
    const check = advance(6000);
    if (change === 'blur') state.enabled = false;
    else pause[change]();
    resolve(ask);
    await check;
    if (change !== 'blur') assert.equal(state.calls[0].signal.aborted, true);
    assert.deepEqual(state.results, []);
    if (change !== 'arm') {
      await advance(120000);
      assert.equal(state.calls.length, 1);
    }
  }
});

test('failed provider requests never trigger automatic retry', async () => {
  const {pause, advance, state} = trial(() => { throw Error('no connection'); });
  pause.arm();
  await advance(180000);
  assert.equal(state.calls.length, 1);
  assert.deepEqual(state.results, []);
  assert.match(state.messages.at(-1), /skipped/);
});

test('a late draft cannot speak after the one-minute opportunity ends', async () => {
  let tick = 0;
  let callback;
  const results = [];
  const pause = createPause({
    allowed: () => true, clock: () => tick,
    later(fn) { callback = fn; }, clear() {},
    evaluate() { tick = 61000; return ask; },
    result: data => results.push(data), status() {}
  });
  pause.arm();
  tick = 58000;
  await callback();
  assert.deepEqual(results, []);
});
