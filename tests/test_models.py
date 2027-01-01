import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from cognitive_agent.lab import Handler, converse, evaluate
from cognitive_agent.models import ChatCompletionsFaculty, MockFaculty, ModelError, load_faculties, validate_output


def journal(*commands):
    return {"version": 1, "commands": list(commands)}


def append(scenario, cmd):
    return journal(*scenario["commands"], cmd)


class CapturingFaculty:
    model = "test-model-v1"
    label = "test"

    def __init__(self, output=None):
        self.requests = []
        self.output = output or {"reply": "What's the interesting part?", "justification": "Inquiry",
                                 "suggested_goal": "investigate",
                                 "proposal": {"kind": "stimulus", "novelty": .8, "relevance": .9}}

    def respond(self, request):
        self.requests.append(request)
        return self.output


class ModelTests(unittest.TestCase):
    def test_mock_is_state_sensitive_and_advisory(self):
        baseline = journal()
        curious = journal({"kind": "perturb", "channel": "curiosity", "value": .9})
        faculties = load_faculties()
        low = converse(baseline, "Synthetic experiment", "mock", faculties)
        high = converse(curious, "Synthetic experiment", "mock", faculties)
        self.assertNotEqual(low["command"]["output"]["reply"], high["command"]["output"]["reply"])
        self.assertIsNone(low["command"]["output"]["proposal"])
        self.assertEqual(high["result"]["state"], evaluate(curious)["state"])
        self.assertEqual(high["result"]["rank"], evaluate(curious)["rank"])
        self.assertEqual(high["result"]["timeline"][-1]["label"], "Model turn (advisory)")

    def test_approval_replay_redacted_export(self):
        faculty = CapturingFaculty()
        base = journal()
        response = converse(base, "Synthetic private marker", "test", {"test": faculty})
        turn = append(base, response["command"])
        applied = append(turn, {"kind": "approve", "turn": 0})
        result = evaluate(applied)
        self.assertGreater(result["state"]["drives"]["curiosity"], evaluate(base)["state"]["drives"]["curiosity"])
        self.assertEqual(result["state"]["revision"], 1)
        self.assertEqual(evaluate(applied), result)
        redacted = result["redacted_scenario"]
        self.assertNotIn("private marker", json.dumps(redacted))
        self.assertNotIn("test-model-v1", json.dumps(redacted))
        replay = evaluate(redacted)
        self.assertEqual(replay["state"], result["state"])
        self.assertEqual(replay["timeline"], result["timeline"])
        self.assertIsNone(replay["conversation"][0]["reply"])
        self.assertEqual(len(faculty.requests), 1)
        for invalid in (append(applied, {"kind": "approve", "turn": 0}),
                        journal(*turn["commands"], {"kind": "tick", "seconds": 1}, {"kind": "approve", "turn": 0}),
                        journal({"kind": "approve", "turn": 0})):
            with self.assertRaises(ValueError):
                evaluate(invalid)

    def test_model_swap_keeps_entity_and_bounded_history(self):
        a, b = CapturingFaculty(), CapturingFaculty()
        b.model = "test-model-v2"
        faculties = {"a": a, "b": b}
        scenario = journal({"kind": "stimulus", "novelty": 1, "relevance": 1})
        original = evaluate(scenario)["state"]
        for i in range(8):
            answer = converse(scenario, f"turn {i}", "a" if i < 7 else "b", faculties)
            scenario = append(scenario, answer["command"])
        self.assertEqual(answer["result"]["state"], original)
        self.assertEqual(a.requests[0].context, b.requests[0].context)
        self.assertEqual(len(b.requests[0].history), 6)
        self.assertEqual(b.requests[0].history[0]["user"], "turn 1")
        self.assertEqual(answer["command"]["model_id"], "test-model-v2")

    def test_governance_and_model_validation(self):
        faculty = CapturingFaculty()
        for command in ({"kind": "stop"}, {"kind": "governance", "clear": False}):
            with self.assertRaises(ValueError):
                converse(journal(command), "Hello", "test", {"test": faculty})
        self.assertEqual(faculty.requests, [])
        valid = faculty.output
        for output in ({**valid, "identity": "replacement"},
                       {**valid, "suggested_goal": "unknown"},
                       {**valid, "proposal": {"kind": "evidence", "quality": 1}},
                       {**valid, "proposal": {"kind": "stimulus", "novelty": float("nan"), "relevance": .9}},
                       {**valid, "proposal": {"kind": "stop"}},
                       {**valid, "reply": "x"*1601}):
            with self.subTest(output=output), self.assertRaises(ModelError):
                converse(journal(), "Hello", "test", {"test": CapturingFaculty(output)})
        with self.assertRaises(ValueError):
            converse(journal(), "Hello", "unconfigured", {"test": faculty})

    def test_expectation_proposal_requires_approval(self):
        faculty = CapturingFaculty()
        faculty.output = {**faculty.output, "proposal": {"kind": "expect", "delay": 20, "window": 10,
                           "confidence": .8, "desirability": 1, "importance": 1}}
        answer = converse(journal(), "A scheduled experiment", "test", {"test": faculty})
        self.assertFalse(answer["result"]["state"]["expectations"])
        result = evaluate(journal(answer["command"], {"kind": "approve", "turn": 0},
                                  {"kind": "tick", "seconds": 20}))
        self.assertEqual(result["state"]["expectations"]["expect-1"]["status"], "pending")
        self.assertGreater(result["anticipation"]["expect-1"]["excitement"], 0)

    def test_generic_http_transport_and_no_redirect(self):
        seen = []
        class Provider(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append((self.path, self.headers.get("Authorization"),
                             json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                if self.path == "/redirect":
                    self.send_response(307)
                    self.send_header("Location", "/other")
                    self.end_headers()
                    return
                output = CapturingFaculty().output
                payload = json.dumps({"choices": [{"message": {"content": json.dumps(output)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                endpoint = f"http://127.0.0.1:{server.server_port}"
                with patch.dict(os.environ, {"LAB_TEST_KEY": "synthetic-only-key"}):
                    faculty = ChatCompletionsFaculty("test", endpoint+"/chat", "fake-model", "LAB_TEST_KEY")
                    reply = converse(journal(), "Hello", "test", {"test": faculty})
                    self.assertEqual(reply["command"]["model_id"], "fake-model")
                    path, auth, body = seen[0]
                    self.assertEqual(path, "/chat")
                    self.assertEqual(auth, "Bearer synthetic-only-key")
                    payload = json.loads(body["messages"][1]["content"])
                    self.assertEqual(payload["context"]["profile"]["entity_id"], "lab-entity")
                    self.assertEqual(payload["message"], "Hello")
                    self.assertNotIn("synthetic-only-key", json.dumps(reply))
                    redirect = ChatCompletionsFaculty("test", endpoint+"/redirect", "fake-model", "LAB_TEST_KEY")
                    with self.assertRaises(ModelError):
                        converse(journal(), "Hello", "test", {"test": redirect})
                    self.assertEqual([v[0] for v in seen], ["/chat", "/redirect"])
            finally:
                server.shutdown()
                thread.join()
        for endpoint in ("http://remote.example/api", "https://user:pass@example.com", "https://example.com?a=key"):
            with self.assertRaises(ValueError):
                ChatCompletionsFaculty("test", endpoint, "fake")

    def test_lab_http_conversation_endpoint(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base + "/api/models") as response:
                    self.assertEqual(json.load(response)["models"][0]["label"], "mock")
                payload = json.dumps({"scenario": journal(), "message": "Hello", "model": "mock"}).encode()
                req = Request(base + "/api/converse", payload, {"Content-Type": "application/json"})
                with urlopen(req) as response:
                    result = json.load(response)
                    self.assertEqual(result["result"]["state"], evaluate(journal())["state"])
                wrong_host = Request(base+"/api/converse", payload,
                                     {"Content-Type": "application/json", "Host": "untrusted.example"})
                with self.assertRaises(HTTPError) as exc:
                    urlopen(wrong_host)
                self.assertEqual(exc.exception.code, 403)
                wrong_origin = Request(base+"/api/converse", payload,
                                       {"Content-Type": "application/json", "Origin": "https://untrusted.example"})
                with self.assertRaises(HTTPError) as exc:
                    urlopen(wrong_origin)
                self.assertEqual(exc.exception.code, 403)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
