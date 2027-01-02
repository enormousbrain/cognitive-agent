// Trusted Node backend only. Call after checking the app's authenticated user.
// Look up their stable opaque subject in your database. Never take it from form data.
const credential = /eb[ks]_[A-Za-z0-9_-]{43}/;
const opaque = value => typeof value === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(value) &&
  !credential.test(value);

async function post(url, key, data) {
  const response = await fetch(url, {
    method: 'POST', redirect: 'error', signal: AbortSignal.timeout(25000),
    headers: {Authorization: 'Bearer ' + key, 'Content-Type': 'application/json'},
    body: JSON.stringify(data)
  });
  if (!response.ok) throw new Error('Entity API returned HTTP ' + response.status);
  return response.json();
}

// Cache the returned handle on your server per entity + subject until expiresAt.
export async function openRelationship(subject) {
  const {EB_API_KEY: key, EB_ENTITY_ID: id, EB_BASE_URL: base} = process.env;
  if (base !== 'https://enormousbrain.com' || !/^ebk_[A-Za-z0-9_-]{43}$/.test(key ?? '') ||
      !/^[a-f0-9]{32}$/.test(id ?? '') || !opaque(subject)) {
    throw new Error('Invalid hosted subject or configuration');
  }
  const route = base + '/entities/v1/' + id;
  const {token, expires_at: expiresAt} = await post(route + '/sessions', key, {subject});
  if (typeof token !== 'string' || !/^ebs_[A-Za-z0-9_-]{43}$/.test(token) ||
      !Number.isSafeInteger(expiresAt)) throw new Error('Invalid session');
  return {
    expiresAt,
    async turn(message, requestId) {
      if (!opaque(requestId) || typeof message !== 'string' || !message.trim() ||
          Array.from(message).length > 1600 || credential.test(message)) {
        throw new Error('Invalid turn');
      }
      const result = await post(route + '/turns', token, {message, request_id: requestId});
      if (result.entity_id !== id || result.request_id !== requestId ||
          typeof result.reply !== 'string' || credential.test(result.reply)) {
        throw new Error('Invalid reply');
      }
      return result.reply;
    }
  };
}
