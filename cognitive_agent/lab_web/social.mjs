import {memoryStore} from './social-memory.mjs';
import {outcomes, people, percent, social} from './relationships.mjs';

const $ = id => document.getElementById(id);
const ids = Object.keys(people);
const patterns = {warm: 'Encouraging', mixed: 'Mixed', brusque: 'Often interrupts', warming: 'Warms up on day 16'};
const defaults = {mira: 'warm', rowan: 'mixed', theo: 'brusque'};
const metrics = {
  confidence: ['Social confidence', 'Confidence after each conversation. The dotted line marks the starting temperament.'],
  curiosity: ['Curiosity', 'The curiosity drive at the end of each encounter. Identical experiences can overlap.'],
  caution: ['Caution', 'Felt caution after the day’s exchange. A cut in playback raises it for that conversation.'],
  asked: ['Questions asked', 'Total follow-ups Lumen chose to ask, out of one opportunity per person per day.']
};
const actions = {speak: 'Ask', reflect: 'Reflect', hold: 'Hold', wait: 'Wait'};
const element = (tag, text) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
};
const decision = d => actions[d.action] + (d.retry ? ' ' + d.retry + 's' : '');
const decimal = n => (100 * n).toFixed(1) + '%';
let selected = 'mira', day = 30, timer, snapshot, store, profiles, run, savedDay, busy = true;
const metric = () => $('metric').value;
const value = n => metric() === 'asked' ? String(n) : percent(n);
const frame = id => run.people[id][day];

for (const id of ids) {
  const legend = element('span');
  legend.dataset.person = id;
  const current = element('b');
  current.id = 'current-' + id;
  legend.append(element('i'), people[id], current);
  $('legend').append(legend);
  const section = element('section');
  section.className = 'partner';
  section.dataset.person = id;
  const title = element('div');
  const settings = element('div');
  title.className = settings.className = 'row';
  const name = element('h3');
  name.append(element('i'), people[id]);
  const stat = element('strong');
  stat.id = 'pct-' + id;
  title.append(name, stat);
  const pattern = element('select');
  pattern.id = 'pattern-' + id;
  pattern.disabled = true;
  pattern.setAttribute('aria-label', people[id] + ' response pattern');
  for (const [key, label] of Object.entries(patterns)) pattern.add(new Option(label, key));
  pattern.value = defaults[id];
  pattern.onchange = () => { selected = id; simulate(); };
  const action = element('span');
  action.id = 'action-' + id;
  settings.append(pattern, action);
  section.append(title, settings);
  $('people').append(section);

  const tab = element('button');
  tab.dataset.person = id;
  tab.append(element('i'), people[id]);
  tab.onclick = () => { selected = id; render(); };
  $('tabs').append(tab);
}

function chart() {
  if (!run) return;
  const svg = $('chart');
  const w = svg.clientWidth || 440, h = svg.clientHeight || 220;
  svg.textContent = '';
  svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
  const key = metric();
  const x = d => 40 + (w - 53) * d / 30;
  const y = n => 12 + (h - 47) * (1 - n / (key === 'asked' ? 30 : 1));
  function draw(tag, attrs, label) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (label !== undefined) node.textContent = label;
    svg.append(node);
  }
  for (const n of key === 'asked' ? [0, 10, 20, 30] : [0, .25, .5, .75, 1]) {
    draw('line', {x1:x(0), y1:y(n), x2:x(30), y2:y(n), stroke:'#2b3b4a'});
    draw('text', {x:32, y:y(n)+4, 'text-anchor':'end'}, value(n));
  }
  for (let d = 0; d <= 30; d += w < 360 ? 10 : 5) {
    draw('text', {x:x(d), y:h-9, 'text-anchor':'middle'}, d);
  }
  if (key === 'confidence') {
    const base = y(profiles[$('profile').value].confidence);
    draw('line', {x1:x(0), x2:x(30), y1:base, y2:base, stroke:'#8396a8', 'stroke-dasharray':'3 5'});
  }
  draw('line', {x1:x(day), x2:x(day), y1:4, y2:y(0), stroke:'#7e96ad'});
  // Draw the inspected person last so coincident lines can be examined one at a time.
  for (const id of [...ids.filter(id => id !== selected), selected]) {
    const color = getComputedStyle(document.documentElement).getPropertyValue('--' + id).trim();
    const series = run.people[id];
    const points = frames => frames.map(f => x(f.day) + ',' + y(f[key])).join(' ');
    const style = {fill:'none', stroke:color, 'stroke-linejoin':'round', 'stroke-width':id === selected ? 3 : 2};
    draw('polyline', {...style, points:points(series.slice(day)), opacity:.22});
    draw('polyline', {...style, points:points(series.slice(0, day+1))});
    draw('circle', {cx:x(day), cy:y(frame(id)[key]), r:id === selected ? 5 : 4, fill:color, stroke:'#111b27', 'stroke-width':2});
  }
}

