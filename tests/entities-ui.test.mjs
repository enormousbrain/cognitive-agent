// Run the actual UI against loopback hosts and a synthetic beta account.
import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {webcrypto} from 'node:crypto';

class Element {
  children = [];
  style = {setProperty() {}};
  value = '';
  checked = false;
  append(...nodes) { this.children.push(...nodes); }
  add(option) { this.append(option); }
  replaceChildren(...nodes) { this.children = nodes; }
  set textContent(text) { this.text = String(text); this.replaceChildren(); }
  get textContent() { return (this.text || '') + this.children.map(c => c.textContent ?? c).join(''); }
  setAttribute(name,value) { this[name] = value; }
  removeAttribute(name) { delete this[name]; }
  reset() {}
  focus() {}
}

async function openConsole(t, hosted = false) {
  const tmp = mkdtempSync(join(tmpdir(),'entity-ui-'));
  const args = hosted ? ['-c', `
from http.server import ThreadingHTTPServer
from deploy.lumen import handler
with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
    print("http://127.0.0.1:%d" % server.server_port, flush=True)
    server.serve_forever()`] :
    ['-m','cognitive_agent.lab','--port','0','--developer-db',join(tmp,'test.sqlite3')];
  const child = spawn('python3',['-B',...args], {cwd:new URL('../',import.meta.url),
    env:{PATH:process.env.PATH, HOME:tmp}, stdio:['ignore','pipe','inherit']});
  t.after(async () => {
    if (child.exitCode === null && child.kill()) await once(child,'exit');
    rmSync(tmp,{force:true,recursive:true});
  });
  const [line] = await once(child.stdout,'data',{signal:AbortSignal.timeout(5000)});
  const origin = line.toString().match(/http:\/\/127\.0\.0\.1:\d+/)[0];
  const request = fetch;
  const html = hosted ? readFileSync(new URL('../cognitive_agent/lab_web/entities.html',import.meta.url),'utf8')
    : await (await request(origin+'/entities')).text();
  return mountConsole(t,html,origin,hosted);
}

async function mountConsole(t,html,origin,hosted,cloud) {
  const request = fetch;
  const elements = new Map([...html.matchAll(/<[^>]*\bid="([^"]+)"[^>]*>/g)].map(([tag,id]) =>
    [id,Object.assign(new Element(),{hidden:tag.includes('hidden')})]));
  const $ = id => elements.get(id);
  const panes = [...html.matchAll(/data-pane="([^"]+)"/g)].map(([,pane]) => ({dataset:{pane},
    setAttribute:Element.prototype.setAttribute}));
  const globals = {
    document:{getElementById:$,createElement:() => new Element(),addEventListener(){},
      querySelectorAll:() => panes, querySelector:() => new Element()},
    Option:class {}, addEventListener(){}, confirm:() => true, history:{replaceState(){}},
    location:new URL(origin+'/entities'),
    fetch:cloud ? () => assert.fail('Unexpected network request') :
      (path,options={}) => request(origin+path,{...options,headers:{...options.headers,
      Origin:hosted ? origin.replace('http:', 'https:') : origin}})
  };
  if (!globalThis.crypto) globals.crypto = webcrypto;
  for (const [key,value] of Object.entries(globals)) {
    const original = Object.getOwnPropertyDescriptor(globalThis,key);
    Object.defineProperty(globalThis,key,{configurable:true,value});
    t.after(() => original ? Object.defineProperty(globalThis,key,original) : delete globalThis[key]);
  }
  async function settle() {
    for (let i=0; $('main').inert && i<500; i++) await delay(10);
    assert.ok(!$('main').inert && !$('error').textContent, 'Console action must finish successfully');
  }
  async function submit(id) {
    await $(id).onsubmit({preventDefault(){}});
    await settle();
  }
  const {loadWorkspace} = await import('../cognitive_agent/lab_web/entities.mjs?hosted='+hosted);
  if (cloud) await loadWorkspace(cloud.user,cloud.post);
  await settle();
  return {$,settle,submit,integrate:() => panes.find(p => p.dataset.pane === 'integrate').onclick()};
}

