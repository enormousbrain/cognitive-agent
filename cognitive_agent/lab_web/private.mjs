import {createAudio} from './lumen-audio.mjs';
import {attune, example, utteranceMeter} from './attunement.mjs';
import {audition, decision as voiceDecision, describe, evidence, original, plan, sample} from './voice-development.mjs';
import {setupChoices, restoreChoices, renderStudio, renderRetention, clearStudio, selected, settings, creation, resetForm, portableProfile}
  from './registry.mjs';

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
let preview;

function gate(id, message = '') {
  for (const key of ['loading','login','verify','consent','unavailable','retry']) $(key).hidden = id !== key;
  $('notice').textContent = message;
}

function account({enabled = true, email}) {
  $('account').textContent = email || '';
  $('allow').checked = $('aloud').checked = $('develop').checked = false;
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
  const user = label === 'You';
  const line = node('div', '', user ? 'you' : 'lumen');
  const body = node('p', text);
  line.append(node('small', user ? label : session.entity.name + (label === 'follow' ? ' · Follow-up' : '')), body);
  $('log').append(line);
  $('log').scrollTop = $('log').scrollHeight;
  return body;
}

function voicePlan(automatic = false) {
  return plan({own:config.instrument && $('voice').value === 'own', recipe:session?.voice?.recipe,
    preset:$('voice').value, rate:Number($('speed').value), learn:$('learning').checked, automatic});
}

function endPreview() {
  if (!preview) return;
  preview.abort();
  preview = null;
  if (session) controls();
}

function clearTone() {
  $('tone-delivery').textContent = $('tone-change').textContent = '';
}

function resetAttunement() {
  $('attune').checked = false;
  clearTone();
  if (active?.cue !== undefined) {
    active.cue = undefined;
    if (active.base) {
      active.delivery = active.base.delivery;
      showView(active.base);
    }
  }
}

function reportTone(base, cue, demo = false) {
  const view = attune(base, cue);
  const change = key => pct(base.signals[key]) + ' → ' + pct(view.signals[key]);
  $('tone-delivery').textContent = (demo ? 'Example' : 'Mic reply') + ' · ' + base.delivery + ' → ' + view.delivery;
  $('tone-change').textContent = (cue
    ? 'Pitch cue ' + pct(cue.movement) + ' · Pause cue ' + pct(cue.pause)
    : 'No clear change') + '\nCuriosity ' + change('curiosity') + ' · Excitement ' + change('excitement');
  return view;
}

async function hear(button, recipe, demo) {
  const same = preview?.button === button;
  endPreview();
  if (same || !session || active || editing || listening || requesting || session.writing) return;
  disarm();
  const view = demo && reportTone(session.view, example(demo), true);
  if (demo ? !$('sound').checked : !config.instrument) return;
  const current = preview = new AbortController();
  current.button = button;
  controls();
  try {
    if (demo) {
      await audio.prepare(recipe.preset, recipe.rate, {...recipe, observe:false});
      if (!current.signal.aborted)
        await audio.speak('I want to try that again.', view.delivery, current.signal, () => {});
    } else await audition(audio, recipe, current.signal);
  } catch (err) {
    if (!current.signal.aborted) warn(err.message);
  } finally {
    if (preview === current) endPreview();
  }
}

function showVoice(voice) {
  const {count, recipe, last, history} = voice;
  $('takes').textContent = count + (count === 1 ? ' reply heard' : ' replies heard');
  $('preference').textContent = describe(recipe);
  $('original').onclick = () => hear($('original'), original);
  $('current').onclick = () => hear($('current'), recipe);
  $('current').hidden = !history.length;
  $('voice-details').hidden = !last;
  $('reading').textContent = $('changes').textContent = '';
  if (!last) return;
  const {heard, pace, target, renderer, delivery, at} = last;
  const when = time => new Date(time * 1000).toLocaleString([], {
    month:'short', day:'numeric', hour:'numeric', minute:'2-digit'
  });
  $('reading').append(node('small', when(at) + ' · ' + renderer + ' · ' + delivery),
    node('small', 'Spoke with ' + describe(last.recipe)));
  function row(name, actual, goal) {
    const line = node('div', name, 'line');
    line.append(node('span', actual + (goal == null ? '' : ' / target ' + goal)));
    $('reading').append(line);
  }
  row('Words per second', pace, target.pace);
  row('Span in semitones', heard.range, target.span);
  if (target.ending != null) row('Ending in semitones', heard.finalChange, target.ending);
  else row('Ending', 'Excluded from learning');
  row('Median pitch', heard.medianHz + ' Hz');
  if (!config.instrument) return;
  if (history.length) $('changes').append(node('small', 'Recent changes · Tap to hear'));
  for (const item of history.slice().reverse()) {
    const button = node('button', '#' + item.count + ' · ' + describe(item.recipe));
    button.title = when(item.at);
    button.onclick = () => hear(button, item.recipe);
    $('changes').append(button);
  }
}

