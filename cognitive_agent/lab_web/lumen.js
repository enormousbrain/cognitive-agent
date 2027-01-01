import {relationships} from '/relationships.mjs';
import {createExperiment} from '/initiative.mjs';
import {createAudio} from '/lumen-audio.mjs';

const $ = id => document.getElementById(id);
const field = (tag, text, cls = '') => {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  return node;
};
const pad = n => String(n).padStart(2, '0');
const timestamp = s => [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60].map(pad).join(':');
const pct = amount => Math.round(amount * 100) + '%';
const now = () => Math.min(604800, offset + Math.floor((performance.now() - epoch) / 1000));
const warn = message => { $('warning').textContent = message; };
let config, active, listening = false, asking = false, lastView, ticket = 0;
let voiceRequest = 0, defaultVoice;
let turns = [], epoch = performance.now(), offset = 0, takePhrase;

function observe(view) {
  $('intent').textContent = view.intent;
  $('delivery').textContent = view.delivery;
  $('cause').textContent = view.cause;
  $('live').textContent = 'Live · ' + view.revision;
  for (const [key, amount] of Object.entries(view.signals)) {
    let item = $('signal-' + key);
    if (!item) {
      item = field('div', '', key);
      item.id = 'signal-' + key;
      item.append(field('span', key), field('b', ''), field('div', '', 'track'));
      item.lastChild.append(field('div', ''));
      $('signals').append(item);
    }
    const change = Math.round(100 * (amount - (lastView?.signals[key] ?? amount)));
    item.children[1].textContent = pct(amount);
    item.lastChild.firstChild.style.width = pct(amount);
    if (change || !lastView) {
      item.dataset.delta = change ? (change > 0 ? '+' : '-') + Math.abs(change) : '';
      item.title = change ? 'Last change in points: ' + change : '';
    }
  }
  const open = Array.from($('goals').querySelectorAll('details[open]'), node => node.dataset.key);
  $('goals').textContent = '';
  for (const goal of view.goals) {
    const row = field('details', '', goal.id === view.selected ? 'selected' : '');
    row.dataset.key = goal.id;
    row.open = open.includes(goal.id);
    const label = field('summary', goal.label);
    label.append(field('b', goal.eligible ? goal.score.toFixed(3) : 'Paused'));
    row.append(label);
    const terms = Object.entries(goal.terms).filter(([, n]) => n !== 0);
    row.append(field('p', terms.map(([key, n]) => key + ' ' + (n > 0 ? '+' : '') + n.toFixed(3)).join(' · ')));
    $('goals').append(row);
  }
  const clear = (id, empty) => {
    $(id).textContent = '';
    if (!view[id].length) $(id).append(field('p', empty));
  };
  clear('expectations', 'No follow-up expected.');
  for (const e of view.expectations) {
    $('expectations').append(field('strong', e.label + ' · ' + e.status),
      field('p', timestamp(e.start) + ' – ' + timestamp(e.end)));
  }
  clear('interests', 'Topics will appear as you talk.');
  for (const topic of view.interests) {
    $('interests').append(field('strong', topic.label + ' · ' + pct(topic.interest) + ' ' + topic.status),
      field('p', topic.question), field('small', 'Belief ' + pct(topic.belief) + ' · Evidence ' + topic.mass.toFixed(2)
        + ' · Gap ' + pct(topic.gap) + ' · Conflict ' + pct(topic.conflict)));
  }
  clear('reflections', 'No reflections yet.');
  for (const entry of view.reflections.slice().reverse()) {
    $('reflections').append(field('p', timestamp(entry.at) + '   ' + entry.label));
  }
  lastView = view;
}

