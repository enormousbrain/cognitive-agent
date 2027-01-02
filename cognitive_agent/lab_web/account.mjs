// Passkeys stay in the device's credential manager. The session lives in an
// HttpOnly cookie. Do not place invitations, flows or sign-in responses in URLs.
const encode = data => btoa(String.fromCharCode(...new Uint8Array(data)))
  .replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
const decode = data => Uint8Array.from(atob(data.replaceAll('-', '+').replaceAll('_', '/')),
  character => character.charCodeAt(0));

async function ceremony(post, registration) {
  const kind = registration ? 'register' : 'login';
  const {flow, options} = await post({action:kind + '_begin', ...registration});
  options.challenge = decode(options.challenge);
  if (registration) options.user.id = decode(options.user.id);
  const key = registration ? await navigator.credentials.create({publicKey:options})
    : await navigator.credentials.get({publicKey:options});
  if (!key) throw Error('cancelled');
  const fields = registration ? ['clientDataJSON', 'attestationObject']
    : ['clientDataJSON', 'authenticatorData', 'signature', 'userHandle'];
  const response = Object.fromEntries(fields.map(name => [name, encode(key.response[name])]));
  const credential = {type:key.type, id:key.id, rawId:encode(key.rawId), response};
  return post({action:kind + '_finish', flow, credential});
}

const errors = {
  invalid_invite: 'That invitation is already used, expired or invalid.',
  invalid_handle: 'Choose 3–32 characters, starting with a lowercase letter.',
  handle_taken: 'That handle is taken. Try another one.',
  enrollment_conflict: 'That account is already registered. Try signing in.',
  sign_in_failed: 'Your session or passkey challenge expired. Please sign in again.',
  slow_down: 'Too many requests. Please try again later.',
  forbidden: 'This account cannot create invitations.',
  cancelled: 'Passkey request cancelled. You can try again.'
};

export async function setupAccount(post, onUser) {
  const root = document.getElementById('account');
  const notice = document.createElement('p');
  notice.setAttribute('role','alert');
  notice.hidden = true;
  const find = id => root.querySelector('#' + id);
  let busy = false;

  async function run(work) {
    if (busy) return;
    busy = true;
    root.setAttribute('aria-busy','true');
    root.querySelectorAll('button').forEach(button => button.disabled = true);
    notice.textContent = '';
    notice.hidden = true;
    try { await work(); }
    catch (error) {
      const code = error.name === 'NotAllowedError' ? 'cancelled' :
        String(error.message).toLowerCase().replaceAll(' ','_');
      notice.textContent = Object.hasOwn(errors,code) ? errors[code] :
        'Could not reach your account. Check your connection and reload this page.';
    } finally {
      busy = false;
      notice.hidden = !notice.textContent;
      root.removeAttribute('aria-busy');
      root.querySelectorAll('button').forEach(button => button.disabled = false);
    }
  }

  function form() {
    root.innerHTML = `
        <h2>Developer sign-in</h2>
        <p>Use the passkey you saved when you joined the beta.</p>
        <button id="auth-signin" class="primary">Sign in with a passkey</button>
        <details>
          <summary>Have an invitation?</summary>
          <p>Choose a handle and save your passkey in a password manager you can access on your other devices. There’s no email recovery during the beta.</p>
          <form id="auth-join">
              <label>Invitation code
                <input id="auth-code" type="password" autocomplete="off" required maxlength="64" spellcheck="false">
              </label>
              <label>Developer handle
                <input id="auth-name" placeholder="orbit" required minlength="3" maxlength="32"
                  autocomplete="username" autocapitalize="none" spellcheck="false">
              </label>
            <p>Use 3–32 lowercase letters, digits, underscores or hyphens. Start with a letter.</p>
            <button class="primary">Create account with a passkey</button>
          </form>
        </details>`;
    const login = fields => run(async () => {
      if (!window.PublicKeyCredential || !navigator.credentials) {
        notice.textContent = 'Open this page in a browser with passkey support.';
        return;
      }
      const {user} = await ceremony(post, fields);
      await render(user);
    });
    find('auth-signin').onclick = () => login(null);
    find('auth-join').onsubmit = event => {
      event.preventDefault();
      login({name:find('auth-name').value.trim().toLowerCase(), invite:find('auth-code').value.trim()});
    };
  }

  function clearInvite() {
    const node = find('auth-grant');
    if (node) { node.textContent = ''; node.hidden = true; }
  }

  function account(user) {
    root.innerHTML = `
      <div class="row top"><strong id="auth-handle"></strong>
        <button id="auth-share" hidden>Invite a developer</button>
        <button id="auth-out">Sign out</button>
      </div>
      <div id="auth-grant" hidden></div>`;
    find('auth-handle').textContent = '@' + user.name;
    find('auth-out').onclick = () => run(async () => {
      clearInvite();
      await post({action:'signout'});
      await render(null);
    });
    if (!user.admin) return;
    find('auth-share').hidden = false;
    find('auth-share').onclick = () => run(async () => {
      clearInvite();
      const {invite} = await post({action:'invite'});
      if (document.hidden) return;
      const box = find('auth-grant');
      box.innerHTML = `
        <p>Share this one-time code privately with one developer. It expires in 24 hours and disappears here when you leave this tab.</p>
        <pre></pre><div class="row"><button id="auth-copy">Copy code</button>
        <button id="auth-done">Dismiss</button></div>`;
      box.querySelector('pre').textContent = invite;
      box.hidden = false;
      find('auth-done').onclick = clearInvite;
      find('auth-copy').onclick = async event => {
        const button = event.currentTarget;
        try {
          await navigator.clipboard.writeText(box.querySelector('pre').textContent);
          button.textContent = 'Copied';
        } catch { notice.hidden = false; notice.textContent = 'Select the code and copy it manually.'; }
      };
    });
  }

  async function render(user) {
    if (user) account(user);
    else form();
    root.append(notice);
    await onUser(user);
  }

  document.addEventListener('visibilitychange', () => { if (document.hidden) clearInvite(); });
  window.addEventListener('pagehide', clearInvite);
  root.replaceChildren(notice);
  return run(async () => render((await post({action:'session'})).user));
}
