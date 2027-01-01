import assert from 'node:assert/strict';
import test from 'node:test';
import {effectiveTraits, sessionWriter} from '../cognitive_agent/lab_web/relationships.mjs';

test('only the confidence trait changes and stays bounded', () => {
  const traits = {curiosity: .95, caution: .15, confidence: .90};
  assert.deepEqual(effectiveTraits(traits, .18), {...traits, confidence: 1});
  assert.equal(effectiveTraits({...traits, confidence: .1}, -.2).confidence, 0);
  assert.equal(traits.confidence, .9);
});

test('live saves replace one session and cannot read or change another person’s reactions', async () => {
  const memory = {version: 1, people: {mira: [['encouraged']], rowan: [['quiet']], theo: []}};
  const start = {revision: 5, memory};
  const writes = [];
  const store = {async save(revision, next) {
    assert.equal(revision, 5 + writes.length);
    writes.push(next);
    return {revision: revision + 1};
  }};
  const evaluate = async request => {
    assert.deepEqual(request.memory.people, {mira: [['encouraged']], rowan: [], theo: []});
    const outcomes = request.turns || [];
    const people = {...request.memory.people, mira: [...request.memory.people.mira, outcomes]};
    return {summary: {mira: {sessions: request.kind === 'summary' ? 1 : 2}},
      memory: {version: 1, people}, outcomes};
  };
  const session = sessionWriter(store, 'mira', start, evaluate);
  assert.equal(await session.record([]), null);
  assert.equal(writes.length, 0);
  await session.record(['neutral']);
  await session.record(['neutral', 'interrupted']);
  assert.equal(writes.length, 2);
  assert.deepEqual(writes[1].people, {mira: [['encouraged'], ['neutral','interrupted']], rowan: [['quiet']], theo: []});
  assert.equal((await session.prior()).sessions, 1);
  assert.equal(memory.people.mira.length, 1);
});
