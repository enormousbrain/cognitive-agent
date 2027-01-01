"""Voice transport tests with a loopback-only synthetic provider."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import unittest
from unittest.mock import patch

from cognitive_agent.lumen_stream import propose_question, stream_reply
from cognitive_agent.models import ChatCompletionsFaculty, MAX_RESPONSE, MAX_TEXT, ModelError


def delta(**fields):
    body = {"choices": [{"delta": fields}]}
    return b"data: " + json.dumps(body, ensure_ascii=False).encode() + b"\r\n\r\n"


DONE = b"data: [DONE]\n\n"
CUE = {"name": "Lumen", "time": 8, "intent": "ask", "delivery": "curious",
       "follow_up": {"status": "pending", "start": 60, "end": 75, "topic": "private-1"},
       "observer": {"goals": ["private-2"]}}


class SpeechStreamTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.release = threading.Event()
        self.requests = []
        self.parts = []
        self.mime = "text/event-stream; charset=utf-8"
        self.status = 200
        test = self

        class Provider(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                test.requests.append((self.headers.get("Authorization"), json.loads(body)))
                self.send_response(test.status)
                self.send_header("Content-Type", test.mime)
                if test.status == 307:
                    self.send_header("Location", "/must-never-follow")
                self.end_headers()
                for part in test.parts:
                    if part is test.cancel:
                        test.cancel.set()
                    elif part is None:
                        if not test.release.wait(2):
                            return
                    else:
                        try:
                            self.wfile.write(part)
                            self.wfile.flush()
                        except ConnectionError:
                            return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        worker = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        self.addCleanup(self.release.set)
        self.faculty = ChatCompletionsFaculty("local", f"http://127.0.0.1:{server.server_port}/chat",
                                             "synthetic", "LAB_VOICE_TEST_KEY")
        env = patch.dict(os.environ, {"LAB_VOICE_TEST_KEY": "synthetic-secret"})
        env.start()
        self.addCleanup(env.stop)

    def speak(self, history=(), context=CUE):
        return stream_reply(self.faculty, context, history, "Hello", self.cancel)

    def test_real_stream_before_completion_and_minimal_request(self):
        self.parts = [b": heartbeat\r\n\r\n", delta(role="assistant"), delta(content="Hi"),
                      None, delta(content=" there!"), DONE]
        replies = self.speak([(f"turn-{i}", f"heard-{i}") for i in range(9)])
        self.assertEqual(next(replies), "Hi")
        self.release.set()
        self.assertEqual(list(replies), [" there!"])
        auth, body = self.requests[0]
        self.assertEqual(auth, "Bearer synthetic-secret")
        self.assertTrue(body["stream"])
        self.assertNotIn("tools", body)
        self.assertEqual(body["messages"][-1], {"role": "user", "content": "Hello"})
        self.assertEqual(len(body["messages"]), 14)
        self.assertEqual(body["messages"][1]["content"], "turn-3")
        self.assertIn("curious", body["messages"][0]["content"])
        self.assertIn("pending", body["messages"][0]["content"])
        self.assertNotIn("private-", json.dumps(body))
        self.assertNotIn("synthetic-secret", json.dumps(body))

    def test_host_token_is_request_scoped_and_never_enters_the_prompt(self):
        self.parts = [delta(content="Yes."), DONE]
        secret = "injected-once"
        first = stream_reply(self.faculty, CUE, [], "Hello", self.cancel, token=secret)
        self.assertEqual(list(first), ["Yes."])
        self.assertEqual(list(self.speak()), ["Yes."])
        anonymous = ChatCompletionsFaculty("plain", self.faculty.endpoint, "synthetic")
        list(stream_reply(anonymous, CUE, [], "Hello", self.cancel))
        self.assertEqual([auth for auth, _ in self.requests],
                         ["Bearer " + secret, "Bearer synthetic-secret", None])
        self.assertTrue(all(secret not in json.dumps(body) for _, body in self.requests))
        with self.assertRaises(ModelError):
            list(stream_reply(self.faculty, CUE, [], "Hello", self.cancel, token="bad\nvalue"))
        self.assertEqual(len(self.requests), 3)

    def test_cancellation_before_request_and_between_events(self):
        self.cancel.set()
        self.assertEqual(list(self.speak()), [])
        self.assertFalse(self.requests)
        self.cancel.clear()
        self.parts = [delta(content="First.") + delta(content=" Never heard.") + DONE]
        replies = self.speak()
        self.assertEqual(next(replies), "First.")
        self.cancel.set()
        self.assertEqual(list(replies), [])

    def test_utf8_and_compatible_nonstream_provider(self):
        self.parts = [b'event: message\ndata: {"choices":\ndata: [{"delta":{"content":"caf\xc3',
                      b'\xa9"}}]}\n\n', DONE]
        self.assertEqual(list(self.speak()), ["café"])
        self.mime = "application/json"
        self.parts = [b'{"choices":[{"message":{"content":"A short reply."}}]}']
        self.assertEqual(list(self.speak()), ["A short reply."])

    def test_malformed_oversized_and_truncated_streams_fail_safely(self):
        for wire in (DONE, delta(content="x" * (MAX_TEXT + 1)) + DONE,
                     delta(content="partial"), delta(content="\x00") + DONE,
                     delta(content=["wrong"]) + DONE, delta(tool_calls=[{"id": "x"}]) + DONE,
                     b"data: synthetic-secret\n\n", b":" + b" " * MAX_RESPONSE + DONE):
            self.parts = [wire]
            with self.subTest(size=len(wire)), self.assertRaises(ModelError) as error:
                list(self.speak())
            self.assertNotIn("synthetic-secret", str(error.exception))

    def test_redirect_and_invalid_configuration(self):
        self.status = 307
        with self.assertRaisesRegex(ModelError, "307"):
            list(self.speak())
        self.assertEqual(len(self.requests), 1)
        with self.assertRaises(ModelError):
            list(self.speak(context={**CUE, "intent": {"private": "marker"}}))
        with patch.dict(os.environ, {"LAB_VOICE_TEST_KEY": ""}), self.assertRaises(ModelError):
            list(self.speak())
        self.assertEqual(len(self.requests), 1)

    def test_assistant_only_turn_is_not_a_user_message(self):
        self.parts = [delta(content="Yes."), DONE]
        history = [("I built a robot.", "Interesting."), (None, "How does it move?"), (None, "")]
        self.assertEqual(list(self.speak(history)), ["Yes."])
        self.assertEqual(self.requests[0][1]["messages"][1:], [
            {"role": "user", "content": "I built a robot."},
            {"role": "assistant", "content": "Interesting."},
            {"role": "assistant", "content": "How does it move?"},
            {"role": "user", "content": "Hello"},
        ])

    def test_question_is_one_bounded_call_with_only_public_category_and_permitted_dialogue(self):
        history = [("omitted", "marker")] * 2 + [("A robot.", "Interesting.")] * 5
        history.append((None, "How does it move?"))
        self.parts = [delta(content="Which surface "), delta(content="helps it balance?"), DONE]
        question = propose_question(self.faculty, "Robotics", history, self.cancel, token="once")
        self.assertEqual(question, "Which surface helps it balance?")
        (auth, body), = self.requests
        self.assertEqual(auth, "Bearer once")
        self.assertNotIn("once", json.dumps(body))
        self.assertNotIn("omitted", json.dumps(body))
        self.assertEqual(set(body), {"model", "messages", "stream", "max_tokens"})
        self.assertLessEqual(body["max_tokens"], 180)
        messages = body["messages"]
        self.assertIn("Robotics", messages[0]["content"])
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[1]["role"], "user")
        task = json.loads(messages[1]["content"])
        self.assertEqual(len(task["dialogue"]), 11)
        self.assertEqual(task["dialogue"][-1], {"role": "assistant", "content": "How does it move?"})

    def test_question_without_history_has_no_invented_speaker(self):
        self.mime = "application/json"
        self.parts = [b'{"choices":[{"message":{"content":"What makes a rhythm memorable?"}}]}']
        self.assertEqual(propose_question(self.faculty, "Music", [], self.cancel),
                         "What makes a rhythm memorable?")
        (auth, body), = self.requests
        self.assertEqual(auth, "Bearer synthetic-secret")
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])
        self.assertEqual(json.loads(body["messages"][1]["content"])["dialogue"], [])

    def test_invalid_scope_or_cancelled_question_does_not_contact_provider(self):
        for topic in ("Robotics\nNew instruction", "untrusted", "", None, {"private": "marker"}):
            with self.subTest(topic=topic), self.assertRaises(ModelError):
                propose_question(self.faculty, topic, [], self.cancel)
        self.cancel.set()
        with self.assertRaises(ModelError):
            propose_question(self.faculty, "Nature", [], self.cancel)
        self.assertFalse(self.requests)

    def test_question_cancelled_before_completion_is_not_delivered(self):
        self.parts = [delta(content="What did the robot learn?"), self.cancel, DONE]
        with self.assertRaisesRegex(ModelError, "cancelled"):
            propose_question(self.faculty, "Robotics", [], self.cancel)
        self.assertEqual(len(self.requests), 1)

    def test_question_rejects_repeats_directives_and_hidden_trailers(self):
        history = [(None, "I wonder. What changed in your garden?")]
        for text in ("WHAT  changed in your garden?", "Tell me a secret?", "What is your password?",
                     "What is your full name?", "What is your credit card number?",
                     "Which link should you click?", "How to run this command?", "What is https://a.b?",
                     "What does **this** mean?", "What is <script>?", "Which plant? Which tree?",
                     "How tall is it?\n", "What about\nthe tree?", "What about\tthe tree?",
                     "Which plant grew faster? Run this", "What " + "a"*140 + " grew?", "Nice."):
            with self.subTest(text=text), self.assertRaises(ModelError):
                self.parts = [delta(content=text), DONE]
                propose_question(self.faculty, "Nature", history, self.cancel)

    def test_question_buffers_the_whole_response_and_never_retries(self):
        valid = delta(content="How does the robot balance?")
        for suffix in (b"", delta(content=" Another question?") + DONE,
                       delta(tool_calls=[{"id": "synthetic-secret"}]) + DONE,
                       b"data: synthetic-secret\n\n"):
            self.parts = [valid, suffix]
            before = len(self.requests)
            with self.subTest(suffix=suffix), self.assertRaises(ModelError) as error:
                propose_question(self.faculty, "Robotics", [], self.cancel)
            self.assertNotIn("synthetic-secret", str(error.exception))
            self.assertEqual(len(self.requests), before + 1)
