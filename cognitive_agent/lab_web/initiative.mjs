import {effectiveTraits, percent} from './relationships.mjs';

// Time spent thinking or moving the experiment clock is not a conversational pause.
// Only a completed human exchange can open a new opportunity.
export function createPause({allowed, evaluate, result, status,
  clock = () => performance.now(), later = setTimeout, clear = clearTimeout}) {
  let timer, request, started, silence, generation = 0;
  function cancel() {
    ++generation;
    clear(timer);
    timer = null;
    request?.abort();
    request = null;
  }
  function schedule(ms) {
    const id = generation;
    if (clock() + ms - started > 60000) {
      status('Waiting for another turn');
      return;
    }
    timer = later(async () => {
      timer = null;
      if (id !== generation || !allowed() || clock() - started > 60000) return;
      const quiet = Math.floor((clock() - silence) / 1000);
      request = new AbortController();
      const controller = request;
      status('Considering a follow-up…');
      const deadline = later(() => controller.abort(), 15000);
      try {
        const data = await evaluate(quiet, controller.signal);
        if (id !== generation || controller.signal.aborted || !allowed()) return;
        if (clock() - started > 60000) {
          status('Waiting for another turn');
          return;
        }
        request = null;
        result(data);
        const {action, retry} = data.decision;
        if (id === generation && action === 'wait' && retry > 0) schedule(retry * 1000);
      } catch {
        if (id === generation) status('Check skipped · no retry');
      } finally {
        clear(deadline);
        if (id === generation) request = null;
      }
    }, ms);
  }
  function arm() {
    cancel();
    if (!allowed()) return;
    started = silence = clock();
    status('Listening for a pause');
    schedule(6000);
  }
  function activity() {
    if (request) {
      // The server might already have called a provider. Never retry this opening.
      cancel();
      status('Yielded to you');
    } else if (timer !== null && timer !== undefined) {
      cancel();
      silence = clock();
      schedule(6000);
    }
  }
  return {arm, cancel, activity};
}

// Keep the authorizing settings with the delivered question. Sliders are
// mutable, but replay must always see the values used at the time of the check.
export async function checkInitiative(post, {turns, now, quiet, traits, model, history, generate}, signal) {
  const settings = {...traits};
  const actual = Math.min(quiet, now - turns[turns.length - 1].done);
  const response = await post({op: 'initiative', turns, now, quiet: actual, traits: settings,
    enabled: true, model, history, generate}, signal);
  return {...await response.json(), at: now, traits: settings, quiet: actual};
}

const names = {bold: 'Bold', balanced: 'Balanced', reserved: 'Reserved'};
const traits = {curiosity: 'Curiosity', caution: 'Caution', confidence: 'Social confidence'};
function paint(input) {
  input.style.setProperty('--position', (Number(input.value) * 100 / Number(input.max)) + '%');
}
const labels = {speak: 'Ask', wait: 'Wait', reflect: 'Reflect', hold: 'Hold'};
const $ = id => document.getElementById(id);
const node = (type, text, cls = '') => {
  const element = document.createElement(type);
  element.textContent = text;
  element.className = cls;
  return element;
};
const signed = n => (n > 0 ? '+' : '') + n.toFixed(2);

function showDecision(host, decision, source, expanded = !!host.querySelector('details[open]')) {
  host.textContent = '';
  const {action, topic, score, threshold, reason, terms, question, candidate} = decision;
  const title = node('div', '', 'line');
  const label = action === 'wait' ? 'Wait ' + decision.retry + 's' : labels[action];
  title.append(node('span', label, 'verdict ' + action), node('span', topic, 'subject'));
  host.append(title, node('p', reason));
  if (question || candidate) {
    host.append(node('small', action === 'speak' ? (source || 'Proposed question') : 'Held back'),
      node('p', question || candidate, 'question'));
  }
  if (Object.keys(terms).length) {
    const detail = node('details', '');
    detail.open = expanded;
    const timing = node('div', '', 'line');
    timing.append(node('span', 'Minimum pause'), node('span', decision.delay + 's'));
    detail.append(node('summary', 'Score ' + score.toFixed(2) + ' · threshold ' + threshold.toFixed(2)), timing);
    for (const [key, value] of Object.entries(terms)) {
      const row = node('div', '', 'line');
      row.append(node('span', key.replace(/_/g, ' ')), node('span', signed(value)));
      detail.append(row);
    }
    host.append(detail);
  }
}

const reactions = {
  encouraged: 'Encouraged', neutral: 'Neutral', interrupted: 'Interrupted', quiet: 'Quiet requested'
};

