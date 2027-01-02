import {createAudio} from './lumen-audio.mjs';

const $ = id => document.getElementById(id);
const defaults = {version:1, name:'', curiosity:.6, energy:.7, model:'mock', explore:'mock',
  fallback:'mock', input:'text', voice:'Text', rate:1.35, history:false, daily_limit:100};
const voices = ['Text','System','Velvet','Moth','Giant','Goblin','Ghost','Android'];
const colors = ['#86e9ce','#ffba81','#bea6ff','#9dd6ff'];
const cloud = document.getElementById('account');
let account, cloudPost, guide;
let meta, current, busy = false, creating = false, audio, speaking, mic = false;
const records = new Map();
let face;
if ($('face').getContext) {
  import('./bot.mjs').then(({attachFace}) => { face = attachFace($('face')); })
    .catch(() => { $('face').hidden = true; });
}
const label = id => meta.models.find(x => x.label === id)?.name || id;
const dot = id => colors[Array.from(records.keys()).indexOf(id) % colors.length] || colors[0];
const warning = message => $('error').textContent = message;
const canUse = value => voices.indexOf(value) < 2 || meta.organism;
const ready = () => meta && !busy;
const scope = () => ({id:current.id, revision:current.revision});

async function post(body) {
  if (cloud) {
    if (!account) throw Error('Sign in to continue.');
    if (body.action === 'turn') body.request_id = crypto.randomUUID();
    try {
      return await cloudPost({...body, account:account.id});
    } finally {
      // An admitted turn can count even when the model fails.
      if (['turn','create','delete'].includes(body.action)) {
        updateAllowance().catch(() => warning('Could not refresh account usage.'));
      }
    }
  }
  const res = await fetch(meta.hosted ? '/api/lumen' : '/api/console', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify(meta.hosted ? {op:'sandbox', ...body} : body)
  });
  const value = await res.json();
  if (!res.ok) throw Error(value.error || 'Request failed');
  return value;
}

async function task(fn) {
  if (busy) return;
  busy = true;
  warning('');
  $('main').inert = true;
  $('main').setAttribute('aria-busy','true');
  try { await fn(); }
  catch (error) {
    const messages = {
      turn_limit:'Turn limit reached. Check the daily meter and entity settings, or retry in a minute.',
      provider_daily_limit:'The shared model allowance resets at midnight UTC. Choose Offline to keep experimenting.',
      entity_limit:'You’ve reached your entity limit. Edit an existing entity to try a different setup.',
      billing_conflict:'Your subscription changed. Refresh before trying again.',
      billing_unavailable:'Unable to reach billing. Refresh before trying again.'
    };
    warning(cloud && Object.hasOwn(messages,error.message) ? messages[error.message] : error.message.replaceAll('_',' '));
  }
  finally {
    $('main').inert = false;
    $('main').removeAttribute('aria-busy');
    busy = false;
  }
}

function hideKey() {
  $('secret').hidden = true;
  $('token').textContent = '';
}

function stop() {
  face?.rest();
  hideKey();
  speaking?.abort();
  audio?.close();
  mic = false;
  audio = null;
}

function tabs(pane) {
  stop();
  for (const button of document.querySelectorAll('[data-pane]')) {
    const chosen = button.dataset.pane === pane;
    button.setAttribute('aria-pressed', String(chosen));
    $(button.dataset.pane).hidden = !chosen;
  }
  if (pane === 'edit' && !creating) populate(current.config);
  if (pane === 'play') chat();
  if (pane === 'integrate') integrations();
}

const templates = {
  "Codex": "[mcp_servers.enormous_brain]\ncommand = \"/absolute/path/to/cognitive-agent/.venv/bin/python\"\nargs = [\"-I\", \"/absolute/path/to/cognitive-agent/examples/mcp/serve.py\"]\nenv_vars = [\"EB_ENTITY_ID\", \"EB_API_KEY\", \"EB_BASE_URL\"]",
  "Claude Code": "{\n  \"mcpServers\": {\n    \"enormous_brain\": {\n      \"type\": \"stdio\",\n      \"command\": \"/absolute/path/to/cognitive-agent/.venv/bin/python\",\n      \"args\": [\"-I\", \"/absolute/path/to/cognitive-agent/examples/mcp/serve.py\"],\n      \"env\": {\n        \"EB_ENTITY_ID\": \"${EB_ENTITY_ID}\",\n        \"EB_API_KEY\": \"${EB_API_KEY}\",\n        \"EB_BASE_URL\": \"${EB_BASE_URL:-http://127.0.0.1:8765}\"\n      }\n    }\n  }\n}"
};
function renderMcp() {
  $('template').textContent = templates[$('client').value] || templates.Codex;
  $('mcp-env').textContent = meta.hosted ?
    'Set EB_ENTITY_ID to the local ID created on import. Set EB_API_KEY to a local Read key and EB_BASE_URL to the local lab origin.' :
    'Set EB_ENTITY_ID to ' + current.id + ', EB_API_KEY to your Read key and EB_BASE_URL to http://127.0.0.1:' + location.port + '.';
}
$('client').onchange = renderMcp;

