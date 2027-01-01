import {createAudio} from './lumen-audio.mjs';

// One opportunity per private attachment. The trial clock never runs here.
// An in-flight check may already have reserved a question. Cancel delivery,
// then settle that reservation before the next user turn accesses memory.
export function returnPause({allowed, check, decide, discard, failure, later = setTimeout,
  clear = clearTimeout, clock = () => performance.now()}) {
  let timer, cancelled = false, pending = Promise.resolve();
  const start = clock();
  function cancel() {
    cancelled = true;
    clear(timer);
    return pending;
  }
  function ready() {
    return !cancelled && allowed() && clock() - start <= 60000;
  }
  async function evaluate() {
    if (!ready()) return;
    const quiet = Math.max(6, Math.floor((clock() - start) / 1000));
    const result = await check(quiet);
    const {action, retry} = result.decision;
    if (!ready()) {
      if (action === 'speak') await discard();
      return;
    }
    decide(result);
    if (action === 'wait' && retry > 0 && quiet + retry <= 60) schedule(retry);
  }
  function schedule(seconds) {
    timer = later(() => { pending = evaluate().catch(failure); }, seconds * 1000);
  }
  schedule(6);
  return {cancel};
}

export async function* frames(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const {value, done} = await reader.read();
      buffer += decoder.decode(value, {stream: !done});
      const lines = buffer.split('\n');
      buffer = done ? '' : lines.pop();
      for (const line of lines) if (line.trim()) yield JSON.parse(line);
      if (done) return;
    }
  } finally {
    reader.releaseLock();
  }
}

const $ = id => document.getElementById(id);
const node = (tag, text, cls = '') => {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
};
const pct = value => Math.round(value * 100) + '%';
const visible = () => !document.hidden && document.hasFocus();
let client, session, active, listening = false, requesting = false;
let config, takePhrase, editing, signingIn = false;

function gate(id, message = '') {
  for (const key of ['loading','login','verify','consent','unavailable','retry']) $(key).hidden = id !== key;
  $('notice').textContent = message;
}

function account({enabled = true, email}) {
  $('account').textContent = email || '';
  $('allow').checked = $('aloud').checked = false;
  $('login').reset();
  $('verify').reset();
  $('sent-to').textContent = '';
  gate(!enabled ? 'unavailable' : email ? 'consent' : 'login');
}

async function auth(action) {
  if (signingIn) return;
  signingIn = true;
  $('notice').textContent = '';
  const controls = document.querySelectorAll('.panel button,.panel input');
  controls.forEach(el => { el.disabled = true; });
  try {
    await action();
  } catch (err) {
    $('notice').textContent = err.message;
  } finally {
    signingIn = false;
    controls.forEach(el => { el.disabled = false; });
  }
}

function showView(view) {
  for (const id of ['delivery','intent','cause']) $(id).textContent = view[id];
  $('signals').textContent = '';
  for (const key of ['curiosity','caution','excitement','satisfaction']) {
    const row = node('div', key, key);
    const track = node('div', '', 'track');
    const fill = node('div', '');
    fill.style.width = pct(view.signals[key]);
    track.append(fill);
    row.append(node('b', fill.style.width), track);
    $('signals').append(row);
  }
  $('goals').textContent = '';
  for (const goal of view.goals) {
    const row = node('div', goal.label, goal.id === view.selected ? 'line selected' : 'line');
    row.append(node('b', goal.eligible ? goal.score.toFixed(3) : 'Paused'));
    $('goals').append(row);
  }
}

function message(label, text) {
  const line = node('div', '', label === 'You' ? 'you' : 'lumen');
  const body = node('p', text);
  line.append(node('small', label), body);
  $('log').append(line);
  $('log').scrollTop = $('log').scrollHeight;
  return body;
}

