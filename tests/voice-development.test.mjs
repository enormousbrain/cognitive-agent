import assert from 'node:assert/strict';
import test from 'node:test';
import {audition, decision, describe, evidence, original, plan, sample}
  from '../cognitive_agent/lab_web/voice-development.mjs';

const recipe = {preset:'Velvet', rate:1.25, ending:'falling', expression:'calmer'};
const take = {renderer:'Reference', measurement:{
  durationMs:1560, medianHz:118.4, range:4, finalChange:1, voiced:.65, pauseMs:0, brightness:.16
}};
const reply = 'What surprised you about the sound?';
const turn = () => ({message:'A song', reply, done:true, plan:plan({own:true, recipe, learn:true})});

test('saved speech survives a read-only visit, automatic follow-up and a local override', () => {
  assert.deepEqual(plan({own:true}), {...original, observe:false});
  assert.deepEqual(plan({own:true, recipe}), {...recipe, observe:false});
  assert.deepEqual(plan({own:true, recipe, learn:true, automatic:true}), {...recipe, observe:false});
  assert.deepEqual(plan({own:false, recipe, preset:'Giant', rate:1.6, learn:true}),
    {preset:'Giant', rate:1.6, observe:false});
  assert.equal(describe(recipe), 'Velvet · 1.25× · calmer · falling ending');
  assert.equal(turn().plan.observe, true);
});

test('one phrase with the most voiced time wins, no words, raw samples or custom fields leave', () => {
  const t = turn();
  sample(t, 'Some words.', {renderer:'Reference', measurement:{...take.measurement, voiced:.2}});
  sample(t, reply, {...take, measurement:{...take.measurement, extra:'sensitive'}, samples:[1]});
  sample(t, 'Short sentence.', {renderer:'Reference', measurement:{...take.measurement, durationMs:300}});
  assert.deepEqual(evidence(t, false), {version:1, recipe, renderer:'Reference', words:6, statement:false,
    heard:take.measurement});
  for (const fragment of ['What kind of', 'Do you know?', 'A clause,', 'I wonder…']) {
    const partial = turn();
    sample(partial, fragment, take);
    assert.equal(partial.observation.statement, false);
  }
  const statement = turn();
  sample(statement, 'A sound! ', take);
  assert.equal(statement.observation.statement, true);
});

test('cuts, automatic, muted, incomplete, opt-out and text-only turns never submit a measurement', () => {
  const t = turn();
  assert.equal(evidence(t, false), undefined);
  sample(t, reply, take);
  assert.equal(evidence(t, true), undefined);
  for (const patch of [{message:null}, {reply:'  '}, {muted:true}, {done:false}, {plan:plan({own:true})}])
    assert.equal(evidence({...t, ...patch}, false), undefined);
  const empty = turn();
  for (const invalid of [undefined, {}, {renderer:'Browser', measurement:take.measurement},
    ...[{medianHz:NaN}, {voiced:0}, {range:2.5}, {pauseMs:100}, {brightness:2}, {durationMs:5200}]
      .map(p => ({...take, measurement:{...take.measurement, ...p}}))]) sample(empty, reply, invalid);
  sample(empty, 'No '.repeat(41), take);
  assert.equal(evidence(empty, false), undefined);
});

test('auditions play a constant local phrase and can be cancelled while preparing', async () => {
  const plays = [], preparations = [];
  const audio = {prepare(...args) { preparations.push(args); }, speak(...args) { plays.push(args); }};
  const c = new AbortController();
  await audition(audio, original, c.signal);
  await audition(audio, recipe, c.signal);
  const third = audition(audio, original, c.signal);
  c.abort();
  await third;
  assert.equal(plays.length, 2);
  assert.equal(plays[0][0], plays[1][0]);
  assert.equal(plays[0][1], 'curious');
  assert.deepEqual(preparations[1], ['Velvet', 1.25, {observe:false, ending:'falling', expression:'calmer'}]);
  assert.ok(preparations.every(args => !args[2].observe));
});

test('the observer reports what changed and distinguishes a tentative reading', () => {
  assert.match(decision({last:null}), /Waiting/);
  assert.match(decision({last:{action:'considering'}}), /second/);
  assert.match(decision({last:{action:'kept'}}), /Kept/);
  const changed = decision({recipe, last:{action:'changed', recipe:original}});
  assert.equal(changed, 'Next reply · slower · calmer · falling endings');
});