function showReactions(data) {
  $('sample-text').textContent = 'Lumen asked “' + data.question + '”';
  $('second-pause').textContent = 'After a minute, the same person asks “' + data.opportunity +
    '” Each trial ends with a ' + data.quiet + 's pause.';
  const list = $('outcomes');
  const open = new Map(Array.from(list.querySelectorAll('.outcome[open]'),
    item => [item.dataset.key, !!item.querySelector('details[open]')]));
  list.textContent = '';
  for (const [key, label] of Object.entries(reactions)) {
    const decision = data.results[key];
    const row = node('details', '', 'outcome');
    row.dataset.key = key;
    row.open = open.has(key);
    const summary = node('summary', '');
    const name = node('div', '', 'response');
    const quote = key === 'interrupted' ? 'Speech cut at the final word' : '“' + data.reactions[key] + '”';
    name.append(node('strong', label), node('small', quote));
    const change = node('div', '', 'change');
    const value = decision.feedback;
    change.append(node('small', 'Feedback'), node('span', signed(value), value > 0 ? 'positive' : value < 0 ? 'negative' : ''));
    const verdict = node('div', '', 'outcome-action');
    const suffix = decision.retry ? ' ' + decision.retry + 's' : '';
    verdict.append(node('span', labels[decision.action] + suffix, 'verdict ' + decision.action),
      node('small', Object.keys(decision.terms).length ? 'Score ' + decision.score.toFixed(2) : 'Boundary'));
    summary.append(name, change, verdict);
    const details = node('div', '', 'decision');
    showDecision(details, decision, null, open.get(key));
    row.append(summary, details);
    list.append(row);
  }
}

