// Personalization exists outside the transcript. Only an adjusted numeric
// trait enters the initiative policy. The reply faculty sees no memories.
import {memoryStore} from './social-memory.mjs';

export const people = {mira: 'Mira', rowan: 'Rowan', theo: 'Theo'};
export const outcomes = {
  encouraged: 'Encouraged', engaged: 'Engaged', neutral: 'Neutral',
  interrupted: 'Interrupted', discouraged: 'Discouraged', quiet: 'Requested quiet'
};
export const percent = n => Math.round(n * 100) + '%';

export async function social(command, signal) {
  const response = await fetch('/api/lumen', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, signal,
    body: JSON.stringify({op: 'social', ...command})
  });
  if (!response.ok) throw Error('Could not evaluate this session. Reload and try again.');
  return response.json();
}

export function effectiveTraits(traits, adjustment) {
  return {...traits, confidence: Math.min(1, Math.max(0, traits.confidence + adjustment))};
}

// Always replace the contribution of this session, using its frozen starting
// memory. The latest revision ensures stale writers cannot resurrect a reset.
export function sessionWriter(store, person, snapshot, evaluate = social) {
  let {revision} = snapshot;
  const {memory} = snapshot;
  const start = memory && {version: memory.version,
    people: {mira: [], rowan: [], theo: [], [person]: memory.people[person]}};
  return {
    async prior() {
      const state = await evaluate({kind: 'summary', memory: start});
      return state.summary[person];
    },
    async record(turns) {
      const update = await evaluate({kind: 'learn', memory: start, person, turns});
      if (!update.outcomes.length) return null;
      const next = memory ? {version: memory.version,
        people: {...memory.people, [person]: update.memory.people[person]}} : update.memory;
      const saved = await store.save(revision, next);
      revision = saved.revision;
      return {latest: update.outcomes[update.outcomes.length - 1], next: update.summary[person]};
    }
  };
}

export function relationships(refresh) {
  const select = document.getElementById('person');
  const note = document.getElementById('memory-note');
  const receipt = document.getElementById('receipt');
  let store, current, pending = Promise.resolve();
  function clear() {
    current = null;
    select.value = '';
    note.textContent = 'Choose a synthetic person before talking to remember reactions across sessions.';
    receipt.textContent = '';
    refresh();
  }
  async function choose() {
    if (!select.value) return clear();
    const id = select.value;
    const session = current = {id, busy: true};
    note.textContent = 'Loading social memory…';
    receipt.textContent = '';
    refresh();
    try {
      await pending;
      if (session !== current) return;
      session.writer = sessionWriter(store, id, await store.load());
      const prior = await session.writer.prior();
      if (session !== current) return;
      session.adjustment = prior.adjustment;
      const change = Math.round(prior.adjustment * 100);
      note.textContent = prior.sessions + (prior.sessions === 1 ? ' saved session · ' : ' saved sessions · ') + (change > 0 ? '+' : '') + change +
        ' confidence points. New reactions save automatically for next time.';
      session.busy = false;
      refresh();
    } catch (error) {
      if (session !== current) return;
      clear();
      receipt.textContent = 'Guest mode. ' + error.message;
    }
  }
  function record(turns) {
    const session = current;
    if (!session?.writer || session.busy || session.failed) return;
    const last = turns[turns.length - 1];
    if (last.cancelled) return;
    if (!(last.initiative ? last.cut && last.reply : turns[turns.length - 2]?.initiative && !turns[turns.length - 2].cut)) return;
    const journal = turns.slice();
    receipt.textContent = 'Saving reaction…';
    pending = pending.then(async () => {
      if (session.failed) return;
      const saved = await session.writer.record(journal);
      if (current !== session) return;
      receipt.textContent = saved
        ? 'Saved · ' + outcomes[saved.latest] + ' · next Balanced session ' + percent(saved.next.confidence)
        : 'No reaction to remember.';
    }).catch(error => {
      session.failed = true;
      if (current === session) receipt.textContent = 'Reaction unsaved. ' + error.message;
    });
  }
  return {
    async init(hosted) {
      store = memoryStore(hosted);
      select.onchange = choose;
      const id = location.hash.slice(1);
      if (Object.prototype.hasOwnProperty.call(people, id)) {
        // The link selects a person once. Refresh always starts as Guest.
        history.replaceState(null, '', location.pathname + location.search);
        select.value = id;
        await choose();
      }
    },
    lock(locked) { select.disabled = locked || !!current?.busy; },
    get busy() { return !!current?.busy; },
    get person() { return current && !current.busy ? people[current.id] : ''; },
    get adjustment() { return current?.adjustment || 0; },
    clear, record
  };
}
