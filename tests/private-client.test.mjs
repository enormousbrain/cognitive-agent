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
    if (['commit','edit','forget','reset_voice'].includes(data.action)) state.revision++;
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

test('send only numeric email codes, preserving leading zeroes and rejecting links locally', async () => {
  const calls = [], email = 'mira@example.invalid';
  const client = privateClient({request:async (url, opts) => {
    calls.push(JSON.parse(opts.body));
    return new Response(JSON.stringify({account:'owner', email}));
  }});
  for (const bad of ['https://example.invalid/auth/v1/verify?type=email&token=fixture',
    'http://localhost:3000/#access_token=fixture', '12345', '0'.repeat(13), '12345a', 123456]) {
    await assert.rejects(client.signIn(email, bad), {code:'code'});
  }
  assert.equal(calls.length, 0);
  for (const code of ['012345','12345678','0'.repeat(12)]) {
    await client.signIn(email,code);
    assert.deepEqual(calls.at(-1), {op:'private',action:'verify',email,code});
  }
});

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

test('voice observations travel only on complete ordinary receipts and reset uses the same lease', async () => {
  const {client, calls, lost, race} = demo();
  const voice = {
    version:1, renderer:'Reference', words:5, statement:true,
    recipe:{preset:'Velvet', rate:1.35, ending:'level', expression:'natural'},
    heard:{durationMs:1405, medianHz:124.1, range:2, finalChange:-1, voiced:.629, pauseMs:0, brightness:.1701}
  };
  const turn = {message:'Hello', reply:'Good to hear from you!', cut:false};
  await client.session();
  await client.attach();
  await client.turn({...turn, model:'mock', history:false, voice});
  await client.commit(turn);
  await client.commit({...turn, cut:true, voice});
  await client.commit({...turn, message:null, voice});
  await client.commit({...turn, reply:'', cut:true, voice});
  assert.ok(calls.every(call => !('voice' in call)));
  await Promise.all([client.commit({...turn, voice, account:'other', revision:0}), client.resetVoice()]);
  const claim = {op:'private', account:'owner', device:'device-1'};
  assert.deepEqual(calls.at(-2), {...claim, action:'commit', revision:11, ...turn, voice});
  assert.deepEqual(calls.at(-1), {...claim, action:'reset_voice', revision:12});
  race();
  await assert.rejects(client.resetVoice(), {code:'stale'});
  assert.equal(calls.at(-1).revision, 13);
  assert.equal(lost.length, 1);
  await assert.rejects(client.commit({...turn, voice}), {code:'lost'});
  assert.equal(calls.at(-1).action, 'reset_voice');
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

test('pagehide drains only the already-queued delivery before releasing the device', async () => {
  const calls = [];
  const state = {now:1, expires:76, revision:4};
  const client = privateClient({
    onLost: assert.fail, makeId: () => 'phone',
    request: async (url, options) => {
      const body = JSON.parse(options.body);
      calls.push({...body, keepalive: options.keepalive});
      return Response.json(body.action === 'session' ? {account:'owner'} :
        body.action === 'commit' ? {...state, revision:5} : state);
    }
  });
  await client.session();
  await client.attach(true);
  // Reproduce stop() and leave(true) before the first microtask runs.
  const cut = client.commit({message:null, reply:'How did', cut:true});
  const release = client.leave();
  const duplicate = client.leave();
  const late = client.commit({message:null, reply:'How did it go?', cut:false});
  await Promise.all([cut, release, duplicate, assert.rejects(late, {code:'lost'})]);
  assert.deepEqual(calls.map(c => c.action), ['session','attach','commit','leave']);
  assert.deepEqual(calls.slice(2).map(c => c.keepalive), [true,true]);
  assert.equal(calls[2].reply, 'How did');
  assert.equal(calls[2].cut, true);
  assert.equal(calls[2].revision, 4);
  assert.equal(calls[2].device, calls[3].device);
});

test('leaving cancels an unstarted return check without reserving a question', async () => {
  const {client, calls, pending} = demo();
  await client.session();
  await client.attach(true);
  const check = client.check(14);
  await Promise.all([client.leave(), assert.rejects(check, {code:'lost'})]);
  assert.deepEqual(calls.map(c => c.action), ['session','attach','leave']);
  assert.equal(pending.size,0);
});

test('pin requests to the entity seen at enqueue time even across a queued Studio change', async () => {
  const calls = [], errors = [];
  const reply = data => new Response(JSON.stringify(data));
  let active = 'study-lumen', revision = 0;
  const request = async (url, opts) => {
    const data = JSON.parse(opts.body);
    calls.push(data);
    if (data.action === 'session') return reply({account:'owner'});
    if (data.action === 'leave') return reply({});
    if (data.action !== 'attach') {
      assert.equal(data.entity, active);
      assert.equal(data.revision, revision++);
    }
    if (data.action === 'create') active = 'first';
    if (data.action === 'select') active = data.target;
    if (data.action === 'remove') active = 'study-lumen';
    return reply({revision, now:1000, expires:1075, studio:{active}});
  };
  const api = privateClient({request, onLost:err=>errors.push(err), makeId:()=>'device'});
  await api.session();
  await api.attach(false);
  try {
    const settings = {voice:'Giant', model:'mock', rate:1.2};
    await api.create({name:'Sol', curiosity:.7, energy:.65, settings, entity:'other', memory:'bad'});
    assert.equal(calls.at(-1).entity,'study-lumen');
    assert.ok(!('memory' in calls.at(-1)));
    await api.configure({...settings, model:'gemini'});
    await api.retain(true);
    const claim = {op:'private', account:'owner', device:'device', entity:'first'};
    assert.deepEqual(calls.at(-1), {...claim, action:'retain', enabled:true, revision:2});
    await api.erase('7');
    assert.deepEqual(calls.at(-1), {...claim, action:'erase', source:'7', revision:3});
    const swap = api.select('study-lumen');
    const late = api.commit({message:'unplayed',reply:'stale',cut:false});
    const lateErase = api.erase('8');
    const lateOptIn = api.retain(true);
    await swap;
    await Promise.all([late, lateErase, lateOptIn].map(action => assert.rejects(action, {code:'stale'})));
    assert.ok(!calls.some(x=>x.action==='commit'));
    assert.deepEqual(calls.filter(c => ['retain','erase'].includes(c.action)).map(c => c.entity),
      ['first', 'first']);
    await api.select('first');
    await api.retain(false);
    assert.deepEqual(calls.at(-1), {...claim, action:'retain', enabled:false, revision:6});
    await api.remove();
    await api.forget();
    assert.equal(calls.at(-1).entity, 'study-lumen');
    assert.deepEqual(errors, []);
  } finally { await api.leave(); }
});
