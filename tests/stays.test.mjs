import test from "node:test";
import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {readFileSync} from "node:fs";
import {createStays, initiative, sharedMemories} from "../cognitive_agent/lab_web/stays.mjs";

const run = settings => JSON.parse(execFileSync("python3", ["-B", "-c",
  "import json,sys; from cognitive_agent.stays import evaluate; print(json.dumps(evaluate(json.load(sys.stdin))))"],
  {cwd:new URL("../",import.meta.url), input:JSON.stringify(settings)}));

test("a private thought never appears as a spoken question", () => {
  const decision = {reason:"Wait.", question:"Did you try it?"};
  for (const action of ["reflect", "wait", "hold"])
    assert.deepEqual(initiative({...decision, action}), {label:"Would stay quiet", line:"Wait."});
  assert.equal(initiative({...decision, action:"speak"}).line, "“Did you try it?”");
});

// A small DOM surface for exercising every stage with the real host projection.
class Element {
  children = [];
  style = {};
  dataset = {};
  textContent = "";
  append(child) { this.children.push(child); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(key, value) { this[key] = value; }
  get text() { return [this.textContent, ...this.children.map(child => child.text)].join(" "); }
}

function setup(t) {
  const html = readFileSync(new URL("../cognitive_agent/lab_web/studio.html", import.meta.url), "utf8");
  const controls = Object.fromEntries([...html.matchAll(/id="stays-([^"]+)"/g)].map(m => [m[1], new Element()]));
  controls.paths.value = "different";
  controls.story.value = "stage";
  controls.days.value = "3";
  controls.quiet.checked = false;
  controls.steps.children = Array.from({length:4}, () => new Element());
  const {document, fetch} = globalThis;
  t.after(() => { globalThis.document = document; globalThis.fetch = fetch; });
  globalThis.document = {getElementById:id => controls[id.slice(6)], createElement:() => new Element()};
  return {controls, lab:createStays()};
}

test("the same host projection drives all four stages, including the phone return", async t => {
  const {controls, lab} = setup(t);
  const sent = [];
  let data;
  globalThis.fetch = async (url, request) => {
    assert.equal(url, "/api/lumen");
    const settings = JSON.parse(request.body);
    sent.push(settings);
    data = run(settings);
    return {ok:true, json:async () => data};
  };

  await lab.open();
  assert.deepEqual(sent, [{op:"stays", paths:"different", days:3, story:"stage", quiet:false}]);
  assert.equal(controls.result.hidden, false);
  assert.equal(controls.steps.children[3]["aria-current"], "step");
  assert.equal(controls.quote.textContent, "“" + data.story + "”");
  for (const [index, e] of data.entities.entries()) {
    const card = controls.pair.children[index].text;
    assert.ok(card.includes(e.name));
    assert.ok(card.includes(e.before + " → " + e.after));
    assert.equal(e.decision.action, "speak");
    assert.ok(card.includes(e.decision.question));
    assert.equal(sharedMemories(e, 3).length, 1);
    assert.ok(card.includes(sharedMemories(e, 3)[0].text));
  }
  controls.steps.children[0].onclick();
  assert.ok(controls.pair.text.includes(data.entities[0].history[0]));
  controls.steps.children[1].onclick();
  assert.match(controls.pair.text, /Passed over/);
  controls.steps.children[2].onclick();
  assert.match(controls.pair.text, /32 of 40/);
  assert.equal(sent.length, 1);

  controls.quiet.checked = true;
  await controls.quiet.onchange();
  assert.match(controls.pair.text, /Would stay quiet/);
  assert.doesNotMatch(controls.pair.text, /Would ask/);
  controls.story.value = "garden";
  controls.days.value = "8";
  controls.paths.value = "swap";
  controls.quiet.checked = false;
  await controls.days.onchange();
  assert.deepEqual(sent[2], {op:"stays", paths:"swap", days:8, story:"garden", quiet:false});
  assert.match(controls.quote.textContent, /telescope/);
  assert.match(controls.pair.text, /Would stay quiet/);
});

test("a superseded or closed trial cannot overwrite a newer result", async t => {
  const {controls, lab} = setup(t);
  let release;
  globalThis.fetch = () => new Promise(resolve => { release = resolve; });
  const old = lab.open();
  globalThis.fetch = async () => ({ok:false});
  await controls.story.onchange();
  assert.equal(controls.retry.hidden, false);
  release({ok:true, json:async () => ({story:"Stale", entities:[]})});
  await old;
  assert.equal(controls.result.hidden, true);
  globalThis.fetch = () => new Promise(resolve => { release = resolve; });
  const last = controls.retry.onclick();
  lab.hide();
  release({ok:true, json:async () => ({story:"Closed", entities:[]})});
  await last;
  assert.equal(controls.lab.hidden, true);
  assert.equal(controls.result.hidden, true);
});
