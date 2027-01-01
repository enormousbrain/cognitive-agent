import test from 'node:test';
import assert from 'node:assert/strict';
import {privateClient} from '../cognitive_agent/lab_web/private-client.mjs';

function demo() {
  const pending = new Map(), calls = [], lost = [];
  let time = 0, n = 0, conflict = false;
  const request = async (url, opts) => {
    assert.equal(url, '/api/lumen');
    assert.equal(opts.credentials,'same-origin');
    assert.equal(opts.cache, 'no-store');
    assert.equal(opts.redirect, 'error');
    const data = JSON.parse(opts.body);
    calls.push(data);
    const reply = (body, status = 200) => new Response(JSON.stringify(body), {status});
    if (data.action === 'session') return reply({enabled:true, email:'mira@example.invalid',account:'owner'});
    if (data.action === 'leave') {
      assert.equal(opts.keepalive,true);
      return reply({ok:true});
    }
    if (conflict) return reply({error:'stale'},409);
    const state = {revision:data.revision ?? 7,now:time / 1000,expires:75 + time / 1000};
    if (data.action === 'check') return reply({state:{...state, revision:8},decision:{action:'speak'}});
    if (['commit','edit','forget'].includes(data.action)) state.revision++;
    return reply(state);
  };
  const client = privateClient({
    onLost: e => lost.push(e), request, now: () => time,
    makeId: () => 'device-' + (++n),
    later: (f, ms) => { pending.set(f, time + ms); return f; },
    clear: f => pending.delete(f)
  });
  return {client, calls, lost, pending, race: () => { conflict = true; },
    async advance(ms) {
      time += ms;
      for (const [f, at] of pending) {
        if (at <= time) { pending.delete(f); f(); }
      }
      await new Promise(resolve => setImmediate(resolve));
    }};
}

test('one attachment serializes writes and never accepts browser-supplied identity or history', async () => {
  const {client, calls, pending} = demo();
  await assert.rejects(client.attach(), {code:'auth'});
  await client.session();
  await client.attach(true);
  const check = client.check(14);
  const receipt = client.commit({message:null, reply:'Did it work?', cut:false, revision:4, account:'other'});
  await Promise.all([check, receipt]);
  await client.turn({message:'Yes', history:false, turns:['untrusted'], model:'mock'});
  assert.equal(calls[1].allow,true);
  assert.deepEqual(calls.slice(2).map(x => x.revision), [7,8,9]);
  for (const call of calls.slice(1)) {
    assert.equal(call.account,'owner');
    assert.equal(call.device,'device-1');
    assert.equal(call.turns,undefined);
  }
  await client.leave();
  assert.equal(pending.size,0);
  await client.attach();
  assert.equal(calls.at(-1).allow,false);
  assert.equal(calls.at(-1).device,'device-2');
});

test('renew in the foreground, fail closed on conflicting write and never retry on another device', async () => {
  const {client, calls, pending, lost, advance, race} = demo();
  await client.session();
  await client.attach();
  await advance(24000);
  assert.equal(calls.at(-1).action, 'heartbeat');
  race();
  await assert.rejects(client.edit('1','corrected'), {code:'stale'});
  assert.equal(lost.length,1);
  assert.equal(pending.size,0);
  await assert.rejects(client.forget(), {code:'lost'});
  assert.equal(calls.at(-1).action,'edit');
});

test('a suspended tab cannot deliver or write after its local deadline', async () => {
  const {client, calls, lost, advance} = demo();
  await client.session();
  await client.attach(true);
  await advance(90000);
  await assert.rejects(client.check(15), {code:'lost'});
  assert.equal(lost.length, 1);
  assert.equal(calls.length, 2);
});
