"""The hosted route, credentials and examples are tested with synthetic HTTP responses."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import unittest
from unittest.mock import patch

from cognitive_agent.sdk import HOSTED, LOCAL, EntityClient, EntityError


ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
ENTITY = "e" * 32
KEY = "ebk_" + "a" * 43
SESSION = "ebs_" + "b" * 43
PATH = "/entities/v1/" + ENTITY
PROFILE = {"id": ENTITY, "name": "Nova", "model": "mock", "voice": "Text",
           "input": "text", "capabilities": ["read", "talk"], "revision": 1}
GRANT = {"token": SESSION, "expires_at": 2_000_000_300}
TURN = {"entity_id": ENTITY, "request_id": "test_1", "reply": "Hello.",
        "delivery": "warm", "voice": "Text", "revision": 3}


class HostedSDK(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"EB_BASE_URL": HOSTED, "EB_ENTITY_ID": ENTITY,
                                                 "EB_API_KEY": KEY}, clear=True))
        self.https = self.enterContext(patch("http.client.HTTPSConnection"))
        self.http = self.enterContext(patch("http.client.HTTPConnection"))
        self.response = self.https.return_value.getresponse.return_value
        self.response.status = 200

    def test_hosted_read_subject_session_and_turn_use_distinct_credentials(self):
        self.response.read.side_effect = [json.dumps(x).encode() for x in (PROFILE, GRANT, TURN, GRANT)]
        root = EntityClient.from_env()
        self.assertEqual(root.describe(), PROFILE)
        lease = root.session(subject="app_user-7")
        scoped = EntityClient(HOSTED, ENTITY, lease["token"])
        self.assertEqual(scoped.turn("Hi.", request_id="test_1"), TURN)
        self.assertEqual(root.session()["expires_at"], GRANT["expires_at"])
        self.http.assert_not_called()
        for call in self.https.call_args_list:
            self.assertEqual(call.args, ("enormousbrain.com", None))
        read, mint, turn, default = self.https.return_value.request.call_args_list
        self.assertEqual(read.args, ("GET", PATH))
        self.assertEqual(read.kwargs["body"], None)
        self.assertEqual(mint.args, ("POST", PATH + "/sessions"))
        self.assertEqual(json.loads(mint.kwargs["body"]), {"subject": "app_user-7"})
        self.assertEqual(turn.args, ("POST", PATH + "/turns"))
        self.assertEqual(json.loads(turn.kwargs["body"]), {"request_id": "test_1", "message": "Hi."})
        self.assertEqual(json.loads(default.kwargs["body"]), {})
        for call in (read, mint, turn, default):
            credential = SESSION if call is turn else KEY
            self.assertTrue(call.kwargs["headers"]["Authorization"] == "Bearer " + credential)

    def test_invalid_subject_does_not_fall_back_to_a_shared_conversation(self):
        client = EntityClient.from_env()
        for subject in (None, 5, [], {}, "", " ", "a" * 65, "name@company.invalid",
                        "\u00e9", "a\n", "../other", KEY, SESSION):
            with self.assertRaises(ValueError):
                client.session(subject=subject)
        self.https.assert_not_called()
        self.http.assert_not_called()

    def test_custom_https_and_loopback_keep_the_local_contract(self):
        for origin, protocol in ((LOCAL, self.http), ("https://custom.invalid", self.https)):
            client = EntityClient(origin, ENTITY, KEY)
            with self.assertRaises(ValueError):
                client.session(subject="someone")
            protocol.assert_not_called()
            response = protocol.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(GRANT).encode()
            client.session()
            call = protocol.return_value.request.call_args
            self.assertEqual(call.args, ("POST", "/v1/entities/" + ENTITY + "/sessions"))
            self.assertEqual(json.loads(call.kwargs["body"]), {})

    def test_no_redirect_and_no_server_error_detail(self):
        self.response.status = 307
        self.response.read.return_value = json.dumps({"error": KEY}).encode()
        with self.assertRaises(EntityError) as raised:
            EntityClient.from_env().describe()
        self.assertEqual(raised.exception.status, 307)
        self.assertNotIn(KEY, str(raised.exception))
        self.response.read.assert_not_called()
        self.assertEqual(self.https.return_value.request.call_count, 1)
        self.http.assert_not_called()

    def test_python_example_is_read_only(self):
        script = ROOT / "examples/mcp/describe.py"
        self.response.read.return_value = json.dumps(PROFILE).encode()
        out = io.StringIO()
        with redirect_stdout(out):
            runpy.run_path(str(script))
        self.assertEqual(out.getvalue(), "Nova\n")
        self.assertEqual(self.https.return_value.request.call_args.args, ("GET", PATH))
        os.environ["EB_BASE_URL"] = "https://example.invalid"
        with self.assertRaises(ValueError):
            runpy.run_path(str(script))
        self.assertEqual(self.https.return_value.request.call_count, 1)

    @unittest.skipUnless(NODE, "Run Node to check the server examples")
    def test_node_examples(self):
        source = r"""
import assert from 'node:assert/strict';
import {openRelationship} from './examples/mcp/hosted-turn.mjs';
const lines = [];
console.log = s => lines.push(s);
const key = process.env.EB_API_KEY, id = process.env.EB_ENTITY_ID, session = 'ebs_' + 'b'.repeat(43);
const url = 'https://enormousbrain.com/entities/v1/' + id;
const calls = [];
globalThis.fetch = async (target, options) => {
  calls.push(target);
  assert.equal(options.redirect, 'error');
  const isTurn = target === url + '/turns';
  assert.ok(options.headers.Authorization === 'Bearer ' + (isTurn ? session : key));
  if (target === url || target === 'http://127.0.0.1:8765/v1/entities/' + id) {
    assert.equal(options.body, undefined);
    return {ok:true, json:async () => ({id, name:'Nova'})};
  }
  assert.equal(options.method, 'POST');
  const body = JSON.parse(options.body);
  if (target === url + '/sessions') {
    assert.deepEqual(body,{subject:'viewer-4'});
    return {ok:true, json:async () => ({token:session,expires_at:2000000300})};
  }
  assert.ok(isTurn);
  assert.deepEqual(body,{message:'Hi',request_id:'event_1'});
  return {ok:true, json:async () => ({entity_id:id,request_id:'event_1',reply:'Hello.'})};
};
await import('./examples/mcp/describe.mjs');
await assert.rejects(openRelationship(''));
await assert.rejects(openRelationship(key));
const person = await openRelationship('viewer-4');
assert.equal(person.expiresAt,2000000300);
assert.ok(!JSON.stringify(person).includes(session));
await assert.rejects(person.turn(key,'event_1'));
assert.equal(await person.turn('Hi','event_1'),'Hello.');
process.env.EB_BASE_URL = 'https://enormousbrain.com.invalid';
await assert.rejects(import('./examples/mcp/describe.mjs?bad'));
await assert.rejects(openRelationship('viewer-4'));
delete process.env.EB_BASE_URL;
await import('./examples/mcp/describe.mjs?local');
await assert.rejects(openRelationship('viewer-4'));
assert.deepEqual(calls,[url,url+'/sessions',url+'/turns','http://127.0.0.1:8765/v1/entities/'+id]);
assert.deepEqual(lines,['Nova','Nova']);
"""
        subprocess.run([NODE, "--input-type=module", "-e", source],
                       cwd=ROOT, timeout=15, check=True)
