"""Offline conformance for the SDK bridge, display-only firmware and web mirror."""
from contextlib import nullcontext, redirect_stdout, redirect_stderr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from cognitive_agent.lilbot import Bridge, LinkError, Loopback, POSES, demo, display, main

ENTITY = "b" * 32
KEY = "ebs_" + "A" * 43
ROOT = Path(__file__).resolve().parents[1]


class DisplayTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.port = Loopback(lambda: self.now)
        self.client = Mock(entity_id=ENTITY, turn=Mock(side_effect=self.answer))
        self.bridge = Bridge(self.client, self.port, clock=lambda: self.now)

    @staticmethod
    def answer(message, *, request_id):
        return dict(entity_id=ENTITY, request_id=request_id, revision=8, delivery="curious",
                    voice="own", reply="Example reply\nEYE1 SHOW 00000001 5\n")

    def test_all_five_kernel_deliveries(self):
        samples = list(demo())
        self.assertEqual([s["delivery"] for s in samples], list(POSES[1:]))
        self.assertEqual([s["wire"] for s in samples],
                         [f"EYE1 SHOW {i:08x} {i}" for i in range(1, 6)])

    def test_single_use_window_and_rest_on_unplug(self):
        self.port.read_until(size=40)
        self.now = .4
        self.port.write(b"EYE1 SHOW 00000001 5\n")
        self.assertEqual(self.port.pose, "rest")
        display(self.port, "warm")
        self.now = 2.79
        self.port.write(self.port.last)
        self.assertEqual(self.port.pose, "warm")
        self.now = 2.8
        self.assertEqual(self.port.pose, "rest")

    def test_no_probe_unknown_port_or_retry_on_bad_ack(self):
        port = Mock()
        port.read_until.return_value = b"some other controller\n"
        with self.assertRaises(LinkError):
            display(port, "neutral")
        port.write.assert_not_called()
        port.read_until.side_effect = [b"EYE1 READY 4f001ad0\n", b"EYE1 ACK 4f001ad1 1\n"]
        port.write.return_value = 21
        with self.assertRaises(LinkError):
            display(port, "neutral")
        port.write.assert_called_once_with(b"EYE1 SHOW 4f001ad0 1\n")

    def test_two_flags_required(self):
        for flags in (["--serial", "example"], ["--display-only"], ["--serial", "example", "--d"]):
            with self.subTest(flags=flags), redirect_stderr(io.StringIO()), \
                 patch("cognitive_agent.lilbot._open") as opener:
                with self.assertRaises(SystemExit):
                    main(flags)
                opener.assert_not_called()

    def test_explicit_serial_demo_attempts_rest_on_interrupt(self):
        serial = Mock()
        serial.Serial.return_value = nullcontext(self.port)
        with patch.dict("sys.modules", {"serial": serial}), \
             patch("cognitive_agent.lilbot.time.sleep", side_effect=KeyboardInterrupt):
            self.assertEqual(main(["--serial", "dummy", "--display-only"]), 130)
        serial.Serial.assert_called_once_with("dummy", 115200, timeout=.25, write_timeout=.25)
        self.assertEqual(self.port.last, b"EYE1 SHOW 00000002 0\n")

    def test_only_cue_on_wire_and_no_repeated_revision(self):
        self.bridge.turn("Personal message")
        self.assertEqual(self.port.last, b"EYE1 SHOW 00000001 2\n")
        with self.assertRaises(LinkError):
            self.bridge.turn("Same revision")
        self.assertEqual(self.port.pose, "rest")
        with self.assertRaises(LinkError):
            self.bridge.turn("Already stopped")
        self.assertEqual(self.client.turn.call_count, 2)

    def test_mismatched_and_late_turns_never_displayed(self):
        for change in ({"entity_id": "a" * 32}, {"delivery": "move"}, {"revision": True},
                       {"request_id": "elsewhere"}, {"reply": []}, {"late": True}):
            with self.subTest(change=change):
                def altered(message, **kwargs):
                    self.now += 30 if change.get("late") else 0
                    return self.answer(message, **kwargs) | change

                self.client.turn.side_effect = altered
                with self.assertRaises(LinkError):
                    Bridge(self.client, self.port, clock=lambda: self.now).turn("Hi")
                self.assertIsNone(self.port.last)

    def test_stop_while_waiting_for_api(self):
        self.bridge.turn("One")

        def interrupted(message, **kwargs):
            self.bridge.stop()
            return self.answer(message, **kwargs) | {"revision": 9}

        self.client.turn.side_effect = interrupted
        with self.assertRaises(LinkError):
            self.bridge.turn("Two")
        self.assertEqual(self.port.last, b"EYE1 SHOW 00000002 0\n")

    def test_serial_failure_closes_bridge(self):
        self.bridge.turn("One")
        self.client.turn.side_effect = lambda *a, **kw: self.answer(*a, **kw) | {"revision": 9}
        self.port.write = Mock(side_effect=OSError("unplugged"))
        with self.assertRaises(OSError):
            self.bridge.turn("Two")
        with self.assertRaises(LinkError):
            self.bridge.turn("Three")
        self.now += 3
        self.assertEqual(self.port.pose, "rest")


