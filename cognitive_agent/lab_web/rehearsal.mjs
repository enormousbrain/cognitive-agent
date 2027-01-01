// The Python rehearsal owns decisions. Clips and pitch contours live only in this tab.
const $ = (selector, root = document) => root.querySelector(selector);
const percent = n => Math.round(n * 100) + '%';
const change = n => (n > 0 ? '+' : '') + n + ' st';
const seconds = ms => (ms / 1000).toFixed(2) + ' s';
const voice = key => key.replace('-up', ' · lifted').replace('-down', ' · settled');
const copy = (selector, value, root) => { $(selector, root).textContent = value; };

export function readings(clips) {
  return Object.fromEntries(Object.entries(clips).map(([id, clip]) => [id, clip.measurement]));
}

// A short listening tour. Keep equal starts together, sample both lanes, then
// compare their own choices at the same endpoint. Never rerender or learn here.
export function tour(days) {
  const clips = [{day:0, lane:0, key:days[0].entities[0].personal.preferred, note:'Shared start'}];
  const tried = new Set([clips[0].key]);
  for (const {day, entities} of days) {
    // Alternate the speaker when both independently try the same sound.
    const lanes = tried.size % 2 ? [0,1] : [1,0];
    for (const lane of lanes) {
      const p = entities[lane].personal;
      if (!p.last || p.last.day !== day || tried.has(p.last.candidate)) continue;
      if (clips.length >= 6) break;
      tried.add(p.last.candidate);
      clips.push({day, lane, key:p.last.candidate, note:p.action === 'reject' ? 'Declined' : 'Trial'});
    }
  }
  days.at(-1).entities.forEach(({personal}, lane) =>
    clips.push({day:days.length-1, lane, key:personal.preferred, note:'Personal choice'}));
  return clips;
}

function synthesize(recipes, sentence, physical, notify) {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('./rehearsal-worker.mjs', import.meta.url), {type:'module'});
    const finish = data => {
      clearTimeout(timer);
      worker.terminate();
      if (data?.clips) resolve(data);
      else reject(Error('Could not measure the full set.'));
    };
    const timer = setTimeout(finish, 45000);
    worker.onerror = worker.onmessageerror = () => finish();
    worker.onmessage = ({data}) => {
      if (data.progress) notify(data.renderer + ' · Measuring ' + voice(data.progress) + '…');
      else finish(data);
    };
    worker.postMessage({recipes, sentence, physical});
  });
}

async function request(history, listener, clips) {
  const response = await fetch('/api/lumen', {method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({op:'rehearsal', version:1, history, listener, measurements:readings(clips)})});
  if (!response.ok) throw Error('Unexpected rehearsal response');
  const data = await response.json();
  if (data.version !== 1 || data.days?.length !== 31 ||
      data.source !== (Object.keys(clips).length ? 'measured' : 'example')) throw Error('Invalid replay');
  return data;
}

// Keep the buffer used for measurement. Invalidating a run also cancels a
// pending AudioContext resume or a late onended callback from a previous run.
export function player(contextFactory) {
  let context, run;
  function stop() {
    const old = run;
    run = null;
    old?.source?.stop();
    old?.end?.();
  }
  async function play(items, clips, show, progress) {
    stop();
    const owner = run = {};
    try {
      context ??= contextFactory();
      await context.resume();
      for (const item of items) {
        if (run !== owner) return;
        const {samples} = clips[item.key];
        const buffer = context.createBuffer(1, samples.length, 48000);
        buffer.copyToChannel(samples, 0);
        const source = owner.source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(context.destination);
        show(item);
        const done = new Promise(resolve => { source.onended = owner.end = resolve; });
        const start = context.currentTime + (item === items[0] ? 0 : .28);
        source.start(start);
        function tick() {
          if (run !== owner || owner.source !== source) return;
          progress(Math.max(0, Math.min(1, (context.currentTime - start) / buffer.duration)));
          requestAnimationFrame(tick);
        }
        tick();
        await done;
        source.disconnect();
        owner.source = null;
      }
      return run === owner;
    } finally {
      if (run === owner) run = null;
    }
  }
  return {play, stop, close() { stop(); context?.close(); context = null; }};
}

