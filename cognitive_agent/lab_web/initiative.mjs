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

function showDecision(host, decision, source) {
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

export function createExperiment({post, getTurns, allowed, deliver, interrupt, time, stopMic}) {
  let presets, profiles, sampleTurns, selected = 'balanced', revision = 0, debounce, controller;
  const dialog = $('experiment');
  const toggle = $('initiative');
  const status = text => { $('initiative-status').textContent = text; };
  const pause = createPause({
    allowed: () => toggle.checked && !dialog.open && allowed(),
    async evaluate(quiet, signal) {
      const at = time();
      const settings = profiles[selected];
      const turns = getTurns();
      const actual = Math.min(quiet, at - turns[turns.length - 1].done);
      const res = await post({op: 'initiative', turns, now: at, quiet: actual, traits: settings, enabled: true,
        model: $('model').value, history: $('history').checked, generate: $('generate').checked}, signal);
      return {...await res.json(), at, traits: settings, quiet: actual};
    },
    result(data) {
      const {decision, source} = data;
      $('initiative-observation').hidden = false;
      $('decision-profile').textContent = names[selected] + ' · ' + data.quiet + 's quiet';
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
    $('live-name').textContent = names[selected];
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

  function compare() {
    const id = ++revision;
    clearTimeout(debounce);
    controller?.abort();
    const sample = $('scenario').value === 'robot';
    const quiet = Number($('silence').value);
    $('seconds').textContent = quiet + 's';
    paint($('silence'));
    $('sample-text').textContent = sample ? '“I built a little robot that’s learning to walk.”'
      : '“' + sampleTurns[sampleTurns.length - 1].message + '”';
    $('profiles').setAttribute('aria-busy', 'true');
    $('compare-error').textContent = '';
    debounce = setTimeout(async () => {
      controller = new AbortController();
      try {
        const response = await post({op: 'compare', turns: sample ? [] : sampleTurns,
          profiles, quiet, sample}, controller.signal);
        const {decisions} = await response.json();
        if (id !== revision) return;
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
        $('verdicts').textContent = '';
        for (const key of Object.keys(profiles)) $('outcome-' + key).textContent = '';
      } finally {
        if (id === revision) $('profiles').setAttribute('aria-busy', 'false');
      }
    }, 120);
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
    suspend();
    if (!toggle.checked) interrupt();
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
    compare();
  };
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
    arm: pause.arm, activity: pause.activity, suspend, reset, modelChanged, status
  };
}
