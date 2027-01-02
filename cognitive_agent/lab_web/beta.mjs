import {setupAccount} from './account.mjs';

export async function request(body) {
  const res = await fetch('/entities/console', {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body), cache:'no-store'
  });
  const value = await res.json();
  if (res.status === 401 && active) {
    document.getElementById('workspace').hidden = true;
    location.replace('/entities');
  }
  if (!res.ok) throw Error(value.error || 'request_failed');
  return value;
}

let active;
async function onUser(user) {
  if (active && user?.id !== active.id) return location.replace('/entities');
  active = user;
  const workspace = document.getElementById('workspace');
  workspace.hidden = !user;
  if (user) {
    const {loadWorkspace} = await import('./entities.mjs');
    await loadWorkspace(user,request);
  }
  document.body.classList.toggle('signed',!!user);
}
document.addEventListener('visibilitychange', async () => {
  if (!active) return;
  const workspace = document.getElementById('workspace');
  workspace.hidden = true;
  if (document.hidden) return;
  try {
    const {user} = await request({action:'session'});
    if (active?.id !== user?.id) return location.replace('/entities');
    workspace.hidden = document.hidden;
  } catch { location.replace('/entities'); }
});
addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
setupAccount(request,onUser).catch(() => {
  document.getElementById('failure').textContent = 'Unable to load your account. Reload to try again.';
});