function controls() {
  if (!config) return;
  const full = turns.length >= config.limit;
  const status = active ? active.status : asking ? 'Starting microphone…' : listening ? 'Listening' : 'Ready';
  $('status').textContent = full ? 'Session full · start a new session' : status + (listening && active ? ' · Mic on' : '');
  document.body.classList.toggle('started', !!(active || turns.length));
  $('starters').hidden = !!(active || turns.length);
  $('cut').hidden = !active;
  $('mic').setAttribute('aria-pressed', String(listening || asking));
  $('mic').title = listening || asking ? 'Stop microphone' : 'Start microphone';
  $('mic').setAttribute('aria-label', $('mic').title);
  memory.lock(!!(active || asking || listening || turns.length));
  for (const key of ['mic', 'send', 'message']) $(key).disabled = full || memory.busy;
  for (const button of $('starters').children) button.disabled = memory.busy;
  experiment.showProfile();
  for (const key of ['voice', 'speed', 'sound', 'model', 'history']) $(key).disabled = !!active;
  $('service').disabled = listening || asking;
  $('minutes').disabled = !!active || now() > 604200;
  $('day').disabled = !!active || now() > 518400;
  $('clock').textContent = timestamp(now());
  $('reset').disabled = false;
  $('compare').disabled = !!active || memory.busy;
  $('initiative').disabled = full || memory.busy;
  if (full) experiment.suspend();
  const remote = config.models.find(m => m.label === $('model').value)?.remote;
  $('privacy').textContent = 'Synthetic examples only. ' +
    (config.hosted ? 'This tab sends its session to the preview. ' : 'Session replay runs locally. ') +
    (remote ? 'Model receives your message, a public cue' + ($('history').checked ? ' and recent turns.' : '.')
      : 'Offline replies use rules.');
}

async function post(data, signal) {
  const body = JSON.stringify(data);
  if (new Blob([body]).size > 245000) throw Error('Session too large. Start a new session.');
  const res = await fetch('/api/lumen', {method: 'POST', headers: {'Content-Type': 'application/json'}, body, signal});
  if (!res.ok) throw Error('Lab request failed (' + res.status + '). Check the connection or start a new session.');
  return res;
}

async function refresh(seconds = 0) {
  if (active || !config) return;
  if (seconds) experiment.suspend();
  const id = ++ticket;
  offset = Math.min(offset + seconds, 604800);
  controls();
  try {
    const response = await post({op: 'view', turns, now: now()});
    const record = await response.json();
    if (id === ticket) observe(record.view);
  } catch (error) {
    if (id === ticket) { $('live').textContent = 'Paused'; warn(error.message); }
  }
}

function finish(turn, cut, socialCut = false) {
  if (active !== turn) return;
  active = null;
  clearTimeout(turn.timeout);
  const reply = turn.reply.trim();
  turn.node.textContent = reply;
  if (cut) turn.node.append(field('small', 'Interrupted'));
  if (turn.accepted) {
    const input = turn.initiative || {message: turn.message};
    // Blur, settings and permission changes can stop playback without
    // telling us anything about the person. Keep this fact through replay.
    const cancellation = cut && turn.initiative && !socialCut ? {cancelled: true} : {};
    turns.push({...input, ...cancellation, at: turn.at, done: now(), reply, cut});
    memory.record(turns);
  }
  if (turn.initiative && cut) experiment.status('Follow-up interrupted');
  if (turn.accepted && !turn.initiative && !cut) {
    $('initiative-observation').hidden = true;
    experiment.arm();
  }
  if (turns.length >= config.limit) audio.stopMic();
  controls();
  refresh();
}

function interrupt(socialCut = false) {
  if (!active) return;
  const turn = active;
  // Stop samples the playback clock one last time before invalidating callbacks.
  audio.stop();
  turn.controller.abort();
  finish(turn, true, socialCut);
}

const memory = relationships(controls);
const experiment = createExperiment({
  memory,
  post, getTurns: () => turns, time: now,
  allowed: () => config && !active && !asking && !document.hidden && document.hasFocus()
    && $('options').hidden && !$('message').value && !$('draft').textContent
    && turns.length > 0 && turns.length < config.limit && now() < 604800,
  deliver: initiate,
  interrupt: () => { if (active?.initiative) interrupt(); },
  stopMic: () => audio.stopMic()
});