function reveal(token) {
  if (document.hidden) return warning('Key issued while hidden. Rotate the key before use.');
  $('copy').textContent = 'Copy';
  $('token').textContent = token;
  $('secret').hidden = false;
}

function cloudKey(row,key) {
  const options = key.revoked ? ['rotate','forget'] : ['rotate','revoke'];
  for (const action of options) {
    const control = document.createElement('button');
    control.textContent = action === 'forget' ? 'Erase' : action === 'revoke' ? 'Revoke' :
      key.revoked ? 'Reactivate' : 'Rotate';
    if (action !== 'rotate') control.className = 'danger';
    control.onclick = () => {
      const question = {
        rotate:'Issue a new key for the same relationships? Old credentials and sessions will stop working.',
        revoke:'Disable this key and its sessions? Conversations will remain available for reactivation.',
        forget:'Permanently erase this integration and all of its relationships and memories?'
      };
      if (!confirm(question[action])) return;
      task(async () => {
        hideKey();
        const result = await post({action,...scope(),key_id:key.id});
        if (action === 'rotate') reveal(result.token);
        await refreshKeys();
      });
    };
    row.append(control);
  }
}

function integrations() {
  if (!cloud) renderMcp();
  if (cloud) {
    $('connections').hidden = false;
    guide($('connections'), current);
  }
  $('access').hidden = meta.hosted;
  $('pilot').hidden = !meta.hosted;
  if (meta.hosted) return;
  $('keys').replaceChildren();
  $('sample').textContent = [
    'export EB_BASE_URL=' + location.origin, 'export EB_ENTITY_ID=' + current.id,
    "python - <<'PY'", 'from cognitive_agent.sdk import EntityClient',
    'client = EntityClient.from_env()', 'print(client.describe())',
    '# With read + talk permission, uncomment to send one turn.',
    '# print(client.turn("Hello")["reply"])', 'PY'
  ].join('\n');
  $('endpoint').textContent = location.origin + '/v1/entities/' + current.id;
  if (cloud) {
    const url = 'https://enormousbrain.com/entities/v1/' + current.id;
    $('key-intro').textContent = 'Create one key per integration. For multiple people, mint a session with a distinct opaque subject for each person. Rotation and revocation preserve their separate histories.';
    $('quickstart').textContent = 'Your endpoint';
    $('key-help').textContent = 'Use a backend secret manager for EB_API_KEY. Never put the key in a web page or a mobile app.';
    $('sample').textContent = 'curl "' + url + '" -H "Authorization: Bearer $EB_API_KEY"';
    $('endpoint').textContent = 'POST ' + url + '/turns · Read + talk';
  }
  for (const key of current.keys) {
    const row = document.createElement('div'), label = document.createElement('span');
    row.className = 'row key';
    label.textContent = key.label + ' · ' + (key.scope === 'talk' ? 'read + talk' : 'read') +
      ' · ' + key.used + ' turns';
    if (cloud) {
      label.textContent += ' in 24h' + (key.revoked ? ' · Revoked' : '');
      row.append(label);
      cloudKey(row,key);
      $('keys').append(row);
      continue;
    }
    const revoke = document.createElement('button');
    revoke.textContent = 'Revoke';
    revoke.className = 'danger';
    revoke.onclick = () => {
      if (!confirm('Revoke this key and its sessions and delete its conversation?')) return;
      task(async () => {
        hideKey();
        await post({action:'revoke',...scope(),key_id:key.id});
        await refreshKeys();
      });
    };
    row.append(label,revoke);
    $('keys').append(row);
  }
}

async function refreshKeys() {
  current = await post({action:'get',id:current.id});
  records.set(current.id,current);
  integrations();
}

