// Run on a trusted Node server. Never ship this key to a browser.
const {EB_API_KEY: key, EB_ENTITY_ID: id, EB_BASE_URL: base = 'http://127.0.0.1:8765'} = process.env;
if (!key || !/^[0-9a-f]{32}$/.test(id ?? '') || !/^http:\/\/127\.0\.0\.1(:[0-9]{1,5})?$/.test(base)) {
  throw new Error('Set the entity ID, scoped key and local API origin');
}
const response = await fetch(base + '/v1/entities/' + id, {
  headers: {Authorization: 'Bearer ' + key}, redirect: 'error'
});
if (!response.ok) throw new Error('Entity lookup failed with HTTP ' + response.status);
const entity = await response.json();
if (entity.id !== id) throw new Error('Unexpected entity');
console.log(entity.name);