function voiceControls(busy) {
  if (!session?.voice) return;
  const {count} = session.voice;
  const own = config.instrument && $('voice').value === 'own';
  $('manual-rate').hidden = own;
  $('learning').disabled = busy || !own;
  $('reset-voice').disabled = busy;
  $('audition-note').textContent = !config.instrument ? '' : listening || requesting ?
    'Stop the mic to compare voices.' : '“I want to try that again.” Recreated here without saving a turn.';
  for (const button of document.querySelectorAll('#listen button, #changes button, #preview-voice, #tone-examples button')) {
    button.disabled = busy || listening || requesting;
    button.setAttribute('aria-pressed', String(button === preview?.button));
  }
  $('voice-status').textContent = !config.instrument ? 'Learning needs Organism audio.' :
    !own ? 'Saved preset. Select Adaptive to use the learned voice.' :
    !$('learning').checked ? (count ? 'Saved voice restored. Learning is off.' : 'Learning is off.') :
    session.skipped || voiceDecision(session.voice);
}

function update(state, redraw = false) {
  session.entity = selected(state.studio);
  const name = session.entity.name;
  renderStudio(state.studio, target => changeStudio('select', target));
  session.retaining = !!state.retention?.enabled;
  renderRetention(state.retention, source => edit('erase', {source}));
  session.voice = state.voice;
  session.view = state.view;
  showVoice(state.voice);
  showView(state.view);
  $('confidence').textContent = pct(state.confidence);
  $('entries').textContent = '';
  if (redraw) $('log').textContent = '';
  for (const entry of state.entries) {
    const {message: input, reply, cut, open, at} = entry;
    if (redraw) {
      if (input !== null) message('You', input);
      if (reply || cut) message(input === null ? 'follow' : 'answer', reply + (cut ? ' …' : ''));
    }
    const card = node('article', '');
    const date = new Date(at * 1000).toLocaleString([], {
      month:'short',day:'numeric',hour:'numeric',minute:'2-digit'
    });
    card.append(node('small', '#' + entry.id + ' · ' + date +
      (open ? ' · Unfinished' : input === null ? ' · Follow-up' : ''), open ? 'open' : ''));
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
  $('forget').hidden = !state.entries.length && !state.retention?.memories?.length;
  receipt(name + ' · ' + state.entries.length + ' saved · Revision ' + state.revision);
  controls();
}

function receipt(text, pending = false) {
  $('receipt').textContent = text;
  $('receipt').classList.toggle('pending', pending);
}

function controls() {
  const busy = !!(active || editing || session?.writing);
  voiceControls(busy);
  $('cut').hidden = !active;
  $('status').textContent = active?.status || (requesting ? 'Opening mic…' : listening ? 'Listening' : 'Ready');
  $('mic').setAttribute('aria-pressed', String(listening || requesting));
  $('mic').title = listening || requesting ? 'Stop microphone' : 'Start microphone';
  $('mic').setAttribute('aria-label', $('mic').title);
  $('service').disabled = listening || requesting || busy;
  $('attune').disabled = !config.meter || (!$('attune').checked && (listening || requesting || busy));
  $('attune-hint').textContent = !config.meter ? 'Live cues require the Organism microphone.' :
    !$('attune').checked && (listening || requesting) ? 'Stop the mic before enabling voice attunement.' :
    'Enable before starting the mic. Cues stay on this device, skip voice learning and clear when the mic stops.';
  for (const key of ['sound','voice','speed','model','history']) $(key).disabled = busy;
  for (const button of document.querySelectorAll('#entries button,#retention button,#forget,#new-entity,#roster button,#remove,#probe,#export-profile'))
    button.disabled = busy;
  for (const id of ['mic','send','message']) $(id).disabled = !!(editing || session?.changing);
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
  decision('Quiet', session.entity.name + ' will wait for you to continue.');
}

function guard(s) {
  const allowed = () => s === session && visible() && !active && !editing &&
    !$('message').value && !$('draft').textContent && $('options').hidden;
  if (!allowed()) return;
  $('silence').hidden = false;
  decision('Listening', session.entity.name + ' is waiting for a quiet moment to consider a follow-up.');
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
  endPreview();
  disarm();
  if (active?.message === null) stop();
}

function finish(turn, cut) {
  if (turn !== active) return;
  active = null;
  if (turn.cue && turn.base) showView(turn.base);
  clearTimeout(turn.timeout);
  turn.node.textContent = turn.reply;
  if (cut) turn.node.append(node('small', 'Interrupted'));
  if (turn.accepted) {
    const s = session;
    s.writing = true;
    receipt('Saving…', true);
    const voice = evidence(turn, cut);
    s.pending = client.commit({message:turn.message, reply:turn.reply, cut, voice}).then(state => {
      if (session !== s) return;
      s.writing = false;
      if (turn.plan.observe) {
        s.skipped = state.voice.count > s.voice.count ? '' : cut ? 'Interrupted reply skipped.' :
          'No clear sample this turn. Waiting for another reply.';
      }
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
  onTurn: (text, cue) => send(text, $('attune').checked ? cue : undefined),
  onActivity: activity,
  onInterrupt: () => { disarm(); stop(); },
  onStopCommand: activity,
  onError: warn,
  onMic: value => {
    listening = value;
    requesting = false;
    if (!value) resetAttunement();
    if (session) controls();
  }
});

async function prepare(s, settings = voicePlan()) {
  if (!$('sound').checked) return false;
  try {
    const info = await audio.prepare(settings.preset, settings.rate, settings);
    if (session !== s) return false;
    if (info) $('renderer').textContent = info.renderer + ' voice';
    return true;
  } catch (err) {
    if (session === s) {
      $('sound').checked = $('learning').checked = false;
      audio.stopObservation();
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
      const result = await audio.speak(chunk.trim(), turn.delivery, turn.controller.signal,
        heard => display(turn, before + heard));
      if (active === turn) sample(turn, chunk, result);
    }).catch(error => {
      if (active !== turn) return;
      turn.muted = true;
      $('sound').checked = $('learning').checked = false;
      audio.stopObservation();
      display(turn, turn.received);
      warn(error.message + ' Continuing in text.');
    });
  }
}

function send(text, cue) {
  if (!session || !text.trim() || editing || session.changing) return;
  endPreview();
  if (text.length > 1000) { warn('Please use a shorter message.'); return; }
  disarm();
  stop();
  reply(text.trim(), '', cue);
}

async function reply(input, question = '', cue) {
  const s = session;
  const automatic = input === null;
  receipt('In progress · Not saved yet', true);
  warn('');
  $('empty').hidden = true;
  if (!automatic) message('You', input);
  clearTone();
  const settings = voicePlan(automatic);
  if (cue) settings.observe = false;
  const ready = prepare(s, settings);
  const turn = active = {
    plan:settings, cue,
    message:input, accepted:automatic, status:automatic ? 'Following up' : 'Thinking…',
    node:message(automatic ? 'follow' : 'answer', ''),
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
      const model = config.models.find(m => m.label === $('model').value);
      const response = await client.turn({message:input, model:model?.label || 'mock',
        history:$('history').checked}, turn.controller.signal);
      for await (const frame of frames(response)) {
        if (turn !== active) return;
        if (frame.view) {
          turn.accepted = true;
          turn.base = frame.view;
          const view = turn.cue !== undefined ? reportTone(turn.base, turn.cue) : turn.base;
          turn.delivery = view.delivery;
          showView(view);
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

function restoreEntity(state, {attach = false, configure = false} = {}) {
  resetAttunement();
  const next = selected(state.studio);
  if (!configure) {
    $('message').value = '';
    $('draft').textContent = $('renderer').textContent = '';
    $('voice-details').open = $('profile').open = $('kept').open = false;
    $('options').hidden = true;
    $('settings').setAttribute('aria-expanded','false');
  }
  // Settings travel. History sharing, voice learning and microphone
  // permission never transfer to another entity or a different provider.
  const switched = !attach && (!configure || next.settings.model !== session.entity?.settings.model);
  if (switched) $('service').checked = false;
  if (switched || next.settings.voice !== 'own') $('learning').checked = false;
  if (!$('learning').checked) audio.stopObservation();
  session.skipped = '';
  warn(restoreChoices(next, config));
  update(state, !configure);
}

function newEntity() {
  if (!session || active || editing || session.writing) return;
  endPreview();
  disarm();
  audio.stopMic();
  resetForm();
  editing = {kind:'create'};
  $('creator').showModal();
  $('new-name').focus();
  controls();
}

async function changeStudio(action, payload) {
  const s = session, create = action === 'create', configure = action === 'configure';
  if (!s || active || s.writing || (editing && !create)) return;
  endPreview();
  disarm();
  audio.stopMic();
  s.changing = s.writing = true;
  $('create').disabled = $('dismiss').disabled = true;
  receipt(configure ? 'Saving preferences…' : 'Opening conversation…', true);
  controls();
  try {
    // Settle any reserved follow-up under the old entity and revision.
    await s.pending;
    if (s !== session) return;
    const state = await client[action](payload);
    if (s !== session) return;
    if (create) clearEdit();
    restoreEntity(state, {configure});
    decision('Quiet', 'Waiting for you to continue.');
  } catch (error) {
    if (s !== session) return;
    if (create) $('create-error').textContent = error.code === 'invalid' ?
      'Check the name and choose an available model and voice.' : error.message;
    else {
      restoreChoices(s.entity, config);
      warn(error.message);
    }
    receipt('No changes saved', true);
  } finally {
    $('create').disabled = $('dismiss').disabled = false;
    if (s === session) {
      s.changing = s.writing = false;
      controls();
    }
  }
}

function editPrompt(kind, name, entry) {
  const cleanup = 'This resets the learned voice and removes replies from this point on. Later messages from you stay saved.';
  switch (kind) {
    case 'enable':
      return ['Enable long-term memory for ' + name + '?',
        'This entity may keep excerpts from new exchanges on your account across devices. Up to six memories share space with recent messages, so older turns can roll off sooner. Older previews cannot open your account while this is on. You choose separately whether to allow a follow-up when you return.',
        'Enable'];
    case 'disable':
      return ['Turn off long-term memory for ' + name + '?',
        'This erases retained memories, recall answers and follow-ups for this entity across devices. Recent messages from you stay in the journal. Use Forget all to clear the whole conversation.',
        'Turn off and erase'];
    case 'erase':
      return ['Forget exchange #' + entry.source + '?',
        'This removes the source exchange and any memories it contributed across devices. ' + cleanup,
        'Forget'];
    case 'remove':
      return ['Delete ' + name + '?',
        'This permanently deletes this entity, its conversation, retained memories, preferences and learned voice on all devices. Other entities stay intact.',
        'Delete entity'];
    case 'voice':
      return ['Reset the voice for ' + name + '?',
        'Delete all voice measurements and preferences across your devices and pause learning here. Your conversation stays saved.',
        'Reset voice'];
    case 'correct':
    case 'forget':
      return [kind === 'correct' ? 'Correct your message' : 'Forget this exchange?',
        'This clears memories derived from this exchange. ' + cleanup + ' You cannot undo this.',
        kind === 'correct' ? 'Save correction' : 'Forget'];
    case 'all':
      return ['Forget all exchanges with ' + name + '?',
        'This clears the conversation, retained memories, learned voice and relationship history for this entity on all devices. The entity and settings, including your long-term memory choice, stay saved.',
        'Forget'];
  }
}

function edit(kind, entry) {
  if (editing || active || !session || session.writing) return;
  endPreview();
  disarm();
  audio.stopMic();
  editing = {kind, entry};
  const correct = kind === 'correct';
  const [title, note, confirm] = editPrompt(kind, session.entity.name, entry);
  $('edit-title').textContent = title;
  $('edit-note').textContent = note;
  $('correction').hidden = !correct;
  $('correction').value = correct ? entry.message : '';
  $('confirm').textContent = confirm;
  $('confirm').classList.toggle('erase', !correct && kind !== 'enable');
  $('editor').showModal();
  controls();
}

function clearEdit() {
  if ($('creator').open) $('creator').close();
  if ($('editor').open) $('editor').close();
  $('edit-title').textContent = $('edit-note').textContent = '';
  resetForm();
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
    let state;
    switch (kind) {
      case 'enable':
      case 'disable': state = await client.retain(kind === 'enable'); break;
      case 'erase': state = await client.erase(entry.source); break;
      case 'remove': state = await client.remove(); break;
      case 'voice': state = await client.resetVoice(); break;
      case 'all': state = await client.forget(); break;
      default: state = await client.edit(entry.id, text);
    }
    if (session !== s) return;
    s.writing = false;
    clearEdit();
    if (kind === 'enable' || kind === 'disable') {
      update(state, true);
    } else {
      $('learning').checked = false;
      audio.stopObservation();
      restoreEntity(state);
    }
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
  endPreview();
  if (active) {
    clearTimeout(active.timeout);
    active.controller.abort();
    active = null;
  }
  audio.close();
  resetAttunement();
  clearEdit();
  clearStudio();
  $('workspace').hidden = $('session').hidden = $('options').hidden = true;
  $('gate').hidden = $('guest').hidden = false;
  $('settings').setAttribute('aria-expanded','false');
  $('inspect').setAttribute('aria-pressed','true');
  document.body.classList.remove('solo');
  $('observer').hidden = false;
  for (const key of ['log','confidence','entries','cause','intent','delivery','goals','signals',
    'status','warning','draft','receipt','reason','verdict','score','renderer','preference','reading',
    'voice-status','changes','takes','audition-note']) $(key).textContent = '';
  for (const key of ['service','history','allow','aloud','sound','learning','develop']) $(key).checked = false;
  $('current').onclick = $('original').onclick = null;
  $('voice-details').open = false;
  $('voice').selectedIndex = 0;
  $('speed').value = '1.35';
  $('speed').oninput();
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
  $('learning').checked = $('sound').checked && $('develop').checked && config.instrument;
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
    restoreEntity(state, {attach:true});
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
  $('new-entity').onclick = newEntity;
  $('export-profile').onclick = () => {
    if (!session?.entity || active || editing || session.writing) return;
    activity();
    const json = JSON.stringify(portableProfile(session.entity), null, 2);
    const url = URL.createObjectURL(new Blob([json], {type:'application/json'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'entity-profile.json';
    try { link.click(); }
    finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
  };
  $('dismiss').onclick = clearEdit;
  $('creator').oncancel = event => {
    event.preventDefault();
    if (!session?.writing) clearEdit();
  };
  $('create-form').onsubmit = event => {
    event.preventDefault();
    changeStudio('create', creation());
  };
  $('remove').onclick = () => edit('remove');
  $('retain').onclick = () => edit(session?.retaining ? 'disable' : 'enable');
  $('probe').onclick = () => {
    if ($('message').value) { $('message').focus(); return; }
    send('Do you remember me?');
    if (innerWidth <= 740) $('log').scrollIntoView({block:'center'});
  };
  $('preview-voice').onclick = () => hear($('preview-voice'), voicePlan());
  for (const id of ['steady','pitch','pauses']) $(id).onclick = () => hear($(id), voicePlan(), id);
  $('attune').onchange = () => {
    activity();
    if (!$('attune').checked) audio.stopMic();
    clearTone();
    controls();
  };
  $('model').onchange = $('voice').onchange = $('speed').onchange = () => changeStudio('configure', settings());
  $('history').onchange = controls;
  $('speed').oninput = () => { $('rate').textContent = Number($('speed').value).toFixed(2) + '×'; };
  $('develop').onchange = () => {
    if ($('develop').checked) $('aloud').checked = true;
  };
  $('aloud').onchange = () => {
    if (!$('aloud').checked) $('develop').checked = false;
  };
  $('sound').onchange = $('learning').onchange = async event => {
    activity();
    if (event.target === $('learning') && $('learning').checked) $('sound').checked = true;
    if (!$('sound').checked || $('voice').value !== 'own') $('learning').checked = false;
    if (!$('learning').checked) audio.stopObservation();
    session.skipped = '';
    warn('');
    controls();
    await prepare(session);
    if (session) controls();
  };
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
    endPreview();
    if (listening || requesting) { audio.stopMic(); return; }
    warn('');
    clearTone();
    requesting = true;
    controls();
    prepare(session);
    audio.startMic($('service').checked, config.meter && $('attune').checked ? utteranceMeter() : null);
  };
  $('forget').onclick = () => edit('all');
  $('reset-voice').onclick = () => edit('voice');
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
    if (event.key === 'Escape' && !editing) { endPreview(); disarm(); stop(); }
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
      const instrument = device.engine === 'Organism' && device.voices.includes('Velvet');
      $('voice-consent').hidden = $('override').hidden = $('learning-choice').hidden = $('listen').hidden = !instrument;
      $('development').hidden = false;
      $('preview-voice').hidden = !instrument;
      $('engine').title = device.engine + ' voice';
      setupChoices(meta);
      config = {...meta, instrument, meter:device.engine === 'Organism'};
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
