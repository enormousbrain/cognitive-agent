import {continuityStore} from './continuity-store.mjs';
import {handoffClock} from './handoff-clock.mjs';
import {memoryStore} from './social-memory.mjs';
import {people, percent, social} from './relationships.mjs';

const $ = id => document.getElementById(id);
const option = (id, value) => { $(id).value = value; };
const node = (tag, text, cls = '') => {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
};
const settings = ['story','person','profile','prior'];
const arrival = ['identity','audience','days','style'];
let hosted, store, saved, journal, view, run = false, busy = false, fault = false;
const active = () => !document.hidden && document.hasFocus();
const clock = handoffClock({
  active: () => active() && run,
  progress(second, target) {
    $('progress').firstElementChild.style.width = (100 * second / target) + '%';
    $('phone-note').textContent = second + 's of quiet · checking at ' + target + 's · 4× speed';
  },
  check: event => update(event, true)
});

function stop() {
  run = false;
  clock.stop();
}
function fail(error) {
  stop();
  fault = true;
  $('error').hidden = false;
  $('error').textContent = error.message + ' Reload the trial to continue.';
  for (const id of ['opening','dialogue','actions','signals','terms','reason','origin','recognition']) $(id).textContent = '';
  $('phone').classList.remove('running');
  $('presence').hidden = false;
  $('progress').hidden = true;
  $('phone-title').textContent = 'Trial paused';
  $('phone-note').textContent = '';
  $('badge').textContent = 'Paused';
  $('saved').textContent = 'Could not confirm the current trial.';
  $('breakdown').hidden = $('comparison').hidden = true;
  $('week').textContent = $('compare-note').textContent = '';
}
function controls() {
  const disabled = busy || fault || !view;
  const opening = view?.phase === 'opening';
  const frozen = !!saved?.journal;
  const full = journal?.events.length >= 24;
  for (const id of settings) $(id).disabled = disabled || frozen;
  for (const id of arrival) $(id).disabled = disabled || !opening;
  $('keep').disabled = disabled || frozen;
  $('handoff').disabled = disabled || !opening;
  $('reset').hidden = !frozen;
  $('reset').disabled = busy || !frozen;
  $('reload').disabled = busy;
  $('revoke').hidden = !frozen || ['resolved','closed','revoked'].includes(view?.phase);
  $('revoke').disabled = disabled || full;
  for (const button of $('actions').children) button.disabled = disabled || full;
  if (full) $('saved').textContent = 'Trial limit reached. Choose New trial to start over.';
}

async function request(input, event) {
  const res = await fetch('/api/lumen', {method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({op:'continuity', journal:input, event})});
  if (!res.ok) throw Error('The trial could not be replayed.');
  return res.json();
}

async function opening() {
  const person = $('person').value;
  let adjustment = 0;
  if ($('prior').checked) {
    const {memory} = await memoryStore(hosted).load();
    if (memory) {
      const subset = {version:1, people:{mira:[], rowan:[], theo:[], [person]:memory.people[person]}};
      const {summary} = await social({kind:'summary', memory:subset});
      adjustment = summary[person].adjustment;
    }
  }
  return {version:1, story:$('story').value, person, profile:$('profile').value, adjustment, events:[]};
}

