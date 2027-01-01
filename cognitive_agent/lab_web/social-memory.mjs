// One synthetic Lumen per lab database or hosted origin. No transcript storage.
const people = ['mira', 'rowan', 'theo'];
const outcomes = new Set(['encouraged', 'engaged', 'neutral', 'interrupted', 'discouraged', 'quiet']);
const invalid = () => { throw Error('Invalid or incompatible lab memory.'); };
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

function record(value, field, validate) {
  fields(value, ['revision', field]);
  if (!Number.isSafeInteger(value.revision) || value.revision < 0) invalid();
  return {revision: value.revision, [field]: value[field] === null ? null : validate(value[field])};
}
function conflict() {
  const error = Error('Memory changed in another session. Reload before saving again.');
  error.name = 'ConflictError';
  return error;
}

async function local(request, {name, field, validate}) {
  const response = await fetch('/api/' + name + '-memory', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(request)
  });
  if (response.status === 409) throw conflict();
  if (!response.ok) throw Error('Cannot access memory. Check the local lab database.');
  return record(await response.json(), field, validate);
}

function openBrowserStore(name, field) {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('cognitive-agent-' + name, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(field);
    request.onerror = () => reject(request.error);
    request.onsuccess = () => resolve(request.result);
    request.onblocked = () => {
      request.onsuccess = () => request.result.close();
      reject(Error('Close older lab tabs to enable memory.'));
    };
  });
}

async function browser(request, {name, field, validate, checkUpdate}) {
  let db;
  try {
    db = await openBrowserStore(name, field);
    return await new Promise((resolve, reject) => {
      // The revision check and write share one transaction across tabs.
      const writing = request.op !== 'load';
      const tx = db.transaction(field, writing ? 'readwrite' : 'readonly');
      const store = tx.objectStore(field);
      const read = store.get('lumen');
      let next, failure;
      tx.oncomplete = () => resolve(next);
      tx.onabort = () => reject(failure || Error('Browser storage failed. Check available space.'));
      read.onsuccess = () => {
        try {
          next = read.result === undefined ? {revision: 0, [field]: null} : record(read.result, field, validate);
          if (!writing) return;
          if (request.revision !== next.revision) throw conflict();
          if (request.op === 'save') checkUpdate?.(next[field], request[field]);
          next = {revision: next.revision + 1, [field]: request[field] ?? null};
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
  return versionedStore(hosted, {name: 'social', field: 'memory', validate: clean});
}

// Each experiment supplies a fixed endpoint, a distinct database and its own
// strict validator. Validate synchronously to detach any pending write.
export function versionedStore(hosted, config) {
  const access = request => (hosted ? browser : local)(request, config);
  async function write(op, revision, memory) {
    if (!Number.isSafeInteger(revision) || revision < 0 || revision >= Number.MAX_SAFE_INTEGER) invalid();
    return access(op === 'save' ? {op, revision, [config.field]: config.validate(memory)} : {op, revision});
  }
  return {
    load: () => access({op: 'load'}),
    save: (revision, memory) => write('save', revision, memory),
    delete: revision => write('delete', revision)
  };
}