function details() {
  const area = $('details'), f = frame(selected), probe = f.probe;
  area.textContent = '';
  area.dataset.person = selected;
  for (const tab of $('tabs').children) tab.setAttribute('aria-pressed', String(tab.dataset.person === selected));
  $('stamp').textContent = day ? 'Day ' + day + ' · ' + f.pause + 's pause' : 'Before the first encounter';
  function column(title, main, text) {
    const box = element('section');
    box.append(element('h3', title), element('strong', main), element('p', text));
    area.append(box);
  }
  const name = people[selected];
  column('Today’s encounter', f.outcome ? outcomes[f.outcome] : day ? 'No question' : 'Starting point',
    f.question ? 'Lumen asked “' + f.question + '” ' + name + ' replied “' + f.response + '”' : day ? (f.decision === 'wait'
      ? 'The pause ended before Lumen’s ' + f.delay + 's minimum. No feedback was recorded.'
      : 'Lumen kept its question private. No feedback was recorded.')
      : name + ' has ' + f.sessions + ' saved sessions with Lumen.');
  column('Confidence with ' + name, day ? decimal(f.before) + ' → ' + decimal(f.confidence) : decimal(f.confidence),
    (day ? f.asked + (f.asked === 1 ? ' question' : ' questions') + ' in ' + day + (day === 1 ? ' day' : ' days') + ' · ' : '') +
      f.evidence.toFixed(2) + ' weighted observations, including prior sessions.');
  column('Next 12-second pause', decision(probe), probe.reason);
}

function render() {
  if (!run) return;
  $('day').value = day;
  $('day').style.setProperty('--fill', day * 100 / 30 + '%');
  $('position').textContent = 'Day ' + day + ' / 30';
  $('metric-name').textContent = metrics[metric()][0];
  $('metric-note').textContent = metrics[metric()][1];
  for (const id of ids) {
    const f = frame(id);
    $('current-' + id).textContent = value(f[metric()]);
    $('pct-' + id).textContent = percent(f.confidence);
    $('action-' + id).textContent = decision(f.probe);
  }
  chart();
  details();
  controls();
}

function saved() {
  const area = $('saved');
  area.textContent = '';
  for (const id of ids) {
    const stats = run.summary[id];
    const group = element('section');
    group.dataset.person = id;
    group.append(element('h3', people[id] + ' · ' + stats.sessions + (stats.sessions === 1 ? ' saved session' : ' saved sessions')),
      element('strong', decimal(stats.confidence) + ' Balanced'));
    if (stats.sessions) {
      const list = element('details'), items = element('ol');
      items.reversed = true;
      const sessions = snapshot.memory.people[id];
      for (let i = sessions.length - 1; i >= 0; i--) {
        const description = sessions[i].map(key => outcomes[key]).join(', ') || 'No question';
        items.append(element('li', decimal(run.history[id][i]) + ' · ' + description));
      }
      list.append(element('summary', 'Saved reactions'), items);
      group.append(list);
    }
    const link = element('a', 'Talk as ' + people[id] + ' ↗');
    link.href = '/talk#' + id;
    link.target = '_blank';
    link.rel = 'noopener';
    if (store) group.append(link);
    area.append(group);
  }
}