$('issue').onsubmit = event => {
  event.preventDefault();
  task(async () => {
    hideKey();
    const answer = await post({action:'issue',...scope(),label:$('grant').value,scope:$('scope').value});
    $('issue').reset();
    reveal(answer.token);
    await refreshKeys();
  });
};
$('copy').onclick = () => task(async () => {
  await navigator.clipboard.writeText($('token').textContent);
  $('copy').textContent = 'Copied';
});
$('hide').onclick = hideKey;
document.addEventListener('visibilitychange',() => { if (document.hidden) stop(); });

let meterEpoch = 0;
async function updateAllowance() {
  const epoch = ++meterEpoch;
  const {used,limit,count,capacity,plan} = await post({action:'usage'});
  if (epoch !== meterEpoch) return;
  $('allowance').hidden = false;
  $('plan').textContent = plan === 'studio' ? 'Studio' : 'Free beta · No card required';
  $('totals').textContent = count + ' of ' + capacity + ' entities';
  $('meter').max = limit;
  $('meter').value = used;
  $('meter-label').textContent = used + ' / ' + limit + ' turns today · UTC';
}
async function refreshAccount() {
  const actions = {checkout:'https://checkout.stripe.com', portal:'https://billing.stripe.com'};
  for (const id of Object.keys(actions)) $(id).hidden = true;
  $('review').hidden = true;
  await Promise.all([updateAllowance(), (async () => {
    try {
      const state = await post({action:'billing'});
      if (!state.enabled) return;
      $('review').hidden = !state.review;
      for (const [action, origin] of Object.entries(actions)) {
        if (!state[action]) continue;
        $(action).hidden = false;
        $(action).onclick = () => task(async () => {
          hideKey();
          const destination = new URL((await post({action})).url);
          if (destination.origin !== origin || destination.username || destination.password) {
            throw Error('Unable to open billing.');
          }
          location.assign(destination.href);
        });
      }
    } catch {
      warning('Could not load billing. Use Refresh to try again.');
    }
  })()]);
}
if (cloud) $('refresh').onclick = () => task(refreshAccount);

function roster() {
  $('count').textContent = records.size;
  $('roster').replaceChildren();
  for (const {id, config} of records.values()) {
    const item = document.createElement('button');
    item.style.setProperty('--dot', dot(id));
    item.setAttribute('aria-pressed', String(!creating && current?.id === id));
    const name = document.createElement('span'), detail = document.createElement('small');
    name.textContent = config.name;
    detail.textContent = label(config.model) + ' · ' + config.voice;
    item.append(name, detail);
    item.onclick = () => select(id);
    $('roster').append(item);
  }
}

function display(item) {
  creating = false;
  current = item;
  if (item) records.set(item.id, item);
  roster();
  $('empty').hidden = !!item;
  $('main').hidden = !item;
  $('message').value = '';
  $('issue').reset();
  $('link').hidden = meta.hosted;
  document.querySelector('.tabs').hidden = false;
  if (!item) return;
  document.querySelector('.identity .orb').style.setProperty('--dot',dot(item.id));
  $('title').textContent = item.config.name;
  $('id').textContent = item.id;
  $('link').textContent = 'Copy link';
  if (!meta.hosted) history.replaceState(null,'','#'+item.id);
  tabs('play');
}

function select(id) {
  if (!ready()) return;
  stop();
  task(async () => display(meta.hosted ? records.get(id) : await post({action:'get',id})));
}

function populate(config) {
  const cfg = {...config};
  let unavailable = false;
  for (const key of ['model','explore']) {
    if (!meta.models.some(item => item.label === cfg[key])) {
      unavailable = true;
      cfg[key] = 'mock';
    }
  }
  if (!canUse(cfg.voice)) { cfg.voice = 'Text'; unavailable = true; }
  if (unavailable) warning('Some bindings are unavailable here. Review the offline or text substitutions before saving.');
  for (const key of Object.keys(defaults)) {
    if (key === 'version') continue;
    if (key === 'history') $(key).checked = cfg[key];
    else $(key).value = ['curiosity','energy'].includes(key) ? Math.round(cfg[key]*100) : cfg[key];
  }
  $('name').readOnly = !creating;
  $('save').textContent = creating ? 'Create entity' : 'Save changes';
  $('delete').hidden = creating;
  updateLabels();
}

function updateLabels() {
  $('c').value = $('curiosity').value+'%';
  $('e').value = $('energy').value+'%';
  $('r').value = Number($('rate').value).toFixed(2)+'×';
}

