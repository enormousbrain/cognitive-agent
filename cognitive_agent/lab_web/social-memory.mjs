// One synthetic Lumen per lab database or hosted origin. No transcript storage.
const people = ['mira', 'rowan', 'theo'];
const outcomes = new Set(['encouraged', 'engaged', 'neutral', 'interrupted', 'discouraged', 'quiet']);
const invalid = () => { throw Error('Invalid or incompatible social memory.'); };
function fields(object, keys) {
  if (!object || typeof object !== 'object' || Array.isArray(object)
      || Object.keys(object).length !== keys.length
      || !keys.every(key => Object.prototype.hasOwnProperty.call(object, key))) invalid();
}

// Copy only these fields before an asynchronous write. No mutable UI objects,
// conversation text, extra scores or user IDs can enter the saved record.
function clean(memory) {
  fields(memory, ['version', 'people']);
  if (memory.version !== 1) invalid();
  fields(memory.people, people);
  const result = {version: 1, people: {}};
  for (const id of people) {
    const sessions = memory.people[id];
    if (!Array.isArray(sessions) || sessions.length > 90) invalid();
    result.people[id] = Array.from(sessions, session => {
      if (!Array.isArray(session) || session.length > 40) invalid();
      return Array.from(session, label => outcomes.has(label) ? label : invalid());
    });
  }
  return result;
}
function record(value) {
  fields(value, ['revision', 'memory']);
  if (!Number.isSafeInteger(value.revision) || value.revision < 0) invalid();
  return {revision: value.revision, memory: value.memory === null ? null : clean(value.memory)};
}
function conflict() {
  const error = Error('Memory changed in another session. Reload before saving again.');
  error.name = 'ConflictError';
  return error;
}

async function local(request) {
  const response = await fetch('/api/social-memory', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(request)
  });
  if (response.status === 409) throw conflict();
  if (!response.ok) throw Error('Cannot access social memory. Check the local lab database.');
  return record(await response.json());
}

function openBrowserStore() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('cognitive-agent-social', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('memory');
    request.onerror = () => reject(request.error);
    request.onsuccess = () => resolve(request.result);
    request.onblocked = () => {
      request.onsuccess = () => request.result.close();
      reject(Error('Close older lab tabs to enable memory.'));
    };
  });
}

async function browser(request) {
  let db;
  try {
    db = await openBrowserStore();
    return await new Promise((resolve, reject) => {
      // The revision check and write share one transaction across tabs.
      const writing = request.op !== 'load';
      const tx = db.transaction('memory', writing ? 'readwrite' : 'readonly');
      const store = tx.objectStore('memory');
      const read = store.get('lumen');
      let next, failure;
      tx.oncomplete = () => resolve(next);
      tx.onabort = () => reject(failure || Error('Browser storage failed. Check available space.'));
      read.onsuccess = () => {
        try {
          next = read.result === undefined ? {revision: 0, memory: null} : record(read.result);
          if (!writing) return;
          if (request.revision !== next.revision) throw conflict();
          next = {revision: next.revision + 1, memory: request.memory ?? null};
          store.put(next, 'lumen');
        } catch (error) {
          failure = error;
          tx.abort();
        }
      };
    });
  } catch (error) {
    if (!db && error.name !== 'Error') throw Error('Browser memory unavailable. Allow storage for this site.');
    throw error;
  } finally {
    db?.close();
  }
}

export function memoryStore(hosted) {
  const access = hosted ? browser : local;
  async function write(op, revision, memory) {
    if (!Number.isSafeInteger(revision) || revision < 0 || revision >= Number.MAX_SAFE_INTEGER) invalid();
    return access(op === 'save' ? {op, revision, memory: clean(memory)} : {op, revision});
  }
  return {
    load: () => access({op: 'load'}),
    save: (revision, memory) => write('save', revision, memory),
    delete: revision => write('delete', revision)
  };
}
