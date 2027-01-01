import {versionedStore} from './social-memory.mjs';

const people = ['mira', 'rowan', 'theo'];
const invalid = () => { throw Error('Invalid or incompatible continuity journal.'); };
const integer = (n, min, max) => Number.isInteger(n) && n >= min && n <= max;

// The Python reducer checks transitions. This storage boundary accepts only
// bounded event codes, so even a hosted preview never persists free text.
function cleanEvent(event) {
  if (!Array.isArray(event)) invalid();
  const [op, a, b, c, d, e] = event;
  switch (op) {
    case 'arrive':
      if (event.length !== 6 || !integer(a, 1, 7) || (c === 'verified' ? !people.includes(b) : b !== 'unknown')
          || !['verified', 'familiar', 'mismatch'].includes(c) || !['private', 'shared'].includes(d)
          || !['warm', 'concise'].includes(e)) invalid();
      return [op, a, b, c, d, e];
    case 'verify':
      if (event.length !== 2 || !people.includes(a)) invalid();
      return [op, a];
    case 'private':
    case 'quiet':
    case 'revoke':
      if (event.length !== 1) invalid();
      return [op];
    case 'check':
      if (event.length !== 3 || !integer(a, 1, 24) || !integer(b, 6, 60)) invalid();
      return [op, a, b];
    case 'answer':
      if (event.length !== 2 || !['worked', 'later', 'close'].includes(a)) invalid();
      return [op, a];
    default:
      invalid();
  }
}

function clean(journal) {
  const keys = ['version', 'person', 'story', 'profile', 'adjustment', 'events'];
  if (!journal || typeof journal !== 'object' || Array.isArray(journal)
      || Object.keys(journal).length !== keys.length
      || !keys.every(key => Object.prototype.hasOwnProperty.call(journal, key))) invalid();
  const {version, person, story, profile, adjustment, events} = journal;
  if (version !== 1 || !people.includes(person) || !['robot', 'garden', 'music'].includes(story)
      || !['balanced', 'bold', 'reserved'].includes(profile) || !Number.isFinite(adjustment)
      || Math.abs(adjustment) > .25 || !Array.isArray(events) || events.length > 24) invalid();
  return {version, person, story, profile, adjustment, events: Array.from(events, cleanEvent)};
}

function checkUpdate(previous, journal) {
  const events = journal.events;
  if (!previous) {
    if (events.length && (events.length !== 1 || events[0][0] !== 'arrive')) invalid();
  } else {
    // clean() returns a canonical field order and plain scalar event tuples.
    const prefix = {...journal, events: events.slice(0, -1)};
    if (!events.length || JSON.stringify(prefix) !== JSON.stringify(previous)) invalid();
  }
}

export function continuityStore(hosted) {
  return versionedStore(hosted, {name: 'continuity', field: 'journal', validate: clean, checkUpdate});
}