function message(container, item, person) {
  const line = node('div', '', 'message ' + item.speaker);
  line.append(node('span', item.speaker === 'person' ? people[person] : 'Lumen'), node('p', item.text));
  container.append(line);
}
const phases = {
  opening: ['Open thread', 'Waiting for a return', 'Run the handoff to see what Lumen does when the phone connects.'],
  unverified: ['Identity check', 'Who’s there?', 'Simulate verifying a profile. Familiarity alone cannot unlock a conversation.'],
  other: ['Different person', 'A different account', 'The earlier conversation belongs to someone else. Switch accounts to retry.'],
  shared: ['Shared space', 'Waiting for privacy', 'The person matches, but someone else could see the screen.'],
  ready: ['Recognized', '', 'The phone is connected. No new message has been sent.'],
  waiting: ['Waiting', 'Giving you a moment', 'The thread is still open.'],
  asked: ['Initiative', '', ''],
  deferred: ['Still open', '', ''],
  resolved: ['Resolved', '', ''],
  closed: ['Closed', '', ''],
  quiet: ['Quiet requested', 'Lumen will stay quiet', 'The request overrides the initiative score.'],
  revoked: ['Access revoked', 'Recall disabled', 'No device can resume this episode. New trial clears the saved history.'],
  reflect: ['Reflect', 'Lumen kept it private', 'The pause alone won’t make this question worth asking.']
};
function action(text, event, primary = false) {
  const button = node('button', text, primary ? 'primary' : '');
  button.onclick = () => typeof event === 'function' ? event() : update(event);
  $('actions').append(button);
}
function renderPhone() {
  const {phone, phase, day} = view;
  const [, title, note] = phases[phase];
  const thread = $('dialogue');
  const buttons = $('actions');
  thread.textContent = buttons.textContent = '';
  buttons.className = '';
  $('phone').classList.toggle('running', run);
  $('presence').hidden = !!phone.question;
  $('progress').hidden = !run;
  $('return-day').textContent = 'Day ' + (day || $('days').value);
  $('phone-title').textContent = phase === 'ready' ? 'Lumen recognizes ' + people[phone.person] : title;
  $('phone-note').textContent = note;
  const named = phone.person ? people[phone.person] + ' · Verified' : phone.verification === 'mismatch'
    ? 'Conflicting identity cues' : 'Familiar cue · Unverified';
  $('recognition').textContent = day ? named + (phone.privacy === 'private' ? ' · Private' : ' · Shared room')
    : 'Second device · Not connected';
  if (phone.question) {
    message(thread, {speaker:'lumen',text:phone.question}, phone.person);
    for (const item of phone.messages) message(thread, item, phone.person);
    buttons.className = 'replies';
    for (const [key, text] of Object.entries(phone.choices)) action(text, ['answer',key]);
  }
  if (phase === 'unverified' || phase === 'other') {
    for (const [id, name] of Object.entries(people)) {
      if (phone.person !== id) action('Verify as ' + name, ['verify', id]);
    }
  } else if (phase === 'shared') {
    action('Move somewhere private', ['private'], true);
  } else if (view.lease) {
    if (!run) {
      $('phone-title').textContent = 'Return paused';
      $('phone-note').textContent = 'Resume the simulated pause to let Lumen decide.';
      action('Resume', () => { run = true; render(); }, true);
    }
    action('Stay quiet', ['quiet']);
  } else if (['deferred','reflect'].includes(phase) && day < 7) {
    action('Return on day ' + (day+1), ['arrive',day+1,phone.person,'verified','private',$('style').value]);
  }
}

// A score just below the cutoff must never appear to meet it after rounding.
function showScore(score, threshold) {
  const rounded = score.toFixed(3);
  return score < threshold && Number(rounded) >= threshold ? '<' + rounded : rounded;
}

function observe() {
  const {phase, elapsed, inspection, laptop} = view;
  $('badge').textContent = phases[phase][0];
  const reason = {
    opening: 'The project is unfinished. Lumen has no result yet. Time away adds no evidence.',
    ready: 'Same verified person, private device. The days apart do not count as a conversational pause.',
    asked: 'Lumen initiated a follow-up after ' + elapsed + ' seconds of quiet. No new message was needed.',
    resolved: 'Lumen received an update. The episode is settled and cannot prompt a second question.',
    closed: 'The person asked to drop this topic. The unfinished question is closed.',
    deferred: 'The result is still unknown. Lumen can reconsider on a later day.'
  };
  if (phase === 'reflect' && inspection?.alternatives) {
    const best = showScore(inspection.alternatives[view.day - 1].score, inspection.threshold);
    reason.reflect = 'At ' + elapsed + 's, Lumen decided to stay quiet. Even after ' + inspection.delay +
      's, the score would only reach ' + best + '.';
  }
  $('reason').textContent = reason[phase] || inspection?.reason || phases[phase][2];
  const signals = $('signals');
  signals.textContent = $('terms').textContent = '';
  $('breakdown').hidden = !inspection;
  $('comparison').hidden = !inspection?.alternatives;
  $('week').textContent = $('compare-note').textContent = '';
  if (inspection?.alternatives) {
    $('compare-note').textContent = 'What if the first return were on a different day? Each score uses ' +
      inspection.delay + 's of quiet.';
    for (const {day, ask, score} of inspection.alternatives) {
      const cell = node('div', 'Day ' + day, ask ? 'ask' : '');
      if (day === view.day) cell.setAttribute('aria-current', 'true');
      cell.append(node('strong', ask ? 'Ask' : 'Quiet'), node('span', showScore(score, inspection.threshold)));
      $('week').append(cell);
    }
  }
  if (!laptop) return;
  function item(label, value) {
    const box = node('div', label);
    box.append(node('strong', value));
    signals.append(box);
  }
  if (!inspection) {
    item('Entity', 'Lumen');
    item('Episode', laptop.title);
    item('Access', phase === 'opening' ? 'Laptop only' : 'Phone only');
    item('Social adjustment', (journal.adjustment > 0 ? '+' : '') + percent(journal.adjustment));
    return;
  }
  item('Remaining interest', percent(inspection.interest));
  item('Social confidence', percent(inspection.confidence));
  item('Minimum pause', inspection.delay + 's');
  item('Score / threshold', showScore(inspection.score, inspection.threshold) + ' / ' + inspection.threshold.toFixed(3));
  const entries = [['Entity',inspection.name],['Active goal',inspection.goal || 'No open goal'],
    ['Curiosity drive',percent(inspection.curiosity)],['Information gap',percent(inspection.gap)]];
  for (const [term, weight] of Object.entries(inspection.terms)) {
    entries.push([term, (weight >= 0 ? '+' : '') + weight.toFixed(5)]);
  }
  for (const [key, value] of entries) {
    const label = node('span', key);
    label.append(node('b', value));
    $('terms').append(label);
  }
}

