// The API owns the clock, authenticated account and durable revision. Never
// store secrets, transcript text or a resumable device claim in browser storage.
const messages = {
  email: 'Enter a valid email address.',
  delivery: 'The email could not be sent. For a lab preview use your Supabase team email.',
  code: 'Use the latest unopened sign-in link or code for this address. If it expired, request another email.',
  rate: 'Email rate limit reached. Please try again later.',
  auth: 'Your sign-in has changed or expired. Sign in again.',
  busy: 'Lumen is active elsewhere. End that session or wait 75 seconds after closing it.',
  stale: 'Memory changed. Reopen the conversation to load the saved version.',
  lost: 'This device is no longer active. Continue privately to reconnect.',
  store: 'Memory is unavailable. Reconnect to check what was saved.',
  disabled: 'Private memory has not been configured here.',
  invalid: 'Please check the message and try again.'
};

function failure(code) {
  return Object.assign(Error(messages[code] || messages.store), {code});
}

// Only the project's single-use email proof belongs in the verification
// request. Never load the URL, follow a redirect or send the link itself.
function emailProof(value, origin) {
  let url;
  try { url = new URL(value); } catch { throw failure('code'); }
  const params = url.searchParams;
  const proof = params.get('token');
  if (url.protocol !== 'https:' || url.origin !== origin || url.username || url.password ||
      url.pathname !== '/auth/v1/verify' || url.hash || params.getAll('type').length !== 1 ||
      !['signup','magiclink','email'].includes(params.get('type')) ||
      params.getAll('token').length !== 1 || !/^[A-Za-z0-9_-]{32,128}$/.test(proof))
    throw failure('code');
  return proof;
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
  let account, authOrigin, current, queue = Promise.resolve();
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
    return sequence(async () => {
      if (!lease || lease !== current || (lease.closing && action !== 'commit')) throw failure('lost');
      const started = now();
      try {
        if (started >= lease.until) throw failure('lost');
        const result = await send(action, {...fields, ...lease.claim, revision: lease.revision},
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
      authOrigin = data.authOrigin;
      return data;
    }),
    requestCode: email => sequence(() => send('code', {email})),
    signIn: (email, code) => sequence(async () => {
      const data = /^[0-9]{6,12}$/.test(code)
        ? await send('verify', {email, code})
        : await send('verifyLink', {email, tokenHash: emailProof(code, authOrigin)});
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
    turn: ({message, model, history}, signal) => owned('turn', {message, model, history}, signal),
    commit: ({message, reply, cut}) => owned('commit', {message, reply, cut}),
    check: quiet => owned('check', {quiet}),
    edit: (id, text) => owned('edit', {id, text}),
    forget: () => owned('forget', {})
  };
}