function update(state, redraw = false) {
  showView(state.view);
  $('confidence').textContent = pct(state.confidence);
  $('entries').textContent = '';
  if (redraw) $('log').textContent = '';
  for (const entry of state.entries) {
    const {message: input, reply, cut, open, at} = entry;
    if (redraw) {
      if (input !== null) message('You', input);
      if (reply || cut) message(input === null ? 'Lumen · Follow-up' : 'Lumen', reply + (cut ? ' …' : ''));
    }
    const card = node('article', '');
    const date = new Date(at * 1000).toLocaleString([], {
      month:'short',day:'numeric',hour:'numeric',minute:'2-digit'
    });
    card.append(node('small', date + (open ? ' · Unfinished' : input === null ? ' · Follow-up' : ''), open ? 'open' : ''));
    if (input !== null) card.append(node('p', input));
    if (reply) card.append(node('p', reply + (cut ? ' …' : '')));
    if (input !== null) {
      const correct = node('button', 'Correct');
      correct.onclick = () => edit('correct', entry);
      card.append(correct);
    }
    const forget = node('button', 'Forget');
    forget.onclick = () => edit('forget', entry);
    card.append(forget);
    $('entries').prepend(card);
  }
  $('empty').hidden = !!$('log').childElementCount;
  $('forget').hidden = !state.entries.length;
  receipt(state.entries.length ? 'Saved · Revision ' + state.revision : 'No exchanges saved');
  controls();
}

function receipt(text, pending = false) {
  $('receipt').textContent = text;
  $('receipt').classList.toggle('pending', pending);
}

function controls() {
  const busy = !!(active || editing || session?.writing);
  $('cut').hidden = !active;
  $('status').textContent = active?.status || (requesting ? 'Opening mic…' : listening ? 'Listening' : 'Ready');
  $('mic').setAttribute('aria-pressed', String(listening || requesting));
  $('mic').title = listening || requesting ? 'Stop microphone' : 'Start microphone';
  $('mic').setAttribute('aria-label', $('mic').title);
  $('service').disabled = listening || requesting;
  for (const key of ['sound','voice','speed','model','history']) $(key).disabled = !!active;
  for (const button of document.querySelectorAll('#entries button,#forget')) button.disabled = busy;
  for (const id of ['mic','send','message']) $(id).disabled = !!editing;
  const remote = config.models.find(m => m.label === $('model').value)?.remote;
  $('share').hidden = !remote;
  $('privacy').textContent = remote
    ? 'Model receives your message and a public cue' + ($('history').checked ? ' plus up to six recent exchanges.' : '.')
    : 'Offline replies use rules. ' + (config.models.some(m => m.remote)
      ? 'Choose a live model above for conversation.' : 'Text still syncs to Supabase.');
}

function decision(title, reason, score = '') {
  $('verdict').textContent = title;
  $('reason').textContent = reason;
  $('score').textContent = score;
}

function disarm() {
  const pause = session?.pause;
  if (!pause) return;
  session.pending = pause.cancel();
  session.pause = null;
  $('silence').hidden = true;
  decision('Quiet', 'Lumen will wait for you to continue.');
}

function guard(s) {
  const allowed = () => s === session && visible() && !active && !editing &&
    !$('message').value && !$('draft').textContent && $('options').hidden;
  if (!allowed()) return;
  $('silence').hidden = false;
  decision('Listening', 'Lumen is waiting for a quiet moment to consider a follow-up.');
  s.pause = returnPause({
    allowed, check: quiet => client.check(quiet),
    decide({decision: d, state}) {
      update(state);
      const score = Number.isFinite(d.score) && d.threshold ?
        'Score ' + d.score.toFixed(4) + ' · Threshold ' + d.threshold.toFixed(4) : '';
      decision({speak:'Ask', wait:'Wait', reflect:'Reflect', hold:'Quiet'}[d.action], d.reason, score);
      if (d.action === 'wait' && d.retry) return;
      s.pause = null;
      $('silence').hidden = true;
      if (d.action === 'speak') reply(null, d.question);
    },
    async discard() {
      if (session !== s) return;
      const state = await client.commit({message:null, reply:'', cut:true});
      if (session === s) update(state);
    },
    failure: err => { if (session === s) lost(err.message); }
  });
}

function stop() {
  if (!active) return;
  // stop() samples the playback clock before the AbortController is cancelled.
  audio.stop();
  active.controller.abort();
  finish(active, true);
}

function activity() {
  disarm();
  if (active?.message === null) stop();
}

function finish(turn, cut) {
  if (turn !== active) return;
  active = null;
  clearTimeout(turn.timeout);
  turn.node.textContent = turn.reply;
  if (cut) turn.node.append(node('small', 'Interrupted'));
  if (turn.accepted) {
    const s = session;
    s.writing = true;
    receipt('Saving…', true);
    s.pending = client.commit({message:turn.message, reply:turn.reply, cut}).then(state => {
      if (session !== s) return;
      s.writing = false;
      update(state);
    }).catch(error => {
      s.unconfirmed = true;
      if (session === s) lost('Could not confirm the last exchange. ' + error.message);
    });
  } else receipt('Last message was not saved', true);
  controls();
}

