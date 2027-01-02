// The API owns the clock, authenticated account and durable revision. Never
// store secrets, transcript text or a resumable device claim in browser storage.
const messages = {
  email: 'Enter a valid email address.',
  delivery: 'The email could not be sent. For a lab preview use your Supabase team email.',
  code: 'Enter the latest numeric code for this address. If it expired, request a new code.',
  rate: 'Email rate limit reached. Please try again later.',
  name: 'That name is already in use. Choose another name.',
  limit: 'This preview supports Lumen and two custom entities.',
  auth: 'Your sign-in has changed or expired. Sign in again.',
  busy: 'Your Studio is active elsewhere. End that session or wait 75 seconds after closing it.',
  stale: 'Memory changed. Reopen the conversation to load the saved version.',
  lost: 'This device is no longer active. Continue privately to reconnect.',
  store: 'Memory is unavailable. Reconnect to check what was saved.',
  disabled: 'Private memory has not been configured here.',
  invalid: 'Please check the message and try again.'
};

function failure(code) {
  return Object.assign(Error(messages[code] || messages.store), {code});
}

function deviceId() {
  // Some otherwise capable mobile browsers lack randomUUID.
  const data = crypto.getRandomValues(new Uint8Array(16));
  data[6] = (data[6] & 15) | 64;
  data[8] = (data[8] & 63) | 128;
  return Array.from(data, (x, i) => ([4, 6, 8, 10].includes(i) ? '-' : '') +
    x.toString(16).padStart(2, '0')).join('');
}

export function privateClient({onLost, request = fetch, makeId = deviceId,
  now = () => Date.now(), later = setTimeout, clear = clearTimeout}) {
  let account, current, queue = Promise.resolve();
  function sequence(work) {
    const next = queue.then(work);
    queue = next.catch(() => {});
    return next;
  }

  async function send(action, fields, {signal, keepalive = false} = {}) {
    let res;
    try {
      res = await request('/api/lumen', {
        method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        headers: {'Content-Type': 'application/json'}, signal, keepalive,
        body: JSON.stringify({op:'private', action, ...fields})
      });
      if (res.ok && action === 'turn') return res;
      const data = await res.json();
      if (!res.ok) throw failure(Object.prototype.hasOwnProperty.call(messages, data.error)
        ? data.error : res.status === 400 ? 'invalid' : 'store');
      return data;
    } catch (error) {
      if (error.name === 'AbortError' || error.code in messages) throw error;
      throw failure('store');
    }
  }

  function stop(lease) {
    clear(lease.pulse);
    clear(lease.deadline);
    if (current === lease) current = null;
  }
  function lose(lease, error) {
    if (current !== lease) return;
    stop(lease);
    if (error.code === 'auth') account = null;
    onLost(error.message);
  }
  function renew(lease, state, started) {
    if (!Number.isSafeInteger(state.revision) || !Number.isInteger(state.expires) ||
        !Number.isInteger(state.now) || state.expires <= state.now) throw failure('store');
    lease.revision = state.revision;
    if (state.studio) lease.entity = state.studio.active;
    if (current !== lease) return;
    clear(lease.pulse);
    clear(lease.deadline);
    // Stop before the database lease expires, including request latency.
    lease.until = started + Math.min(70000, (state.expires - state.now - 5) * 1000);
    if (lease.until <= now()) throw failure('lost');
    lease.deadline = later(() => lose(lease, failure('lost')), lease.until - now());
    lease.pulse = later(() => {
      if (current === lease) owned('heartbeat', {}).catch(() => {});
    }, 24000);
  }
  function owned(action, fields, signal) {
    const lease = current;
    // Pin the recipient when queued. Never silently deliver an old turn
    // to the new selection once its revision arrives.
    const entity = action === 'heartbeat' ? undefined : lease?.entity;
    return sequence(async () => {
      if (!lease || lease !== current || (lease.closing && action !== 'commit')) throw failure('lost');
      if (entity && lease.entity !== entity) throw failure('stale');
      const started = now();
      try {
        if (started >= lease.until) throw failure('lost');
        const result = await send(action, {...fields, ...lease.claim, entity, revision: lease.revision},
          {signal, keepalive: action === 'commit'});
        if (action !== 'turn') renew(lease, action === 'check' ? result.state : result, started);
        if (lease !== current) throw failure('lost');
        return result;
      } catch (error) {
        if (error.name !== 'AbortError' && (['lost','auth','stale','store'].includes(error.code)
            || action === 'commit' || action === 'heartbeat')) lose(lease, error);
        throw error;
      }
    });
  }
  function leave() {
    const lease = current;
    if (!lease) return Promise.resolve();
    // pagehide can enqueue an interrupted delivery and leave in the same
    // task. Drain that receipt under the original deadline before release.
    // Requests made after leave are queued behind stop and fail closed.
    if (!lease.closing) {
      lease.closing = sequence(() => {
        stop(lease);
        return send('leave', lease.claim, {keepalive:true});
      });
    }
    return lease.closing;
  }
  return {
    session: () => sequence(async () => {
      const data = await send('session', {});
      account = data.account;
      return data;
    }),
    requestCode: email => sequence(() => send('code', {email})),
    signIn: (email, code) => sequence(async () => {
      if (typeof code !== 'string' || !/^[0-9]{6,12}$/.test(code)) throw failure('code');
      const data = await send('verify', {email, code});
      account = data.account;
      return data;
    }),
    async signOut() {
      await leave().catch(() => {});
      account = null;
      return sequence(() => send('signout', {}));
    },
    attach: (allow = false) => sequence(async () => {
      if (!account || current) throw failure(current ? 'busy' : 'auth');
      const lease = {claim: {account, device: makeId()}};
      const started = now();
      const state = await send('attach', {...lease.claim, allow});
      current = lease;
      try { renew(lease, state, started); }
      catch (error) { stop(lease); throw error; }
      return state;
    }),
    leave,
    create: ({name, curiosity, energy, settings}) => owned('create', {name, curiosity, energy, settings}),
    select: target => owned('select', {target}),
    configure: settings => owned('configure', {settings}),
    remove: () => owned('remove', {}),
    turn: ({message, model, history}, signal) => owned('turn', {message, model, history}, signal),
    commit: ({message, reply, cut, voice}) => owned('commit', {message, reply, cut,
      voice: message && !cut && reply?.trim() ? voice : undefined}),
    check: quiet => owned('check', {quiet}),
    edit: (id, text) => owned('edit', {id, text}),
    retain: enabled => owned('retain', {enabled}),
    erase: source => owned('erase', {source}),
    resetVoice: () => owned('reset_voice', {}),
    forget: () => owned('forget', {})
  };
}