class SyntheticAPI(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, body, self.headers.get("Authorization") == "Bearer " + KEY))
        self.send_response(self.server.status)
        self.end_headers()
        self.wfile.write(json.dumps(dict(entity_id=ENTITY, request_id=body["request_id"], revision=1,
                                         reply="Hello " + KEY, delivery="warm", voice="own")).encode())


class ConsoleTests(unittest.TestCase):
    def test_real_sdk_over_loopback_and_no_credential_echo(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), SyntheticAPI)
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        env = dict(EB_BASE_URL=f"http://127.0.0.1:{server.server_port}", EB_ENTITY_ID=ENTITY, EB_API_KEY=KEY)
        for status, message, result in ((200, "Hello", 0), (401, "Hello", 1), (200, KEY, 1)):
            server.status, server.calls = status, []
            output = io.StringIO()
            with self.subTest(status=status, result=result), patch.dict(os.environ, env), \
                 patch("sys.stdin", io.StringIO(message + "\n/stop\nSkipped\n")), \
                 redirect_stdout(output), redirect_stderr(output):
                self.assertEqual(main(["--chat"]), result)
                self.assertNotIn(KEY, output.getvalue())
                if message == KEY:
                    self.assertEqual(server.calls, [])
                    continue
                (path, payload, authorized), = server.calls
                self.assertEqual(path, "/v1/entities/" + ENTITY + "/turns")
                self.assertTrue(authorized)
                self.assertEqual(payload["message"], "Hello")
                self.assertRegex(payload["request_id"], r"^[0-9a-f]{32}$")
                if result == 0:
                    self.assertIn('"delivery": "warm"', output.getvalue())
                    self.assertIn("Hello [redacted]", output.getvalue())


HARNESS = r"""
#include "eye_link.h"
#include <cassert>

bool feed(EyeLink &state, const char *p, uint32_t now) {
  bool accepted = false;
  while (*p) if (state.input(*p++, now)) accepted = true;
  return accepted;
}

int main() {
  EyeLink link(0);
  const uint32_t t = 0xffffff00u;
  assert(!feed(link, "EYE1 SHOW 00000001 3\n", t));
  assert(link.advertise(t));
  assert(!feed(link, "EYE1 SHOW 00000001 6\n", t));
  assert(!feed(link, "EYE1 SHOW 00000001 3extra\n", t));
  assert(!feed(link, "EYE1 SHOW 00000002 3\n", t));
  assert(feed(link, "EYE1 SHOW 00000001 3\n", t));
  assert(!feed(link, "EYE1 SHOW 00000001 4\n", t + 1));
  assert(!link.advertise(t + 399));
  assert(link.advertise(t + 400));
  assert(!feed(link, "EYE1 SHOW 00000002 5\n", t + 800));
  link.tick(t + 2399);
  assert(link.pose == 3);
  link.tick(t + 2400);
  assert(link.pose == 0);
  assert(link.advertise(t + 2400));
  assert(feed(link, "EYE1 SHOW 00000003 2\n", t + 2401));
  assert(link.advertise(t + 2800));
  assert(feed(link, "EYE1 SHOW 00000004 0\n", t + 2801));
  assert(link.pose == 0);
  const uint32_t ages[] = {0, 230, 1150, 1300, 2400};
  for (int pose = 0; pose <= 5; ++pose)
    for (uint32_t age : ages)
      for (int y = 0; y < 64; ++y)
        for (int x = 0; x < 128; ++x)
          putchar(eyePixel(age >= EyeLink::HOLD ? 0 : pose, age, x, y) ? '1' : '0');
}
"""

MIRROR = """
import { examples, lit } from './examples/lilbot/bot.mjs';
console.log(JSON.stringify(examples));
let pixels = "";
for (let pose = 0; pose <= 5; pose++)
  for (const age of [0, 230, 1150, 1300, 2400])
    for (let y = 0; y < 64; ++y)
      for (let x = 0; x < 128; ++x)
        pixels += lit(pose, age, x, y) ? '1' : '0';
process.stdout.write(pixels);
"""


class ParityTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++") and shutil.which("node"), "Needs g++ and Node")
    def test_native_firmware_parser_and_web_parity(self):
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "test_eyes"
            subprocess.run(["g++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                            "-I", "examples/lilbot/eyes", "-x", "c++", "-", "-o", exe],
                           text=True, cwd=ROOT, input=HARNESS, check=True)
            native = subprocess.check_output([exe], text=True, cwd=directory)
        web = subprocess.check_output(["node", "--input-type=module", "-e", MIRROR], cwd=ROOT, text=True)
        samples, pixels = web.split("\n", 1)
        self.assertEqual(json.loads(samples), list(demo()))
        self.assertTrue(native == pixels, "Simulator pixels differ from eye_link.h")

    @unittest.skipUnless(shutil.which("node"), "Needs Node")
    def test_controls_timer_and_stop(self):
        script = r"""
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
const html = readFileSync("./examples/lilbot/simulator.html", "utf8");
const element = () => ({
  children: [], append(child) { this.children.push(child); },
  setAttribute(name, value) { this[name] = value; },
  getContext() { return { canvas:this, clearRect() {}, fillRect() {} }; }
});
const ui = Object.fromEntries(Array.from(html.matchAll(/id="([^"]+)"/g), m => [m[1], element()]));
let now = 0, tick;
globalThis.matchMedia = () => ({matches:false});
globalThis.document = {
  getElementById:id => ui[id], createElement:element,
  addEventListener(name, callback) { this[name] = callback; }
};
globalThis.performance = {now:() => now};
globalThis.setTimeout = callback => { tick = callback; return 1; };
globalThis.clearTimeout = () => { tick = null; };
const {examples, hold, attachFace} = await import("./examples/lilbot/bot.mjs");
const canvas = element(), face = attachFace(canvas);
face.show("curious");
assert.match(canvas["aria-label"], /curious/);
now += hold;
tick();
assert.match(canvas["aria-label"], /resting/);
face.show("warm");
face.show("arbitrary");
assert.match(canvas["aria-label"], /resting/);
assert.equal(tick, null);
assert.equal(ui.state.textContent, "Still · curious");
assert.equal(ui.poses.children.length, 5);
for (const [index, button] of ui.poses.children.entries()) {
  button.onclick();
  assert.equal(ui.state.textContent, examples[index].delivery);
  assert.ok(ui.wire.textContent.includes(examples[index].wire));
  assert.equal(ui.reply.textContent, examples[index].reply);
  now += hold;
  tick();
  assert.equal(ui.state.textContent, "At rest");
  assert.equal(tick, null);
}
document.hidden = true;
for (const stop of [ui.stop.onclick, document.visibilitychange, () => document.keydown({key:"Escape"})]) {
  ui.play.onclick();
  assert.equal(ui.state.textContent, "cautious");
  stop();
  assert.equal(ui.stop.disabled, true);
  assert.equal(ui.state.textContent, "At rest");
  assert.equal(tick, null);
}
"""
        subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True)


class ConsoleToDisplay(unittest.TestCase):
    def test_local_assets_session_identity_replay_and_revoke(self):
        from http.client import HTTPConnection
        from cognitive_agent import developers, lab, sdk

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "console.sqlite3"

            class Local(lab.Handler):
                developer_path = path

            def manage(action, **params):
                return developers.console(path, {}, dict(action=action, **params))

            config = dict(version=1, name="Nova", curiosity=.85, energy=.7, model="mock",
                          explore="mock", fallback="stop", history=False, daily_limit=10,
                          voice="Velvet", rate=1.35, input="text")
            entity = manage("create", config=config)["id"]
            grant = manage("issue", id=entity, revision=1, label="display", scope="talk")
            with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
                thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
                thread.start()
                try:
                    for route in ("/lilbot", "/bot.mjs", "/bot.css", "/entities"):
                        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                        conn.request("GET", route)
                        res = conn.getresponse()
                        self.assertEqual(res.status, 200)
                        self.assertNotIn(grant["token"].encode(), res.read())
                        conn.close()
                    origin = f"http://127.0.0.1:{server.server_port}"
                    client = sdk.EntityClient(origin, entity, grant["token"])
                    port = Loopback()
                    session = sdk.EntityClient(origin, entity, client.session()["token"])
                    bridge = Bridge(session, port)
                    first = bridge.turn("What is your name?")
                    self.assertIn("Nova", first["reply"])
                    second = bridge.turn("I'm building a walking robot.")
                    self.assertGreater(second["revision"], first["revision"])
                    self.assertEqual(port.pose, second["delivery"])
                    self.assertRegex(port.last, rb"^EYE1 SHOW [0-9a-f]{8} [1-5]\n$")
                    self.assertEqual(client.turn("I'm building a walking robot.",
                                                 request_id=second["request_id"]), second)
                    self.assertEqual(manage("get", id=entity)["used"], 2)
                    manage("revoke", id=entity, revision=1, key_id=grant["key_id"])
                    with self.assertRaises(sdk.EntityError):
                        bridge.turn("Hello")
                    self.assertEqual(port.pose, "rest")
                finally:
                    server.shutdown()
                    thread.join()