const audio = createAudio({
  onActivity: () => {
    experiment.activity();
    if (active?.initiative && active.status !== 'Speaking') interrupt();
  },
  onDraft: text => {
    if (text) experiment.activity();
    $('draft').textContent = text;
  },
  onTurn: text => send(text),
  onStopCommand: experiment.disable,
  onInterrupt: socialCut => { experiment.suspend(); interrupt(socialCut); },
  onError: warn,
  onMic: on => { listening = on; asking = false; controls(); }
});

function prepareVoice() {
  const request = ++voiceRequest;
  if (!$('sound').checked) return Promise.resolve(false);
  return audio.prepare($('voice').value, Number($('speed').value)).then(info => {
    if (info && request === voiceRequest) {
      $('engine').textContent = info.renderer + ' voice';
      $('renderer').textContent = info.renderer === 'Chimera'
        ? (info.dictionary ? 'Pronunciation dictionary loaded' : 'Spelling rules only')
        : 'Organism reference renderer';
      if (config.physical && info.renderer !== 'Chimera') {
        warn('Chimera couldn’t start. Using the reference voice.');
      }
    }
    return true;
  }, error => {
    if (request === voiceRequest && error.name !== 'AbortError') {
      $('sound').checked = false;
      warn(error.message + ' Continuing in text.');
    }
    return false;
  });
}

function bubble(label, text) {
  const line = field('div', '', label === 'You' ? 'you' : 'lumen');
  const body = field('p', text);
  line.append(field('small', label), body);
  $('log').append(line);
  $('log').scrollTop = $('log').scrollHeight;
  return body;
}

function display(turn, text) {
  if (active !== turn) return;
  const log = $('log');
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 48;
  turn.reply = text;
  turn.node.textContent = text;
  if (follow) log.scrollTop = log.scrollHeight;
}

function phrase(text, flush) {
  if (takePhrase) return takePhrase(text, flush, true);
  const match = text.match(/^[\s\S]*?[.!?](?=\s|$)/);
  if (match) return [match[0], text.slice(match[0].length).trimStart()];
  return flush && text.trim() ? [text, ''] : null;
}

function queue(turn, flush) {
  while (turn.pending.trim()) {
    const part = phrase(turn.pending, flush);
    if (!part) break;
    const [chunk, rest] = part;
    turn.pending = rest;
    if (!chunk.trim()) break;
    turn.playing = turn.playing.then(async () => {
      if (active !== turn || turn.textOnly) return;
      turn.status = 'Speaking';
      controls();
      const before = turn.reply ? turn.reply + ' ' : '';
      await audio.speak(chunk.trim(), turn.delivery, turn.controller.signal, heard => display(turn, before + heard));
    }).catch(error => {
      if (active !== turn) return;
      // A failed audio device still leaves a readable reply. A deliberate
      // interruption has already invalidated the turn and never takes this path.
      turn.textOnly = true;
      turn.pending = '';
      $('sound').checked = false;
      turn.status = 'Replying';
      controls();
      display(turn, turn.received);
      warn(error.message + ' Continuing in text.');
    });
  }
}

async function* frames(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      const lines = (buffer + decoder.decode(value, {stream: true})).split('\n');
      buffer = lines.pop();
      for (const line of lines) if (line) yield JSON.parse(line);
    }
  } finally {
    reader.releaseLock();
  }
}

async function initiate(data) {
  ++ticket;
  const {decision, at, traits, quiet} = data;
  observe(data.view);
  const turn = active = {
    at, initiative: {initiative: decision.topic, traits, quiet}, accepted: true,
    controller: new AbortController(), delivery: data.view.delivery === 'cautious' ? 'cautious' : 'curious',
    reply: '', received: decision.question, pending: decision.question, playing: Promise.resolve(),
    node: bubble('Lumen · Initiative', '…'), status: 'Preparing voice…'
  };
  controls();
  const voice = await prepareVoice();
  if (active !== turn) return;
  if (voice) {
    queue(turn, true);
    await turn.playing;
  } else display(turn, turn.received);
  if (active === turn) finish(turn, !turn.reply.trim());
}

