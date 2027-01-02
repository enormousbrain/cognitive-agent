// Render only server-authorized summaries. No conversation, ID or preference
// is recovered from local storage or from an incoming link.
const $ = id => document.getElementById(id);
const models = {gemini:'Gemini Flash Lite', openai:'GPT-4.1 mini', mock:'Offline'};
const instruments = ['Velvet','Moth','Giant','Goblin','Ghost','Android'];
export const modelName = item => models[item.label] || item.name;
export const voiceName = key => key === 'own' ? 'Adaptive' : key;
export const selected = studio => studio.entities.find(item => item.id === studio.active);
// Allowlist only starting traits and provider choices. An adaptive voice belongs
// to one identity, so its measurements and learned recipe never travel here.
export function portableProfile({name, curiosity, energy, settings:{model, voice, rate}}) {
  return {version:1, name, curiosity, energy, model, explore:model,
    voice:voice === 'own' ? 'Text' : voice, input:'text', rate, fallback:'mock',
    daily_limit:100, history:false};
}

export const settings = () => ({
  model:$('model').value, voice:$('voice').value, rate:Number($('speed').value)
});

export function setupChoices(meta) {
  for (const prefix of ['', 'new-']) {
    const model = $(prefix + 'model'), voice = $(prefix + 'voice');
    model.replaceChildren();
    voice.replaceChildren();
    for (const option of meta.models) model.add(new Option(modelName(option), option.label));
    for (const value of ['own', ...instruments]) voice.add(new Option(voiceName(value), value));
  }
  for (const trait of ['curiosity', 'energy']) {
    const slider = $('new-' + trait);
    slider.oninput = () => { $(trait + '-value').textContent = slider.value + '%'; };
  }
}

export function resetForm() {
  $('create-form').reset();
  $('new-curiosity').oninput();
  $('new-energy').oninput();
  $('create-error').textContent = '';
}

export function creation() {
  return {
    name:$('new-name').value.trim(), curiosity:Number($('new-curiosity').value)/100,
    energy:Number($('new-energy').value)/100,
    settings:{model:$('new-model').value, voice:$('new-voice').value, rate:1.35}
  };
}

export function restoreChoices(current, config) {
  const {model, voice, rate} = current.settings;
  const available = config.models.some(x => x.label === model);
  $('model').querySelector('option:disabled')?.remove();
  if (!available) {
    const fallback = new Option('Unavailable · Offline', model);
    fallback.disabled = true;
    $('model').add(fallback);
  }
  $('model').value = model;
  $('voice').value = voice;
  $('speed').value = rate;
  $('speed').oninput();
  $('history').checked = false;
  if (!available) return 'The saved model is unavailable. Using Offline until you choose a model.';
  return config.instrument ? '' : 'Organism is unavailable. Spoken replies will use the browser voice.';
}

export function renderStudio(studio, select) {
  const current = selected(studio);
  $('new-entity').hidden = studio.entities.length >= studio.limit;
  $('roster').replaceChildren();
  for (const [index, item] of studio.entities.entries()) {
    const active = current.id === item.id;
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.slot = index;
    button.setAttribute('aria-pressed', String(active));
    button.setAttribute('aria-label', item.name);
    button.title = item.name + ' · ' + item.count + ' saved exchanges';
    if (active) $('workspace').dataset.slot = index;
    const label = document.createElement('span'), detail = document.createElement('small');
    label.textContent = item.name;
    detail.textContent = (models[item.settings.model] || item.settings.model) +
      ' · ' + voiceName(item.settings.voice);
    button.append(label,detail);
    button.onclick = () => { if (!active) select(item.id); };
    $('roster').append(button);
  }
  const {name, experience} = studio.recognition;
  $('entity-name').textContent = current.name;
  $('message').placeholder = 'Message ' + current.name + '…';
  $('hello').textContent = 'Say hello to ' + current.name;
  $('known').textContent = name ? 'Knows you as ' + name : 'Introduce yourself with “Call me…”';
  $('detail').textContent = experience ? '“' + experience + '”' : '';
  $('traits').textContent = 'Starting curiosity ' + Math.round(100*current.curiosity) +
    '% · Energy ' + Math.round(100*current.energy) + '%';
  $('identifier').textContent = current.id;
  $('remove').hidden = current.id === studio.entities[0].id;
}

function label(tag, text, cls = '') {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}

const percent = value => Math.round(value * 100) + '%';

// Display the active server projection only. The browser never infers a
// memory or sends text from this inspector back to a model or the service.
export function renderRetention(retention, erase) {
  $('retention').hidden = !retention;
  for (const id of ['retention-status','kept-count','themes','memories','retain'])
    $(id).replaceChildren();
  const {enabled, memories = [], themes = [], last} = retention || {};
  $('kept').hidden = !enabled || !memories.length;
  if ($('kept').hidden) $('kept').open = false;
  if (!retention) return;
  $('retain').textContent = enabled ? 'Turn off…' : 'Enable…';
  $('retention-status').textContent = !enabled ?
    'Long-term memory is off. Let this entity choose what to keep beyond the recent conversation.' :
    last ? (last.kept ? 'Kept' : 'Passed over') + ' #' + last.source + ' · ' + last.reason :
      'Long-term memory is on. This entity can keep up to six memories from new exchanges.';
  if ($('kept').hidden) return;
  $('kept-count').textContent = memories.length + (memories.length === 1 ? ' memory' : ' memories') +
    ' · Inspect or forget';
  if (themes.length) {
    $('themes').append(label('strong', 'Recurring interests'));
    for (const t of themes) $('themes').append(label('small',
      t.topic + ' · ' + t.days + (t.days === 1 ? ' day' : ' days') + ' · Weight ' + percent(t.weight)));
  }
  // One exchange can contribute a name and a detail. Forget acts on the source.
  const cards = new Map();
  for (const item of memories) {
    if (!cards.has(item.source)) {
      const date = new Date(item.at * 1000).toLocaleDateString([], {month:'short', day:'numeric', year:'numeric'});
      const article = document.createElement('article');
      article.append(label('small', 'Exchange #' + item.source + ' · ' + date));
      cards.set(item.source, article);
    }
    const kind = {episode:'Experience', preference:'Preference', name:'Name', note:'Note'}[item.kind];
    const scores = ['Importance ' + percent(item.importance), 'Confidence ' + percent(item.confidence)];
    if (item.kind === 'episode') scores.push('Strength now ' + percent(item.strength));
    cards.get(item.source).append(label('small', [kind, item.topic].filter(Boolean).join(' · '), 'kind'),
      label('strong', item.text), label('p', item.reason), label('small', scores.join(' · ')),
      label('small', item.open ? 'May ask on return with permission' : 'No proactive follow-up', 'scope'));
  }
  for (const [source, article] of cards) {
    const forget = label('button', 'Forget exchange #' + source, 'plain');
    forget.onclick = () => erase(source);
    article.append(forget);
    $('memories').append(article);
  }
}

export function clearStudio() {
  renderRetention(null);
  for (const key of ['roster','entity-name','known','detail','identifier','traits','hello'])
    $(key).replaceChildren();
  $('message').placeholder = 'Message…';
  $('profile').open = false;
  $('remove').hidden = true;
  if ($('creator').open) $('creator').close();
  resetForm();
}