export function createExperiment({memory, post, getTurns, allowed, deliver, interrupt, time, stopMic}) {
  let presets, profiles, sampleTurns, selected = 'balanced', revision = 0, debounce, controller;
  let feedback = false;
  const dialog = $('experiment');
  const toggle = $('initiative');
  const status = text => { $('initiative-status').textContent = text; };
  const liveTraits = name => effectiveTraits(profiles[name], memory.adjustment);
  function showProfile() {
    if (!profiles) return;
    $('live-name').textContent = names[selected] + (memory.person
      ? ' · ' + memory.person + ' ' + percent(liveTraits(selected).confidence) + ' · memory on' : '');
  }
  const pause = createPause({
    allowed: () => toggle.checked && !dialog.open && allowed(),
    evaluate(quiet, signal) {
      return checkInitiative(post, {turns: getTurns(), now: time(), quiet, traits: liveTraits(selected),
        model: $('model').value, history: $('history').checked, generate: $('generate').checked}, signal);
    },
    result(data) {
      const {decision, source} = data;
      $('initiative-observation').hidden = false;
      $('decision-profile').textContent = names[selected] + (memory.person ? ' · ' + memory.person + ' ' + percent(data.traits.confidence) : '') + ' · ' + data.quiet + 's quiet';
      showDecision($('last-decision'), decision, data.fallback ? source + ' · ' + data.fallback : source);
      status(decision.action === 'wait' && decision.retry ? 'Rechecking in ' + decision.retry + 's'
        : decision.action === 'speak' ? 'Asked a follow-up' : 'Chose to stay quiet');
      if (decision.action === 'speak') deliver(data);
    },
    status
  });

  function suspend() {
    pause.cancel();
    if (toggle.checked) status('Ready after your next turn');
  }
  function sync() {
    showProfile();
    $('model-opt').hidden = !toggle.checked || $('model').value === 'mock';
    if ($('model-opt').hidden) $('generate').checked = false;
    $('initiative-status').hidden = !toggle.checked;
    $('initiative-bar').classList.toggle('enabled', toggle.checked);
  }
  function modelChanged() {
    $('generate').checked = false;
    suspend();
    sync();
  }
  function disable() {
    toggle.checked = false;
    pause.cancel();
    sync();
    interrupt();
  }

  function compare() {
    const id = ++revision;
    clearTimeout(debounce);
    controller?.abort();
    const sample = $('scenario').value === 'robot';
    const quiet = Number($('silence').value);
    $('seconds').textContent = quiet + 's';
    paint($('silence'));
    if (!feedback) {
      showProfile();
      $('compare-note').textContent = !sample && memory.person
        ? 'Last exchange includes ' + memory.person + '’s learned adjustment. Sliders show starting traits.'
        : 'This example uses starting traits. Enable Initiative to try the selected profile live.';
      $('sample-text').textContent = sample ? '“I built a little robot that’s learning to walk.”'
        : '“' + sampleTurns[sampleTurns.length - 1].message + '”';
    }
    $('lab-grid').setAttribute('aria-busy', 'true');
    $('compare-error').textContent = '';
    debounce = setTimeout(async () => {
      controller = new AbortController();
      try {
        const request = feedback ? {op: 'reactions', traits: profiles[selected], quiet}
          : {op: 'compare', turns: sample ? [] : sampleTurns, quiet, sample,
            profiles: Object.fromEntries(Object.keys(profiles).map(name => [name, sample ? profiles[name] : liveTraits(name)]))};
        const response = await post(request, controller.signal);
        const data = await response.json();
        if (id !== revision) return;
        if (feedback) return showReactions(data);
        const {decisions} = data;
        $('verdicts').textContent = '';
        for (const [name, decision] of Object.entries(decisions)) {
          const outcome = node('div', '');
          outcome.append(node('small', names[name]),
            node('span', labels[decision.action] + (decision.retry ? ' ' + decision.retry + 's' : ''), 'verdict ' + decision.action));
          $('verdicts').append(outcome);
          showDecision($('outcome-' + name), decision);
        }
      } catch (error) {
        if (id !== revision) return;
        $('compare-error').textContent = error.message;
        $('outcomes').textContent = $('second-pause').textContent = '';
        $('verdicts').textContent = '';
        for (const key of Object.keys(profiles)) $('outcome-' + key).textContent = '';
      } finally {
        if (id === revision) $('lab-grid').setAttribute('aria-busy', 'false');
      }
    }, 120);
  }
  function mode(showFeedback) {
    feedback = showFeedback;
    dialog.classList.toggle('feedback', feedback);
    $('show-feedback').setAttribute('aria-pressed', String(feedback));
    $('show-profiles').setAttribute('aria-pressed', String(!feedback));
    $('scenario').hidden = feedback;
    $('verdicts').hidden = feedback;
    $('next-profile').hidden = $('reactions').hidden = !feedback;
    $('next-profile').value = selected;
    $('sample-text').textContent = '';
    $('compare-intro').textContent = feedback
      ? 'Bold asks about a walking robot. Compare how four reactions affect the next decision.'
      : 'Choose a profile for live conversation. These comparisons run silently, without model calls.';
    $('compare-note').textContent = feedback
      ? 'Synthetic trial. Expand a reaction to see the next decision. A request for quiet takes priority over the score.'
      : 'Same history and clock for all three. Enable Initiative in the conversation to try the selected profile after your next turn.';
    compare();
  }
  function choose(name) {
    selected = name;
    for (const key of Object.keys(profiles)) {
      $('choose-' + key).checked = key === name;
      $('profile-' + key).classList.toggle('chosen', key === name);
    }
    sync();
  }
  function build() {
    profiles = {};
    $('profiles').textContent = '';
    for (const [name, base] of Object.entries(presets)) {
      profiles[name] = {...base};
      const card = node('section', '', 'profile-card');
      card.id = 'profile-' + name;
      const title = node('label', '', 'profile-name');
      const radio = node('input', '');
      radio.id = 'choose-' + name;
      radio.name = 'live-profile';
      radio.type = 'radio';
      radio.onchange = () => choose(name);
      title.append(radio, node('strong', names[name]));
      card.append(title);
      for (const [key, label] of Object.entries(traits)) {
        const row = node('label', '', 'trait');
        const caption = node('span', label, 'line');
        const slider = node('input', '');
        slider.type = 'range';
        slider.min = 0;
        slider.max = 100;
        slider.value = Math.round(base[key] * 100);
        slider.setAttribute('aria-label', names[name] + ' ' + label);
        const value = node('span', slider.value + '%');
        caption.append(value);
        paint(slider);
        slider.oninput = () => {
          paint(slider);
          value.textContent = slider.value + '%';
          profiles[name][key] = Number(slider.value) / 100;
          compare();
        };
        row.append(caption, slider);
        card.append(row);
      }
      const output = node('div', '', 'decision');
      output.id = 'outcome-' + name;
      card.append(output);
      $('profiles').append(card);
    }
    choose(selected);
  }
  function reset() {
    pause.cancel();
    if (dialog.open) dialog.close();
    sampleTurns = [];
    toggle.checked = false;
    $('generate').checked = false;
    $('initiative-observation').hidden = true;
    $('last-decision').textContent = '';
    $('sample-text').textContent = '';
    $('silence').value = 12;
    selected = 'balanced';
    build();
  }
  toggle.onchange = () => {
    if (!toggle.checked) return disable();
    suspend();
    sync();
  };
  $('generate').onchange = () => { suspend(); interrupt(); };
  $('compare').onclick = () => {
    suspend();
    stopMic();
    const log = getTurns();
    // Revisit the exact decision point immediately before an autonomous question.
    sampleTurns = log.slice(0, log.length && log[log.length - 1].initiative ? -1 : log.length);
    $('scenario').options[1].disabled = !sampleTurns.length;
    $('scenario').value = sampleTurns.length ? 'current' : 'robot';
    dialog.showModal();
    dialog.scrollTop = 0;
    mode(false);
  };
  $('show-profiles').onclick = () => mode(false);
  $('show-feedback').onclick = () => mode(true);
  $('next-profile').onchange = () => { choose($('next-profile').value); compare(); };
  $('scenario').onchange = compare;
  $('silence').oninput = compare;
  $('defaults').onclick = () => { build(); $('silence').value = 12; compare(); };
  $('close-experiment').onclick = () => dialog.close();
  dialog.onclose = () => {
    ++revision;
    controller?.abort();
    clearTimeout(debounce);
    sampleTurns = [];
  };
  return {
    init(values) { presets = values; reset(); },
    showProfile, arm: pause.arm, activity: pause.activity, suspend, disable, reset, modelChanged, status
  };
}