function warn(text) { $('warning').textContent = text; }

const audio = createAudio({
  onDraft: text => {
    if (text) activity();
    $('draft').textContent = text;
  },
  onTurn: send,
  onActivity: activity,
  onInterrupt: () => { disarm(); stop(); },
  onStopCommand: activity,
  onError: warn,
  onMic: value => { listening = value; requesting = false; if (session) controls(); }
});

async function prepare(s) {
  if (!$('sound').checked) return false;
  try {
    const info = await audio.prepare($('voice').value, Number($('speed').value));
    if (session !== s) return false;
    if (info) $('renderer').textContent = info.renderer + ' voice';
    return true;
  } catch (err) {
    if (session === s) {
      $('sound').checked = false;
      warn(err.message + ' Continuing in text.');
    }
    return false;
  }
}

function display(turn, text) {
  if (active !== turn) return;
  const log = $('log');
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 48;
  turn.node.textContent = turn.reply = text;
  if (follow) log.scrollTop = log.scrollHeight;
}

function queue(turn, flush) {
  while (turn.buffer.trim()) {
    let part;
    if (takePhrase) part = takePhrase(turn.buffer, flush, true);
    else {
      const match = turn.buffer.match(/^[\s\S]*?[.!?](?=\s|$)/);
      const end = match ? match[0].length : flush ? turn.buffer.length : 0;
      if (end) part = [turn.buffer.slice(0,end), turn.buffer.slice(end).trimStart()];
    }
    if (!part) return;
    const [chunk, rest] = part;
    turn.buffer = rest;
    turn.playing = turn.playing.then(async () => {
      if (active !== turn || turn.muted) return;
      turn.status = 'Speaking';
      controls();
      const before = turn.reply ? turn.reply + ' ' : '';
      await audio.speak(chunk.trim(), turn.delivery, turn.controller.signal, heard => display(turn, before + heard));
    }).catch(error => {
      if (active !== turn) return;
      turn.muted = true;
      $('sound').checked = false;
      display(turn, turn.received);
      warn(error.message + ' Continuing in text.');
    });
  }
}

function send(text) {
  if (!session || !text.trim() || editing) return;
  if (text.length > 1000) { warn('Please use a shorter message.'); return; }
  disarm();
  stop();
  reply(text.trim());
}

async function reply(input, question = '') {
  const s = session;
  const automatic = input === null;
  receipt('In progress · Not saved yet', true);
  warn('');
  $('empty').hidden = true;
  if (!automatic) message('You', input);
  const ready = prepare(s);
  const turn = active = {
    message:input, accepted:automatic, status:automatic ? 'Following up' : 'Thinking…',
    node:message(automatic ? 'Lumen · Follow-up' : 'Lumen', ''),
    reply:'', received:question, buffer:question, controller:new AbortController(),
    delivery:automatic ? 'curious' : 'neutral', playing:Promise.resolve()
  };
  controls();
  turn.timeout = setTimeout(() => {
    if (active === turn) { stop(); warn('The response timed out.'); }
  }, 60000);
  try {
    if (!automatic) {
      await s.pending;
      if (turn !== active) return;
      const response = await client.turn({message:input, model:$('model').value,
        history:$('history').checked}, turn.controller.signal);
      for await (const frame of frames(response)) {
        if (turn !== active) return;
        if (frame.view) {
          turn.accepted = true;
          turn.delivery = frame.view.delivery;
          showView(frame.view);
        } else if (frame.error) throw Error(frame.error);
        else if (frame.done) { turn.done = true; break; }
        else if (frame.text) {
          turn.received += frame.text;
          const voice = await ready;
          if (turn !== active) return;
          if (voice && !turn.muted) { turn.buffer += frame.text; queue(turn, false); }
          else { turn.status = 'Replying'; controls(); display(turn, turn.received); }
        }
      }
      if (!turn.done) throw Error('The response ended early.');
    }
    const voice = await ready;
    if (turn !== active) return;
    if (voice) { queue(turn, true); await turn.playing; }
    else display(turn, turn.received);
    if (turn === active) finish(turn, !turn.reply.trim());
  } catch (error) {
    if (active === turn) { stop(); warn(error.message); }
  }
}

