import assert from 'node:assert/strict';
import test from 'node:test';
import {continuityStore} from '../cognitive_agent/lab_web/continuity-store.mjs';

const seed = () => ({version: 1, person: 'mira', story: 'robot', profile: 'balanced', adjustment: .1,
  events: [['arrive', 3, 'mira', 'verified', 'private', 'warm'], ['check', 1, 16], ['answer', 'later']]});

test('a local save captures only the validated journal and revision', async t => {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (path, request) => {
    assert.equal(path, '/api/continuity-memory');
    const body = JSON.parse(request.body);
    calls.push(body);
    if (body.revision === 0) return {status: 409, ok: false};
    return {ok: true, json: async () => ({revision: calls.length, journal: body.journal ?? null})};
  });
  const store = continuityStore(false);
  assert.deepEqual(await store.load(), {revision: 1, journal: null});
  const data = seed();
  const save = store.save(1, data);
  data.events[0][2] = 'unknown';
  assert.deepEqual(await save, {revision: 2, journal: seed()});
  assert.deepEqual(await store.delete(2), {revision: 3, journal: null});
  assert.deepEqual(calls, [{op: 'load'}, {op: 'save', revision: 1, journal: seed()}, {op: 'delete', revision: 2}]);
  await assert.rejects(store.save(0, seed()), {name: 'ConflictError'});
});

test('the browser and local stores reject free text and unchecked values before writing', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', () => assert.fail('Unexpected request'));
  for (const hosted of [true, false]) {
    const store = continuityStore(hosted);
    for (const changes of [{version: 2}, {person: 'guest'}, {profile: 'test'}, {adjustment: .26},
      {adjustment: NaN}, {adjustment: true}, {story: 'text'}, {transcript: []}, {events: [['answer', 'text']]},
      {events: [['arrive', 3, 'mira', 'mismatch', 'private', 'warm']]},
      {events: [['arrive', 1, 'unknown', 'verified', 'private', 'warm']]},
      {events: [['check', 1, 5]]}, {events: [['check', 0, 6]]}, {events: [['check', 1, 61]]}, {events: [['private', 'extra']]},
      {events: Array(25).fill(['quiet'])}, {events: [['arrive', 1, 'mira', 'verified', 'private', 'text']]}]) {
      await assert.rejects(store.save(0, {...seed(), ...changes}), /Invalid/);
    }
    await assert.rejects(store.save(true, seed()), /Invalid/);
    await assert.rejects(store.delete(-1), /Invalid/);
  }
  assert.equal(fetch.mock.callCount(), 0);
});

test('a preview never falls back to the local persistence endpoint', async t => {
  t.mock.method(globalThis, 'fetch', () => assert.fail('Unexpected request'));
  await assert.rejects(continuityStore(true).load(), /Browser memory unavailable/);
});
