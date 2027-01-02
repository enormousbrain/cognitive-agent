// The public ID is the only value that crosses from the workspace into code.
// A guide never reads key fields, issues requests or inspects the clipboard.
const origin = 'https://enormousbrain.com';
const endpoint = origin + '/entities/mcp';
const docs = 'https://github.com/enormousbrain/cognitive-agent/blob/main/docs/';
const choices = [
  ['python', 'Python SDK · backend'],
  ['node', 'Node.js · backend'],
  ['codex', 'Codex · MCP'],
  ['claude', 'Claude Code · MCP']
];

function guides(id) {
  return {
    python: `import os
from cognitive_agent.sdk import HOSTED, EntityClient

client = EntityClient(HOSTED, "${id}", os.environ["EB_API_KEY"])
print(client.describe()["name"])`,
    node: `// Run on your Node.js backend
const key = process.env.EB_API_KEY;
if (!key) throw Error('Set EB_API_KEY');
const url = '${origin}/entities/v1/${id}';
const response = await fetch(url, {
  headers: {Authorization: 'Bearer ' + key},
  redirect: 'error'
});
if (!response.ok) throw Error('HTTP ' + response.status);
console.log((await response.json()).name);`,
    codex: `[mcp_servers.enormous_brain]
url = "${endpoint}"
bearer_token_env_var = "EB_MCP_READ_KEY"`,
    claude: JSON.stringify({mcpServers:{enormous_brain:{
      type:'http', url:endpoint, headers:{Authorization:'Bearer ${EB_MCP_READ_KEY}'}
    }}}, null, 2)
  };
}

function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

export function renderGuide(container, current) {
  const id = current?.id;
  if (typeof id !== 'string' || !/^[0-9a-f]{32}$/.test(id)) {
    container.replaceChildren(element('p','Select an entity to see its connection guide.'));
    return;
  }
  const code = guides(id);
  const select = element('select');
  select.setAttribute('aria-label','Integration platform');
  for (const [value,label] of choices) {
    const option = element('option',label);
    option.value = value;
    select.append(option);
  }
  const instructions = element('p'), example = element('pre');
  const copy = element('button','Copy code'), status = element('small');
  copy.type = 'button';
  status.setAttribute('role','status');
  const help = element('a');
  help.target = '_blank';
  help.rel = 'noopener noreferrer';
  const controls = element('div');
  controls.className = 'row top';
  controls.append(help, status, copy);
  const more = element('details'), caption = element('summary'), note = element('p');
  more.append(caption,note);
  function change() {
    const key = select.value;
    const mcp = key === 'codex' || key === 'claude';
    example.textContent = code[key];
    instructions.textContent = mcp ?
      'Give the assistant a separate Read key through EB_MCP_READ_KEY. Add this to your trusted client configuration and restart. The key selects the entity.' :
      'Set EB_API_KEY to a Read key in your backend’s secret environment. ' +
      (key === 'python' ? 'Use Python 3.11+ with the cognitive_agent package.' :
        'Use Node.js with fetch. Keep credentials out of browser code.');
    help.href = docs + (mcp ? 'mcp.md' : 'hosted-sdk.md');
    help.textContent = mcp ? 'Read the MCP guide ↗' : 'Read the API guide ↗';
    caption.textContent = mcp ? 'Try this prompt' : 'Connecting more than one person?';
    note.textContent = mcp ?
      'Use enormous_brain to check the connection, list the entity and generate a Python example. This connection is read-only.' :
      'For chat, use a Read + talk key on your server. Look up a stable, opaque ID for each signed-in user. POST it as the subject to /entities/v1/' +
        id + '/sessions. Send turns with that person’s session token. Direct key turns share a default conversation.';
    status.textContent = '';
  }
  copy.onclick = async () => {
    const snippet = example.textContent;
    let message;
    try {
      await navigator.clipboard.writeText(snippet);
      message = 'Copied';
    } catch {
      message = 'Select the code above to copy it manually.';
    }
    if (snippet === example.textContent) status.textContent = message;
  };
  select.onchange = change;
  select.value = choices[0][0];
  change();
  container.replaceChildren(element('h4','Connect your app'),select,instructions,example,controls,more);
}
