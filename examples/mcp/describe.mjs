// Run on a trusted Node server. Never ship this key to a browser.
const {EB_API_KEY: key, EB_ENTITY_ID: id, EB_BASE_URL: base = 'http://127.0.0.1:8765'} = process.env;
const hosted = base === 'https://enormousbrain.com';
const credential = /eb[ks]_[A-Za-z0-9_-]{43}/;
if (!key || key.length !== 47 || !credential.test(key) || !/^[0-9a-f]{32}$/.test(id ?? '') ||
    !(hosted || /^http:\/\/127\.0\.0\.1(:[0-9]{1,5})?$/.test(base))) {
  throw new Error('Set the entity ID, scoped key and allowed API origin');
}
const url = base + (hosted ? '/entities/v1/' : '/v1/entities/') + id;
const response = await fetch(url, {
  headers: {Authorization: 'Bearer ' + key}, redirect: 'error', signal: AbortSignal.timeout(25000)
});
if (!response.ok) throw new Error('Entity lookup failed with HTTP ' + response.status);
const entity = await response.json();
if (entity.id !== id || typeof entity.name !== 'string' || credential.test(entity.name)) {
  throw new Error('Unexpected entity');
}
console.log(entity.name);