test('invited developer creates a hosted entity and connects it without leaking the key', async t => {
  const html = execFileSync('python3',['-B','-c',`
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.build_entities import build
with TemporaryDirectory() as folder:
    build(Path(folder))
    print((Path(folder)/'public/console.html').read_text())`],
    {cwd:new URL('../',import.meta.url),encoding:'utf8'});
  const user = {id:'synthetic-account'}, id = 'a'.repeat(32), key = 'b'.repeat(32);
  const calls = [];
  const billing = {enabled:false,plan:'beta',review:false,checkout:false,portal:false};
  let item;
  async function post(body) {
    calls.push(body);
    switch (body.action) {
      case 'models': return {hosted:false,cloud:true,models:[{label:'mock',name:'Offline'}]};
      case 'billing': return {...billing};
      case 'usage': return {used:item?.used ?? 0,limit:100,count:item ? 1 : 0,capacity:3,plan:'beta'};
      case 'list': return {entities:[]};
      case 'create':
        item = {id,config:body.config,revision:1,keys:[],used:0,memory:{entries:[]}};
        return structuredClone(item);
      case 'turn': {
        const reply = 'Hello from Orbit.';
        item.used++;
        item.memory.entries.push({message:body.message,reply});
        item.receipt = {reply,delivery:'warm',intent:'chat',source:'offline',elapsed_ms:3};
        return structuredClone(item);
      }
      case 'issue':
        item.keys.push({id:key,label:body.label,scope:body.scope,used:0,revoked:false});
        return {key_id:key,token:'ebk_'+'t'.repeat(43)};
      case 'get': return structuredClone(item);
      default: throw Error('Unknown beta operation');
    }
  }
  const {$,submit,integrate} = await mountConsole(t,html,'https://enormousbrain.com','beta',{user,post});
  assert.equal($('empty').hidden,false);
  assert.equal($('allowance').hidden,false);
  assert.ok($('checkout').hidden && $('portal').hidden && $('review').hidden);
  assert.equal($('totals').textContent,'0 of 3 entities');
  assert.equal($('meter').max,100);
  await $('new').onclick();
  $('name').value = 'Orbit';
  await submit('profile');
  assert.equal($('title').textContent,'Orbit');
  assert.equal($('totals').textContent,'1 of 3 entities');
  $('message').value = 'Hello';
  await submit('chat');
  assert.match($('transcript').textContent,/Hello from Orbit/);
  assert.equal($('meter').value,1);
  assert.ok(calls.find(call => call.action === 'turn').request_id);
  integrate();
  assert.ok($('local-guide').hidden && $('local-run').hidden && !$('connections').hidden);
  $('grant').value = 'Test app';
  $('scope').value = 'read';
  await submit('issue');
  assert.ok(!$('secret').hidden && $('token').textContent.startsWith('ebk_'));
  assert.ok($('keys').textContent.includes('Test app'));
  assert.ok($('sample').textContent.includes('https://enormousbrain.com/entities/v1/' + id));
  assert.ok($('connections').textContent.includes(id));
  for (const node of ['keys','sample','connections','endpoint']) {
    assert.ok(!$(node).textContent.includes('ebk_'));
  }
  $('hide').onclick();
  assert.ok($('secret').hidden && !$('token').textContent);
  Object.assign(billing,{enabled:true,checkout:true});
  await $('refresh').onclick();
  assert.ok(!$('checkout').hidden && $('portal').hidden);
  Object.assign(billing,{checkout:false,portal:true,review:true});
  await $('refresh').onclick();
  assert.ok($('checkout').hidden && !$('portal').hidden && !$('review').hidden);
  billing.enabled = false;
  await $('refresh').onclick();
  assert.ok($('checkout').hidden && $('portal').hidden && $('review').hidden);
  assert.ok(calls.every(body => body.account === user.id));
  assert.ok(!calls.some(body => ['checkout','portal'].includes(body.action)));
});

test('local console creates isolated entities and shows a revocable integration key once', async t => {
  const {$,settle,submit,integrate} = await openConsole(t);
  assert.equal($('empty').hidden,false);
  for (const name of ['Sol','Nova']) {
    await $('new').onclick();
    $('name').value = name;
    await submit('profile');
    assert.equal($('title').textContent,name);
  }
  $('message').value = 'Call me Mira.';
  await submit('chat');
  assert.match($('transcript').textContent,/Mira/);
  integrate();
  assert.equal($('access').hidden,false);
  for (const client of ['Codex','Claude Code']) {
    $('client').value = client;
    $('client').onchange();
    assert.match($('template').textContent,/serve\.py/);
    assert.ok(!$('template').textContent.includes('ebk_'));
  }
  for (const grant of ['Sensor','Rover']) {
    $('grant').value = grant;
    $('scope').value = 'talk';
    await submit('issue');
    // Never pass a raw credential to assertion diagnostics.
    assert.ok(!$('secret').hidden && $('token').textContent.startsWith('ebk_'));
    assert.ok(!$('keys').textContent.includes('ebk_') && !$('sample').textContent.includes('ebk_'));
    if (grant === 'Sensor') {
      $('hide').onclick();
      assert.ok($('secret').hidden && !$('token').textContent);
      $('keys').children[0].children.at(-1).onclick();
      await settle();
      assert.equal($('keys').children.length,0);
    }
  }
  for (const slot of [0,1]) {
    $('roster').children[slot].onclick();
    await settle();
    assert.equal($('transcript').textContent.includes('Mira'),slot === 1);
    integrate();
    assert.ok($('secret').hidden && !$('token').textContent);
    assert.equal($('keys').children.length,slot);
  }
});

test('protected sandbox keeps chat in the tab and offers profile handoff without key management', async t => {
  const {$,submit,integrate} = await openConsole(t,true);
  assert.equal($('mode').textContent,'Sandbox');
  assert.equal($('title').textContent,'Sol');
  for (const text of ['Call me Mira.', 'What is my name?']) {
    $('message').value = text;
    await submit('chat');
  }
  assert.match($('transcript').children.at(-1).textContent,/Mira/);
  integrate();
  assert.ok($('access').hidden && !$('pilot').hidden);
  assert.ok($('link').hidden && $('secret').hidden);
});