async function send(input) {
  const message = input.trim();
  if (!message || !config || memory.busy) return;
  experiment.suspend();
  interrupt();
  if (turns.length >= config.limit) return;
  if (message.length > 1600) { warn('Please use a shorter message.'); return; }
  ++ticket;
  warn('');
  const ready = prepareVoice();
  bubble('You', message);
  const turn = active = {message, at: now(), status: 'Thinking…', controller: new AbortController(),
    reply: '', received: '', pending: '', node: bubble('Lumen', '…'), playing: Promise.resolve()};
  controls();
  turn.timeout = setTimeout(() => {
    if (active === turn) { interrupt(); warn('The response timed out. Try again.'); }
  }, 45000);
  try {
    const response = await post({op: 'turn', turns, now: turn.at, message, model: $('model').value,
      history: $('history').checked}, turn.controller.signal);
    for await (const frame of frames(response)) {
      if (active !== turn) return;
      if (frame.view) {
        turn.accepted = true;
        turn.delivery = frame.view.delivery;
        observe(frame.view);
      } else if (frame.error) throw Error(frame.error);
      else if (frame.text) {
        const voice = await ready;
        if (active !== turn) return;
        turn.received += frame.text;
        if (voice && !turn.textOnly) { turn.pending += frame.text; queue(turn, false); }
        else { turn.status = 'Replying'; controls(); display(turn, turn.received); }
      } else if (frame.done) {
        clearTimeout(turn.timeout);
        queue(turn, true);
        await turn.playing;
        if (active === turn && !turn.reply.trim()) throw Error('No reply received.');
        finish(turn, false);
        return;
      }
    }
    throw Error('The reply ended early.');
  } catch (error) {
    if (active === turn) { interrupt(); warn(error.message); }
  }
}

$('settings').onclick = () => {
  experiment.suspend();
  $('options').hidden = !$('options').hidden;
  $('settings').setAttribute('aria-expanded', String(!$('options').hidden));
};
$('inspect').onclick = () => {
  $('observer').hidden = !$('observer').hidden;
  $('inspect').setAttribute('aria-pressed', String(!$('observer').hidden));
  document.body.classList.toggle('solo', $('observer').hidden);
  if (!$('observer').hidden) {
    if (turns.length) refresh();
    if (innerWidth <= 740) $('observer').scrollIntoView({block: 'start'});
  }
};
$('speed').oninput = () => { $('rate').textContent = Number($('speed').value).toFixed(2) + '×'; };
$('history').onchange = $('model').onchange = () => { experiment.modelChanged(); controls(); };
$('message').oninput = () => {
  experiment.suspend();
  if (active?.initiative) interrupt();
};
$('mic').onclick = () => {
  experiment.suspend();
  if (listening || asking) { audio.stopMic(); return; }
  warn('');
  asking = true;
  controls();
  prepareVoice();
  audio.startMic($('service').checked);
};
$('cut').onclick = () => interrupt(true);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') { experiment.suspend(); interrupt(); }
});
$('minutes').onclick = () => refresh(600);
$('day').onclick = () => refresh(86400);
$('sound').onchange = () => { warn(''); prepareVoice(); };
document.querySelector('form').onsubmit = event => {
  event.preventDefault();
  const input = $('message').value;
  $('message').value = '';
  send(input);
};
for (const node of $('starters').children) node.onclick = () => send(node.textContent);
function reset() {
  experiment.reset();
  audio.close();
  ++voiceRequest;
  if (active) {
    clearTimeout(active.timeout);
    active.controller.abort();
    active = null;
  }
  ++ticket;
  turns = [];
  memory.clear();
  lastView = null;
  epoch = performance.now();
  offset = 0;
  $('log').textContent = $('draft').textContent = $('message').value = '';
  $('service').checked = false;
  $('renderer').textContent = '';
  $('engine').textContent = defaultVoice;
  $('model').value = 'mock';
  warn('');
  observe(config.view);
  controls();
}
$('reset').onclick = reset;
window.addEventListener('pagehide', () => { if (defaultVoice) reset(); });
function leave() {
  experiment.suspend();
  if (active?.initiative) interrupt();
}
window.addEventListener('blur', leave);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { leave(); audio.stopMic(); }
  else if (turns.length) refresh();
});

