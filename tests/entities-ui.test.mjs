// Run the actual UI module against temporary loopback hosts. No providers or accounts.
import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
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
  replaceChildren() { this.children = []; }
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
  const elements = new Map([...html.matchAll(/id="([^"]+)"[^>]*>/g)].map(([tag,id]) =>
    [id,Object.assign(new Element(),{hidden:tag.includes('hidden')})]));
  const $ = id => elements.get(id);
  const panes = [...html.matchAll(/data-pane="([^"]+)"/g)].map(([,pane]) => ({dataset:{pane},
    setAttribute:Element.prototype.setAttribute}));
  const globals = {
    document:{getElementById:$,createElement:() => new Element(),addEventListener(){},
      querySelectorAll:() => panes, querySelector:() => new Element()},
    Option:class {}, addEventListener(){}, confirm:() => true, history:{replaceState(){}},
    location:new URL(origin+'/entities'),
    fetch:(path,options={}) => request(origin+path,{...options,headers:{...options.headers,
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
  await import('../cognitive_agent/lab_web/entities.mjs?hosted='+hosted);
  await settle();
  return {$,settle,submit,integrate:() => panes.find(p => p.dataset.pane === 'integrate').onclick()};
}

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