function scope(root, clip) {
  const svg = $('svg', root);
  svg.replaceChildren();
  if (!clip) return;
  function path(d, cls) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    el.setAttribute('d', d);
    el.setAttribute('class', cls);
    svg.append(el);
  }
  const {samples, contour, measurement} = clip;
  const w = samples.length / 160;
  let bars = '';
  for (let i = 0; i < 160; i++) {
    let peak = 0;
    for (let j = Math.floor(i*w); j < Math.floor((i+1)*w); j++) peak = Math.max(peak, Math.abs(samples[j]));
    const h = Math.max(1, Math.min(43, peak * 185));
    bars += 'M' + (1+3*i) + ' ' + (47-h) + 'v' + (2*h);
  }
  path(bars, 'r-bars');
  let line = '', next = 'M';
  contour.forEach((hz, i) => {
    if (hz == null) { next = 'M'; return; }
    const y = Math.min(91, Math.max(3, 47 - 72*Math.log2(hz / measurement.medianHz)));
    line += next + (480*i/(contour.length-1)) + ' ' + y;
    next = 'L';
  });
  path(line, 'r-pitch');
}

export function createRehearsal() {
  const root = $('#listening-lab'), pair = $('#practice-pair');
  const history = $('#trajectories'), listener = $('#request'), scrub = $('#practice-day');
  const hear = $('#audition'), both = $('#endings');
  const note = message => copy('#hearing-note', message);
  const audio = player(() => new AudioContext());
  const cards = [0,1].map(() => {
    const card = $('#rehearsal-lane').content.firstElementChild.cloneNode(true);
    pair.append(card);
    return card;
  });
  let data, clips = {}, day = 30, playing = false, busy = false, saved;
  const audible = () => data?.source === 'measured';
  const announce = () => {
    if (!audible()) return 'Saved reference measurements only. Connect Organism and reload to hear the rehearsals.';
    if (day < data.feedbackDay) return 'Both practice in private. Mira can make a request on day ' + data.feedbackDay + '.';
    return listener.value === 'none' ? 'No request. You’re hearing their own choices.' :
      'Mira prefers ' + listener.value + '. Change her request to compare the same private history.';
  };

  function transport() {
    hear.textContent = playing ? 'Stop audio' : 'Hear rehearsals';
    hear.disabled = both.disabled = busy || !audible();
    history.disabled = listener.disabled = scrub.disabled = busy || !data;
    pair.inert = $('#practice-history').inert = busy;
  }

  function plot(card, key) {
    const m = data.measurements[key];
    scope($('.r-scope', card), clips[key]);
    $('.r-scope', card).hidden = !clips[key];
    copy('.r-stats', voice(key) + '   /   ' + seconds(m.durationMs) + '   /   ' +
      Math.round(m.medianHz) + ' Hz   /   ' + change(m.finalChange), card);
  }

  function paintCard(card, lane, active) {
    const e = data.days[day].entities[lane], p = e.personal, key = p.preferred, last = p.last;
    const m = data.measurements[key], g = p.goal;
    const same = e.public === key, asked = day >= data.feedbackDay && listener.value !== 'none';
    const own = $('.r-prefer', card), social = $('.r-social', card);
    const trial = $('.r-trial button', card), button = (el, title, list) => {
      el.disabled = !audible();
      el.setAttribute('aria-label', title + ' · ' + e.label);
      el.onclick = () => play(list.map(([key, note]) => ({day, lane, key, note})));
    };
    card.classList.toggle('r-playing', !!active);
    $('.r-scope i', card).hidden = !active;
    plot(card, active?.key || key);
    copy('.r-theme', p.affinity || 'Exploring', card);
    copy('h2', e.label, card);
    copy('.r-fit', percent(p.fits[active?.key || key]) + ' fit', card);
    copy('.r-choice strong', voice(key), card);
    copy('.r-choice + .r-choice strong', voice(e.public), card);
    button(own, 'Hear personal preference', [[key, 'Personal choice']]);
    social.hidden = same;
    button(social, 'Hear voice with Mira', [[e.public, 'With Mira']]);
    copy('.r-explain', !asked ? 'No listener request. Both choices match.' : !same ?
      'Uses ' + listener.value + ' with Mira. The private preference stays intact.' :
      data.recipes[key].preset === listener.value ? 'Mira already likes this voice.' :
      'Keeps this voice. Switching would cost more than ' + Math.round(data.accommodation * 100) + ' fit points.', card);
    const label = {start:'Calibration', try:'Trying', adopt:'Adopted', reject:'Declined'};
    copy('.r-trial .tag', last ? 'Day ' + last.day + ' · ' + label[last.action] + ' ' + voice(last.candidate)
      : 'Starting voice', card);
    copy('.r-trial p', last ? voice(last.before) + ' scored ' + percent(last.beforeFit) +
      '. ' + voice(last.candidate) + ' scored ' + percent(last.measured) + (last.fresh ?
        ' against a forecast of ' + percent(last.predicted) + '.' : '.') :
      'Calibrated the three voices on the same line. No trial yet.', card);
    trial.hidden = !last;
    if (last) button(trial, 'Compare takes', [[last.before, 'Before'],[last.candidate, 'Trial on day ' + last.day]]);
    const log = $('.r-log div', card);
    log.replaceChildren();
    for (const text of [
      'Today · ' + e.experience,
      'Target · ' + seconds(g.durationMs) + ' · ' + Math.round(g.medianHz) + ' Hz · ending ' + change(g.finalChange),
      'Heard · ' + seconds(m.durationMs) + ' · ' + Math.round(m.medianHz) + ' Hz · ending ' + change(m.finalChange),
      'Pitch range ' + m.range + ' st · Voiced ' + percent(m.voiced) + ' · Longest pause ' + m.pauseMs + ' ms · Brightness ' + m.brightness.toFixed(3),
      'Fit today · ' + Object.entries(p.fits).map(([id,v]) => voice(id) + ' ' + percent(v)).join(' / '),
      'Pitch is measured in hertz. Ending changes are in semitones (st).'
    ]) {
      const row = document.createElement('p');
      row.textContent = text;
      log.append(row);
    }
  }

  function timeline() {
    const list = $('#decisions');
    list.replaceChildren();
    cards.forEach((_, lane) => {
      const row = document.createElement('div');
      const name = document.createElement('strong');
      name.textContent = data.days[0].entities[lane].label;
      row.append(name);
      for (const d of data.days) {
        const p = d.entities[lane].personal;
        if (d.day && !['adopt', 'try', 'reject'].includes(p.action)) continue;
        const b = document.createElement('button');
        const id = !d.day ? p.preferred : p.last.candidate;
        b.textContent = 'D' + d.day + '  ' + voice(id);
        b.className = p.action;
        b.dataset.day = d.day;
        b.setAttribute('aria-label', name.textContent + ' day ' + d.day + ' ' + p.action + ' ' + voice(id));
        b.onclick = () => { stop(); day = d.day; paint(); root.scrollIntoView({block:'start'}); };
        row.append(b);
      }
      list.append(row);
    });
  }

  function paint(item) {
    scrub.value = day;
    copy('#day-label', 'Day ' + day);
    cards.forEach((card, i) => paintCard(card, i, item?.lane === i ? item : null));
    for (const b of $('#decisions').querySelectorAll('button')) b.classList.toggle('now', +b.dataset.day === day);
    note(item ? 'Day ' + day + ' · ' + data.days[day].entities[item.lane].label + ' · ' +
      item.note + ' · ' + voice(item.key) : announce());
    transport();
  }

  function stop() {
    audio.stop();
    if (playing) { playing = false; paint(); }
  }
  async function play(items) {
    if (busy || !audible()) return;
    stop();
    playing = true;
    transport();
    let progress;
    try {
      if (await audio.play(items, clips, item => {
        day = item.day;
        paint(item);
        progress = $('.r-scope i', cards[item.lane]);
      }, ratio => { progress.style.left = ratio*100 + '%'; })) stop();
    } catch {
      stop();
      note('Audio unavailable. Check playback permissions and try again.');
    }
  }

  async function refresh() {
    stop();
    busy = true;
    transport();
    note('Replaying the month…');
    try {
      if (!data) {
        const [demo, meta] = await Promise.all([request(history.value, listener.value, {}),
          fetch('/api/lumen').then(r => r.ok ? r.json() : {}).catch(() => ({}))]);
        let bank;
        if (meta.organism) {
          try { bank = await synthesize(demo.recipes, demo.line, meta.physical, note); }
          catch { /* Keep the labelled example if the complete instrument is unavailable. */ }
        }
        if (bank) {
          clips = bank.clips;
          copy('#instrument', 'Organism · ' + bank.renderer + ' · 48 kHz');
        } else {
          data = demo;
          copy('#instrument', 'Example · No audio');
        }
      }
      if (Object.keys(clips).length || saved) data = await request(history.value, listener.value, clips);
      saved = [history.value, listener.value];
      copy('#line', '“' + data.line + '”');
      pair.hidden = $('#practice-history').hidden = false;
      timeline();
      paint();
    } catch {
      if (saved) [history.value, listener.value] = saved;
      note('Couldn’t load the rehearsal. Check the connection and try again.');
    } finally {
      busy = false;
      transport();
    }
  }

  hear.onclick = () => playing ? stop() : play(tour(data.days));
  both.onclick = () => play(data.days[day].entities.map(({personal},lane) =>
    ({day, lane, key:personal.preferred, note:'Personal choice'})));
  scrub.oninput = () => { stop(); day = +scrub.value; paint(); };
  history.onchange = listener.onchange = refresh;
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
  window.addEventListener('pagehide', () => { stop(); audio.close(); });
  return {open() { root.hidden = false; if (!data && !busy) refresh(); },
          hide() { root.hidden = true; stop(); }};
}