// A visual indicator of speech state, not a microphone recording or a waveform.
const canvas = document.querySelector('canvas');
const ctx = canvas.getContext('2d');
const still = matchMedia('(prefers-reduced-motion: reduce)');
let drawn = -100;
function animate(t) {
  if (!still.matches) requestAnimationFrame(animate);
  if (t - drawn < 50) return;
  drawn = t;
  ctx.clearRect(0, 0, 580, 400);
  const phase = still.matches ? 0 : t * .001;
  const amplitude = active?.status === 'Speaking' ? 31 : active || listening ? 19 : 11;
  const color = ctx.createLinearGradient(126, 72, 433, 310);
  color.addColorStop(0, '#a09bff');
  color.addColorStop(.55, '#53eaca');
  color.addColorStop(1, '#94ddff');
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.5;
  for (let i = 0; i < 42; i++) {
    ctx.globalAlpha = .12 + .37 * Math.pow(Math.sin(i * .14 + phase * .4), 4);
    ctx.beginPath();
    for (let j = 0; j <= 180; j++) {
      const theta = j * Math.PI / 90;
      const r = 130 + 25 * Math.cos(2 * theta + i * .07 + phase)
        + amplitude * Math.sin(5 * theta + i * .09 - phase * 1.5)
        + 8 * Math.sin(3 * theta + i * .21 + phase);
      ctx.lineTo(290 + r * Math.cos(theta), 200 + r * Math.sin(theta));
    }
    ctx.stroke();
  }
}
async function boot() {
  const res = await fetch('/api/lumen');
  if (!res.ok) throw Error('Could not open a session. Reload to retry.');
  config = await res.json();
  if (config.hosted) $('home').removeAttribute('href');
  $('model').textContent = '';
  for (const item of config.models) {
    const name = config.models.some(other => other.name === item.name && other.label !== item.label)
      ? item.label + ' · ' + item.name : item.name;
    $('model').add(new Option(name, item.label));
  }
  let device;
  try {
    device = await audio.init(config.organism, config.physical);
  } catch {
    device = await audio.init(false, false);
    warn('Organism couldn’t load. Local browser voice is optional.');
  }
  const organism = device.engine === 'Organism';
  if (organism && Array.prototype.at) {
    const policy = await import('/organism/conversation-policy.mjs');
    takePhrase = policy.takePhrase;
  }
  for (const name of device.voices) $('voice').add(new Option(name, name));
  if (device.voices.includes('Velvet')) $('voice').value = 'Velvet';
  defaultVoice = device.engine + ' voice';
  $('engine').textContent = defaultVoice;
  $('sound').checked = organism;
  experiment.init(config.profiles);
  await memory.init(config.hosted);
  $('history').disabled = false;
  epoch = performance.now();
  observe(config.view);
  controls();
  setInterval(() => {
    $('clock').textContent = timestamp(now());
    if (now() > 518400) controls();
  }, 1000);
  setInterval(() => {
    const last = turns[turns.length - 1];
    if (last && !document.hidden && !$('observer').hidden && now() < 604800
        && (now() - last.done < 600 || lastView?.follow_up?.status === 'pending')) refresh();
  }, 15000);
}
still.addListener(() => { drawn = -100; animate(0); });
animate(0);
boot().catch(error => { $('status').textContent = 'Unavailable'; warn(error.message); });
