import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {renderGuide} from '../cognitive_agent/lab_web/connect.mjs';

class Element {
  constructor(tag) { this.tag = tag; }
  children = [];
  setAttribute(name, value) { this[name] = value; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  set textContent(text) { this.text = String(text); }
  get textContent() { return this.text || this.children.map(child => child.textContent).join(''); }
  find(tag) {
    if (tag === this.tag) return this;
    for (const child of this.children) {
      const result = child.find(tag);
      if (result) return result;
    }
  }
}

function mount(t, writer) {
  const dom = {document:{createElement:tag => new Element(tag)}, navigator:{clipboard:{writeText:writer}}};
  for (const [key,value] of Object.entries(dom)) {
    const prior = Object.getOwnPropertyDescriptor(globalThis,key);
    Object.defineProperty(globalThis,key,{configurable:true,value});
    t.after(() => prior ? Object.defineProperty(globalThis,key,prior) : delete globalThis[key]);
  }
  return new Element('div');
}

const id = 'a'.repeat(32);
const fixture = file => readFileSync(new URL('../examples/mcp/'+file,import.meta.url),'utf8').trim();

test('server examples embed only the active public ID and copy on demand', async t => {
  const writes = [], container = mount(t,text => writes.push(text));
  renderGuide(container,{id, get config() { throw Error('private'); }, get keys() { throw Error('private'); }});
  assert.match(container.find('pre').textContent,/client\.describe/);
  assert.ok(container.find('pre').textContent.includes(id));
  assert.deepEqual(writes,[]);
  const select = container.find('select');
  assert.equal(select.children.length,4);
  select.value = 'node';
  select.onchange();
  assert.ok(container.find('pre').textContent.includes('https://enormousbrain.com/entities/v1/' + id));
  assert.match(container.find('pre').textContent,/process\.env\.EB_API_KEY/);
  await container.find('button').onclick();
  assert.deepEqual(writes,[container.find('pre').textContent]);
  assert.equal(container.find('small').textContent,'Copied');
  renderGuide(container,{id:'b'.repeat(32)});
  assert.ok(!container.textContent.includes(id));
  renderGuide(container,{id:'bad" code'});
  assert.ok(!container.find('button'));
  assert.ok(!container.textContent.includes('bad'));
});

test('MCP setup mirrors both checked-in clients and supports manual copy', async t => {
  const container = mount(t,() => { throw Error('clipboard disabled'); });
  renderGuide(container,{id});
  const select = container.find('select');
  for (const [client,ext] of [['codex','toml'],['claude','json']]) {
    select.value = client;
    select.onchange();
    assert.equal(container.find('pre').textContent,fixture('hosted-'+client+'.'+ext));
    assert.ok(!container.textContent.includes(id));
    assert.match(container.find('a').href,/docs\/mcp\.md$/);
    assert.equal(container.find('small').textContent,'');
    await container.find('button').onclick();
    assert.match(container.find('small').textContent,/manually/);
  }
});