function render() {
  const {phase, laptop, day} = view;
  const started = phase !== 'opening';
  document.body.classList.toggle('returning', started);
  $('setup').hidden = started;
  $('origin').textContent = laptop ? people[laptop.person] + ' · ' + (day ? 'Laptop disconnected' : 'Original conversation')
    : 'Laptop disconnected';
  $('opening').textContent = '';
  if (laptop) {
    for (const item of laptop.messages) message($('opening'), item, laptop.person);
  } else {
    $('opening').append(node('p', 'This conversation is private.'));
  }
  if (journal.events.length >= 24) stop();
  renderPhone();
  observe();
  const medium = hosted ? 'this browser on this preview URL' : 'the local lab database';
  $('saved').textContent = saved.journal ? 'Saved in ' + medium + ' · Revision ' + saved.revision
    : 'Synthetic trial · Running the handoff saves the episode in ' + medium + '.';
  controls();
  if (run) clock.start(view);
}

// Commit a single transition before showing it. A second tab must reload
// if the journal changed while its decision was being evaluated.
async function update(event, automatic = false) {
  if (busy || fault) return;
  if (!automatic) stop();
  busy = true;
  controls();
  try {
    const next = await request(journal, event);
    if (automatic && (!run || !active())) {
      stop();
      return;
    }
    const proposal = event ? {...journal, events:[...journal.events, event]} : journal;
    saved = await store.save(saved.revision, proposal);
    const interrupted = automatic && (!active() || !run);
    journal = saved.journal;
    view = next;
    run = !!view.lease && active() && (!automatic || run);
    if (event?.[0] === 'arrive') $('options').open = false;
    // A focus change during a storage transaction cannot undo that commit.
    // Leave it as history and require a reload to inspect the result.
    if (interrupted && next.phase === 'asked') {
      fail(Error('The decision finished while the page was inactive.'));
    }
  } catch (error) {
    fail(error);
  } finally {
    busy = false;
    if (!fault) {
      render();
      if (event?.[0] === 'arrive' && $('phone').getBoundingClientRect().top < 0) {
        $('phone').scrollIntoView({block:'start'});
      }
    } else controls();
  }
}

async function load(reset = false) {
  stop();
  busy = true;
  fault = false;
  $('error').hidden = true;
  controls();
  try {
    if (!store) {
      const res = await fetch('/api/lumen');
      if (!res.ok) throw Error('Lab unavailable.');
      hosted = (await res.json()).hosted;
      if (hosted) $('home').href = '/talk';
      store = continuityStore(hosted);
    }
    saved = reset ? await store.delete(saved.revision) : await store.load();
    if (reset) $('prior').checked = false;
    journal = saved.journal || await opening();
    option('story', journal.story);
    option('person', journal.person);
    option('profile', journal.profile);
    if (saved.journal) $('prior').checked = journal.adjustment !== 0;
    for (const event of journal.events) if (event[0] === 'arrive') {
      option('days', event[1]);
      option('style', event[5]);
    }
    view = await request(journal, null);
    render();
  } catch (error) {
    fail(error);
  } finally {
    busy = false;
    controls();
  }
}

for (const id of settings) $(id).onchange = async () => {
  busy = true;
  controls();
  try {
    journal = await opening();
    view = await request(journal, null);
    render();
  } catch (error) {
    fail(error);
  } finally {
    busy = false;
    controls();
  }
};
$('days').onchange = () => { $('return-day').textContent = 'Day ' + $('days').value; };
$('handoff').onclick = () => {
  const id = $('identity').value;
  const verified = id === 'same' || id === 'different';
  const person = id === 'same' ? journal.person : Object.keys(people).find(person => person !== journal.person);
  update(['arrive',Number($('days').value),verified ? person : 'unknown',
    verified ? 'verified' : id,$('audience').value,$('style').value]);
};
$('keep').onclick = () => update(null);
$('revoke').onclick = () => update(['revoke']);
$('reload').onclick = () => load();
$('reset').onclick = () => {
  stop();
  if (!fault) render();
  $('erase').showModal();
};
$('erase').onclose = () => {
  if ($('erase').returnValue === 'yes') load(true);
  $('erase').returnValue = '';
};
function pause() {
  if (!run) return;
  stop();
  if (!busy) render();
}
window.addEventListener('blur', pause);
document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
window.addEventListener('pagehide', pause);
document.addEventListener('keydown', e => { if (e.key === 'Escape') pause(); });
load();
