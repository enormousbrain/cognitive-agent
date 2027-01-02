import {setupAccount} from './account.mjs';

export async function request(body) {
  const res = await fetch('/entities/console', {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body), cache:'no-store'
  });
  const value = await res.json();
  if (!res.ok) throw Error(value.error || 'request_failed');
  return value;
}

let active;
async function onUser(user) {
  if (active && user?.id !== active.id) return location.replace('/entities');
  active = user;
  document.body.classList.toggle('signed',!!user);
}
addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
setupAccount(request,onUser).catch(() => {
  document.getElementById('failure').textContent = 'Unable to load your account. Reload to try again.';
});