function edit(kind, entry) {
  if (editing || active || !session || session.writing) return;
  disarm();
  audio.stopMic();
  editing = {kind, entry};
  const correct = kind === 'correct';
  $('edit-title').textContent = correct ? 'Correct your message' :
    entry ? 'Forget this exchange?' : 'Forget all exchanges?';
  $('edit-note').textContent = entry
    ? 'This also removes all of Lumen’s replies from this point on. Your later messages stay saved. You cannot undo this.'
    : 'This deletes your saved exchanges and relationship history on all devices. You cannot undo this.';
  $('correction').hidden = !correct;
  $('correction').value = correct ? entry.message : '';
  $('confirm').textContent = correct ? 'Save correction' : 'Forget';
  $('confirm').classList.toggle('erase', !correct);
  $('editor').showModal();
  controls();
}

function clearEdit() {
  if ($('editor').open) $('editor').close();
  $('correction').value = '';
  editing = null;
  if (session) controls();
}

async function saveEdit(event) {
  event.preventDefault();
  if (!session || !editing || session.writing) return;
  const s = session;
  const {kind, entry} = editing;
  const text = kind === 'correct' ? $('correction').value.trim() : null;
  if (text === '') { $('correction').focus(); return; }
  s.writing = true;
  $('confirm').disabled = $('cancel').disabled = true;
  receipt('Updating memory…', true);
  try {
    await s.pending;
    if (session !== s) return;
    const state = await (entry ? client.edit(entry.id, text) : client.forget());
    if (session !== s) return;
    s.writing = false;
    clearEdit();
    update(state, true);
    decision('Quiet', 'Memory updated. No follow-up will start during this visit.');
    warn('');
  } catch (err) {
    if (session === s) lost(err.message);
  } finally {
    $('confirm').disabled = $('cancel').disabled = false;
  }
}

function clearRoom() {
  session = null;
  if (active) {
    clearTimeout(active.timeout);
    active.controller.abort();
    active = null;
  }
  audio.close();
  clearEdit();
  $('workspace').hidden = $('session').hidden = $('options').hidden = true;
  $('gate').hidden = $('guest').hidden = false;
  $('settings').setAttribute('aria-expanded','false');
  $('inspect').setAttribute('aria-pressed','true');
  document.body.classList.remove('solo');
  $('observer').hidden = false;
  for (const key of ['log','confidence','entries','cause','intent','delivery','goals','signals',
    'status','warning','draft','receipt','reason','verdict','score','renderer']) $(key).textContent = '';
  for (const key of ['service','history','allow','aloud','sound']) $(key).checked = false;
  $('message').value = '';
  $('model').value = 'mock';
  $('silence').hidden = true;
  listening = requesting = false;
}

function lost(message) {
  if (!session) return;
  session.pause?.cancel();
  clearRoom();
  client.leave().catch(() => {});
  gate('retry', message);
}

function leave(fast = false) {
  if (!session) return;
  const s = session;
  disarm();
  stop();
  clearRoom();
  gate('consent');
  if (fast) {
    client.leave().catch(() => {});
    return;
  }
  if (signingIn) {
    client.leave().catch(() => {});
    return;
  }
  auth(async () => {
    await s.pending;
    await client.leave();
    $('notice').textContent = s.unconfirmed
      ? 'The last save could not be confirmed. Reopen the conversation to check.'
      : 'Session ended. This browser is still signed in.';
  });
}

async function attach() {
  const allow = $('allow').checked;
  const s = session = {pending:Promise.resolve(), writing:false};
  $('sound').checked = $('aloud').checked;
  // Prepare inside the explicit user gesture, before any network round trip.
  const ready = prepare(s);
  try {
    const state = await client.attach(allow);
    if (session !== s || document.hidden) {
      if (session === s) leave(true);
      else await client.leave();
      return;
    }
    $('gate').hidden = $('guest').hidden = true;
    $('workspace').hidden = $('session').hidden = false;
    update(state, true);
    if (allow && state.canCheck && visible()) guard(s);
    else decision('Quiet', state.quiet ? 'You asked for quiet.' : !allow ?
      'You chose to start the conversation yourself.' :
      'No follow-up is due. You can start the conversation.');
    await ready;
  } catch (err) {
    if (session === s) {
      clearRoom();
      client.leave().catch(() => {});
      if (err.code === 'auth') gate('retry', err.message);
      else throw err;
    }
  }
}