function start(config = defaults) {
  $('issue').reset();
  creating = true;
  $('empty').hidden = true;
  $('main').hidden = false;
  document.querySelector('.tabs').hidden = true;
  $('link').hidden = true;
  $('title').textContent = 'New entity';
  $('id').textContent = 'New ID · empty memory';
  roster();
  tabs('edit');
  populate(config);
}

function configuration() {
  const cfg = {...defaults};
  for (const key of Object.keys(cfg)) {
    if (key === 'version') continue;
    if (key === 'history') cfg[key] = $(key).checked;
    else if (typeof cfg[key] === 'number') cfg[key] = Number($(key).value);
    else cfg[key] = $(key).value.trim();
  }
  cfg.curiosity /= 100;
  cfg.energy /= 100;
  return cfg;
}

const empty = () => ({version:1, next:1, entries:[], quiet:false});
$('profile').onsubmit = event => {
  event.preventDefault();
  task(async () => {
    const config = configuration();
    let next;
    if (meta.hosted) {
      const checked = await post({action:'validate',config});
      next = creating ? {...checked,revision:1,used:0,memory:empty()}
        : {...current,config:checked.config,revision:current.revision+1};
    } else next = await post(creating ? {action:'create',config} : {action:'save',...scope(),config});
    display(next);
  });
};
$('profile').oninput = updateLabels;
$('new').onclick = () => ready() && task(() => start());
$('cancel').onclick = () => display(current);
$('delete').onclick = () => {
  if (!confirm('Permanently delete this entity, its conversations and integrations?')) return;
  task(async () => {
    if (!meta.hosted) await post({action:'delete',...scope()});
    records.delete(current.id);
    history.replaceState(null,'',location.pathname);
    const id = records.keys().next().value;
    display(!id || meta.hosted ? records.get(id) : await post({action:'get',id}));
  });
};
$('clear').onclick = () => {
  if (!confirm('Erase the playground conversation? Usage counts will remain.')) return;
  stop();
  task(async () => display(meta.hosted ? {...current,memory:empty(),receipt:null}
    : await post({action:'clear',...scope()})));
};
$('link').onclick = () => task(async () => {
  await navigator.clipboard.writeText(location.href);
  $('link').textContent = 'Copied';
});
$('export').onclick = () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(current.config,null,2)],{type:'application/json'}));
  link.download = current.config.name+'.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),1000);
};
$('import').onclick = () => ready() && $('file').click();
$('file').onchange = () => task(async () => {
  const file = $('file').files[0];
  $('file').value = '';
  if (!file || file.size > 4096) throw Error('Choose a small exported profile.');
  let config;
  try { config = JSON.parse(await file.text()); } catch { throw Error('Invalid JSON profile.'); }
  if (!config || config.version !== 1 || Object.keys(config).length !== Object.keys(defaults).length ||
      Object.keys(defaults).some(k => typeof config[k] !== typeof defaults[k]) ||
      !voices.includes(config.voice)) throw Error('Use a version 1 profile without extra fields.');
  start(config);
});

function bubble(name, text, who) {
  const row = document.createElement('article'), by = document.createElement('b');
  row.className = who;
  by.textContent = name;
  row.append(by, text);
  $('transcript').append(row);
}

function chat() {
  const {used,config,receipt,memory} = current;
  const trace = $('transcript');
  trace.replaceChildren();
  if (!memory.entries.length) {
    const hint = document.createElement('p');
    hint.textContent = 'Try “What should I call you?” or “I’m building a robot.”';
    trace.append(hint);
  }
  for (const turn of memory.entries) {
    bubble('You',turn.message,'you');
    bubble(config.name,turn.reply,'entity');
  }
  trace.scrollTop = trace.scrollHeight;
  $('bindings').textContent = label(config.model)+' · '+config.voice+' · '+config.input;
  $('usage').textContent = used+' / '+config.daily_limit+(meta.hosted ? ' this tab' : ' turns today · UTC');
  $('signal').textContent = receipt ? [receipt.delivery, receipt.intent, receipt.route === 'explore' ?
    'evidence' : 'conversation', receipt.source, receipt.elapsed_ms+' ms'].join(' · ') : 'Awaiting first turn';
  $('privacy').textContent = [
    config.input === 'browser' ? 'Browser recognition may send audio to its service.' : '',
    [config.model,config.explore].every(x => x === 'mock') ? 'Offline replies.' :
      'A configured model may receive the current message and public cues'+(config.history?' plus recent history.':'.'),
    'Last 32 exchanges kept '+(meta.hosted?'in this tab.':cloud?'in this workspace.':'on this host.')
  ].join(' ').trim();
  $('mic').hidden = config.input === 'text';
  $('mic').textContent = 'Mic';
}

