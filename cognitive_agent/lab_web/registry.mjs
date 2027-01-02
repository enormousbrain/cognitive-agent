// Render only server-authorized summaries. No conversation, ID or preference
// is recovered from local storage or from an incoming link.
const $ = id => document.getElementById(id);
const models = {gemini:'Gemini Flash Lite', openai:'GPT-4.1 mini', mock:'Offline'};
const instruments = ['Velvet','Moth','Giant','Goblin','Ghost','Android'];
export const modelName = item => models[item.label] || item.name;
export const voiceName = key => key === 'own' ? 'Adaptive' : key;
export const selected = studio => studio.entities.find(item => item.id === studio.active);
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

export function clearStudio() {
  for (const key of ['roster','entity-name','known','detail','identifier','traits','hello'])
    $(key).replaceChildren();
  $('message').placeholder = 'Message…';
  $('profile').open = false;
  $('remove').hidden = true;
  if ($('creator').open) $('creator').close();
  resetForm();
}
