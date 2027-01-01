import test from 'node:test';
import assert from 'node:assert/strict';
import {memoryStore} from '../cognitive_agent/lab_web/social-memory.mjs';

const sample = () => ({version: 1, people: {mira: [['encouraged']], rowan: [], theo: [[]]}});

test('both stores reject unrecognized data before writing', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', () => assert.fail('Unexpected lab request'));
  for (const hosted of [true, false]) {
    const store = memoryStore(hosted);
    const {people} = sample();
    for (const invalid of [null, {version: 2, people}, {version: 1, people: {...people, guest: []}},
      {...sample(), transcript: []}, {version: 1, people: {...people, mira: [['Synthetic transcript']]}},
      {version: 1, people: {...people, theo: Array(91).fill([])}},
      {version: 1, people: {...people, rowan: [Array(41).fill('neutral')]}}]) {
      await assert.rejects(store.save(0, invalid), /Invalid/);
    }
    for (const revision of [true, -1, NaN, 1.5, '1']) {
      await assert.rejects(store.save(revision, sample()), /Invalid/);
      await assert.rejects(store.delete(revision), /Invalid/);
    }
  }
  assert.equal(fetch.mock.callCount(), 0);
});

test('local requests carry revision and only the bounded labels', async t => {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, request) => {
    assert.equal(url, '/api/social-memory');
    const body = JSON.parse(request.body);
    calls.push(body);
    if (body.revision === 0) return {status: 409, ok: false};
    return {ok: true, json: async () => ({revision: calls.length, memory: body.memory ?? null})};
  });
  const store = memoryStore(false);
  assert.deepEqual(await store.load(), {revision: 1, memory: null});
  assert.deepEqual(await store.save(1, sample()), {revision: 2, memory: sample()});
  assert.deepEqual(await store.delete(2), {revision: 3, memory: null});
  assert.deepEqual(calls, [{op: 'load'}, {op: 'save', revision: 1, memory: sample()},
    {op: 'delete', revision: 2}]);
  await assert.rejects(store.save(0, sample()), {name: 'ConflictError'});
});

test('a hosted page without IndexedDB never falls back to server persistence', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', () => assert.fail('Unexpected lab request'));
  const store = memoryStore(true);
  await assert.rejects(store.load(), /Browser memory unavailable/);
  await assert.rejects(store.save(0, sample()), /Browser memory unavailable/);
  assert.equal(fetch.mock.callCount(), 0);
});