function controls() {
  $('trial').setAttribute('aria-busy', String(busy));
  const disabled = busy || !run;
  for (const id of ['day','play','profile','metric','restart','forget']) $(id).disabled = disabled;
  for (const id of ids) $('pattern-' + id).disabled = disabled;
  $('save').disabled = disabled || !store || !day || !!savedDay || !!timer;
  $('save').textContent = savedDay ? 'Saved through day ' + savedDay : 'Remember through day ' + day;
  $('forget').hidden = !snapshot?.memory;
  $('restart').hidden = !savedDay;
  $('reload').disabled = busy;
}

function stop() {
  clearInterval(timer);
  timer = null;
  $('play').textContent = 'Play';
  controls();
}

function error(e) {
  $('error').hidden = false;
  $('error').textContent = e.message;
}
function request(days) {
  const patterns = Object.fromEntries(ids.map(id => [id, $('pattern-' + id).value]));
  return social({kind:'simulate', profile:$('profile').value, patterns, memory:snapshot.memory, days});
}

async function simulate(position = 30) {
  stop();
  busy = true;
  controls();
  try {
    run = await request(0);
    day = position;
    savedDay = null;
    $('notice').textContent = !store ? 'Memory unavailable. You can still preview this experiment.' : snapshot.memory
      ? 'Day 0 uses saved experience. Playing or scrubbing never writes to memory.'
      : 'This is a preview. Save a day to bring the experience into Talk to Lumen.';
    render();
    saved();
  } catch (e) {
    run = null;
    error(e);
  } finally {
    busy = false;
    controls();
  }
}

async function load() {
  stop();
  busy = true;
  controls();
  $('error').hidden = true;
  try {
    const response = await fetch('/api/lumen');
    if (!response.ok) throw Error('Could not reach the lab.');
    const config = await response.json();
    profiles = config.profiles;
    $('home').href = config.hosted ? '/talk' : '/';
    $('storage').textContent = (config.hosted ? 'This browser on this preview URL' : 'Local lab database') +
      ' · Only reaction labels are saved. Choosing a person in Talk enables automatic feedback saving.';
    store = memoryStore(config.hosted);
    snapshot = await store.load();
  } catch (e) {
    error(e);
    store = null;
    snapshot = {revision:0, memory:null};
    if (!profiles) { busy = false; controls(); return; }
  }
  await simulate(snapshot.memory ? 0 : 30);
}

$('profile').onchange = () => simulate();
$('metric').onchange = render;
$('day').oninput = () => { stop(); day = Number($('day').value); render(); };
$('plot').onclick = e => {
  if (!run || busy) return;
  stop();
  const rect = $('chart').getBoundingClientRect();
  day = Math.min(30, Math.max(0, Math.round(30 * (e.clientX - rect.left - 40) / (rect.width - 53))));
  render();
};
$('play').onclick = () => {
  if (timer) return stop();
  if (day === 30) day = 0;
  $('play').textContent = 'Pause';
  timer = setInterval(() => { day++; if (day === 30) stop(); render(); }, 600);
  render();
};
$('save').onclick = async () => {
  busy = true;
  controls();
  $('notice').textContent = 'Saving through day ' + day + '…';
  try {
    const update = await request(day);
    snapshot = await store.save(snapshot.revision, update.memory);
    savedDay = day;
    run.summary = update.summary;
    run.history = update.history;
    saved();
    $('notice').textContent = 'Saved for all three people. Talk as someone below or preview a new month from this point.';
  } catch (e) {
    $('notice').textContent = 'Nothing was saved. ' + e.message;
  } finally {
    busy = false;
    controls();
  }
};
$('reload').onclick = load;
$('restart').onclick = () => simulate(0);
$('forget').onclick = () => { stop(); $('confirm').showModal(); };
$('confirm').onclose = async () => {
  if ($('confirm').returnValue !== 'erase') return;
  $('confirm').returnValue = '';
  busy = true;
  controls();
  try {
    snapshot = await store.delete(snapshot.revision);
    await simulate(0);
    $('notice').textContent = 'All saved relationships cleared. Lumen is starting fresh.';
  } catch (e) {
    error(e);
    busy = false;
    controls();
  }
};
new ResizeObserver(chart).observe($('plot'));
load();