function bind() {
  function showVerification() {
    $('sent-to').textContent = $('email').value.trim();
    gate('verify');
    $('code').focus();
  }
  $('existing').onclick = () => {
    if ($('login').reportValidity()) showVerification();
  };
  $('login').onsubmit = event => {
    event.preventDefault();
    const email = $('email').value.trim();
    auth(async () => {
      await client.requestCode(email);
      showVerification();
    }).then(() => $('code').focus());
  };
  $('verify').onsubmit = event => {
    event.preventDefault();
    auth(async () => {
      const code = $('code').value.trim();
      $('code').value = '';
      account(await client.signIn($('email').value.trim(), code));
    });
  };
  $('back').onclick = () => { $('code').value = ''; gate('login'); $('email').focus(); };
  $('attach').onclick = () => auth(attach);
  $('leave').onclick = () => leave();
  $('sign-out').onclick = () => auth(async () => {
    try {
      await client.signOut();
      account(await client.session());
    } catch {
      gate('retry', 'Sign-out could not be confirmed. Check the connection and retry.');
    }
  });
  $('settings').onclick = () => {
    activity();
    $('options').hidden = !$('options').hidden;
    $('settings').setAttribute('aria-expanded', String(!$('options').hidden));
  };
  $('inspect').onclick = () => {
    $('observer').hidden = !$('observer').hidden;
    $('inspect').setAttribute('aria-pressed', String(!$('observer').hidden));
    document.body.classList.toggle('solo', $('observer').hidden);
    if (!$('observer').hidden && innerWidth <= 740) $('observer').scrollIntoView({block:'start'});
  };
  $('model').onchange = () => { $('history').checked = false; controls(); };
  $('history').onchange = controls;
  $('speed').oninput = () => { $('rate').textContent = Number($('speed').value).toFixed(2) + '×'; };
  $('sound').onchange = () => { warn(''); prepare(session); };
  $('silence').onclick = activity;
  $('cut').onclick = stop;
  $('message').oninput = activity;
  $('compose').onsubmit = event => {
    event.preventDefault();
    const text = $('message').value;
    $('message').value = '';
    send(text);
  };
  $('mic').onclick = () => {
    if (listening || requesting) { audio.stopMic(); return; }
    warn('');
    requesting = true;
    controls();
    prepare(session);
    audio.startMic($('service').checked);
  };
  $('forget').onclick = () => edit('all');
  $('cancel').onclick = clearEdit;
  $('editor').oncancel = event => {
    event.preventDefault();
    if (!session?.writing) clearEdit();
  };
  $('edit-form').onsubmit = saveEdit;
  window.addEventListener('blur', activity);
  window.addEventListener('pagehide', () => leave(true));
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && session) leave();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !editing) { disarm(); stop(); }
  });
}

async function boot() {
  gate('loading');
  try {
    if (!client) {
      const {privateClient} = await import('./private-client.mjs');
      client = privateClient({onLost:lost});
      bind();
    }
    const identity = await client.session();
    if (identity.enabled && !config) {
      const res = await fetch('/api/lumen');
      if (!res.ok) throw Error('Talk to Lumen is unavailable.');
      const meta = await res.json();
      let device;
      try {
        device = await audio.init(meta.organism, meta.physical);
      } catch {
        device = await audio.init(false,false);
      }
      if (device.engine === 'Organism' && Array.prototype.at) {
        const policy = await import('/organism/conversation-policy.mjs');
        takePhrase = policy.takePhrase;
      }
      $('voice').textContent = $('model').textContent = '';
      for (const name of device.voices) $('voice').add(new Option(name, name));
      if (device.voices.includes('Velvet')) $('voice').value = 'Velvet';
      $('engine').textContent = device.engine + ' voice';
      for (const model of meta.models) $('model').add(new Option(model.name, model.label));
      config = meta;
    }
    account(identity);
  } catch (err) {
    gate('retry', err.message);
  }
}

if (typeof document !== 'undefined') {
  // Ignore legacy email redirects. Never consume or retain a token fragment.
  if (/(?:^#|&)(?:access_token|refresh_token)=/.test(location.hash)) {
    history.replaceState(null, '', location.pathname);
  }
  $('retry').onclick = boot;
  boot();
}