async function device() {
  if (!audio) {
    const source = audio = createAudio({
      onDraft: text => { if (source === audio && text) $('message').value = text; },
      onTurn: text => {
        if (source !== audio || !ready()) return;
        source.stopMic();
        $('message').value = text;
        $('chat').requestSubmit();
      },
      onInterrupt: () => speaking?.abort(),
      onError: error => { if (source === audio) warning(String(error)); },
      onMic: value => { if (source === audio) { mic = value; $('mic').textContent = value?'Stop':'Mic'; } }
    });
    await source.init(meta.organism && current.config.voice !== 'System',meta.physical);
    if (source !== audio) return;
  }
  return audio;
}

$('mic').onclick = async () => {
  if (mic) return audio.stopMic();
  try {
    const source = await device();
    if (source) await source.startMic(current.config.input === 'browser');
  } catch { stop(); warning('Could not start recognition. Type a message instead.'); }
};

$('chat').onsubmit = async event => {
  event.preventDefault();
  const message = $('message').value.trim();
  if (!message || !ready()) return;
  audio?.stopMic();
  speaking?.abort();
  const {id,config,memory,used} = current;
  const controller = speaking = new AbortController();
  let prepared, result;
  await task(async () => {
    if (meta.hosted && used >= config.daily_limit) throw Error('Tab limit reached. Adjust the limit in Configure.');
    if (config.voice !== 'Text') {
      prepared = device().then(async source => {
        if (!source || !canUse(config.voice)) return;
        await source.prepare(config.voice,config.rate);
        return source;
      }).catch(() => null);
    }
    $('signal').textContent = 'Thinking…';
    try {
      const answer = await post(meta.hosted ? {id,config,memory,message} : {action:'turn',...scope(),message});
      current = meta.hosted ? {...current,...answer,used:used+1} : answer;
      records.set(id,current);
      result = current.receipt;
      $('message').value = '';
    } finally { chat(); }
  });
  if (!result || controller.signal.aborted) return;
  face?.show(result.delivery);
  $('message').focus();
  if (!prepared) return;
  try {
    const source = await prepared;
    if (controller.signal.aborted) return;
    if (!source) throw Error();
    await source.speak(result.reply,result.delivery,controller.signal,() => {});
  } catch {
    if (!controller.signal.aborted) warning('Voice unavailable here. The text reply is complete.');
  }
};

for (const button of document.querySelectorAll('[data-pane]')) {
  button.onclick = () => { warning(''); tabs(button.dataset.pane); };
}
addEventListener('pagehide',stop);
addEventListener('hashchange',() => {
  const id = location.hash.slice(1);
  if (ready() && !meta.hosted && records.has(id)) select(id);
});

export function loadWorkspace(user, request) {
  account = user;
  cloudPost = request;
  return task(async () => {
  meta = cloud ? await post({action:'models'}) : await (await fetch('/api/lumen')).json();
  $('mode').textContent = cloud ? 'Developer beta' : meta.hosted ? 'Sandbox' : 'Local host';
  $('notice').textContent = cloud ? 'Usage includes playground and API turns. Model-enabled entities also share a beta-wide daily allowance.' : meta.hosted ?
    'Sandbox · Profiles, chat and the demo limit reset on reload. Export a profile to keep it.' :
    'Local workspace · Profiles and playground history stay on this host.';
  for (const item of meta.models) {
    for (const key of ['model','explore']) $(key).add(new Option(item.name,item.label));
  }
  for (const name of voices.filter(canUse)) {
    $('voice').add(new Option(voices.indexOf(name) > 1?'Organism · '+name:name,name));
  }
  if (cloud) {
    guide = (await import('./connect.mjs')).renderGuide;
    await refreshAccount();
  }
  if (meta.hosted) {
    for (const [name, curiosity, energy] of [['Sol',.85,.7],['Nova',.42,.52]]) {
      const id = crypto.randomUUID().replaceAll('-','');
      records.set(id,{id,config:{...defaults,name,curiosity,energy},revision:1,used:0,memory:empty()});
    }
  } else {
    for (const item of (await post({action:'list'})).entities) records.set(item.id,item);
  }
  const hash = location.hash.slice(1);
  const id = records.has(hash) ? hash : records.keys().next().value;
  display(!id || meta.hosted ? records.get(id) : await post({action:'get',id}));
  });
}
if (!cloud) loadWorkspace();
