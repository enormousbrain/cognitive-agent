"""Lil-Bot display bridge. The only hardware output is an expiring eye pose.

Run python -m cognitive_agent.lilbot for a synthetic protocol loopback.
The SDK and serial port are both opt-in. The board receives neither text nor keys.
"""
import argparse
from contextlib import nullcontext
import json
import re
import sys
import threading
import time
from uuid import uuid4

from .sdk import EntityClient, EntityError, TOKEN

# Wire order is shared with the OLED sketch. Zero always clears the face.
POSES = ("rest", "neutral", "curious", "warm", "excited", "cautious")
READY = re.compile(rb"EYE1 READY ([0-9a-f]{8})\n")
SHOW = re.compile(rb"EYE1 SHOW ([0-9a-f]{8}) ([0-5])\n")
WINDOW_MS = 400
HOLD_MS = 2400
MAX_TURN_SECONDS = 30


class LinkError(Exception):
    """An invalid or late response stops the bridge."""


class Loopback:
    """Small in-process equivalent of the board's one-use display requests."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.count = 0
        self.pending = self.last = None
        self.expires = 0
        self._pose = "rest"

    @property
    def pose(self):
        return self._pose if self.clock() < self.expires else "rest"

    def reset_input_buffer(self):
        self.pending = None

    def read_until(self, *, size):
        if self.pending:
            ack, self.pending = self.pending, None
            return ack[:size]
        self.count = (self.count + 1) & 0xffffffff
        self.nonce = f"{self.count:08x}".encode()
        self.valid_until = self.clock() + WINDOW_MS / 1000
        return (b"EYE1 READY " + self.nonce + b"\n")[:size]

    def write(self, frame):
        now = self.clock()
        match = SHOW.fullmatch(frame)
        if (match and match[1] == getattr(self, "nonce", None) and now < self.valid_until):
            self.nonce = None
            self.expires = now + HOLD_MS / 1000
            self._pose = POSES[int(match[2])]
            self.last = frame
            self.pending = frame.replace(b"SHOW", b"ACK")
        return len(frame)


def display(port, pose):
    """Never write to an unidentified device. No retries of a lost output."""
    if pose not in POSES:
        raise LinkError("Unknown display cue.")
    port.reset_input_buffer()
    # The board advertises under its own clock. Ignore empty reads and
    # partial startup messages. Never probe a motion controller.
    for _ in range(16):
        match = READY.fullmatch(port.read_until(size=40))
        if match:
            break
    else:
        raise LinkError("No display-only firmware announcement.")
    arg = match[1] + b" " + str(POSES.index(pose)).encode() + b"\n"
    frame = b"EYE1 SHOW " + arg
    if port.write(frame) != len(frame) or port.read_until(size=40) != b"EYE1 ACK " + arg:
        raise LinkError("Display did not acknowledge this pose.")
    return frame


def _rest(port):
    try:
        display(port, "rest")
    except (OSError, LinkError):
        pass  # Independent firmware timeout even on unplug.


class Bridge:
    """One bound SDK client and one local display, with no command queue."""

    def __init__(self, client, port, clock=time.monotonic):
        self.client, self.port, self.clock = client, port, clock
        self.entity_id = client.entity_id
        self.revision = -1
        self._lock = threading.Lock()
        self._busy = self._closed = False

    def turn(self, message):
        """A slow network call cannot block stop() or rearm a stopped bridge."""
        with self._lock:
            if self._closed or self._busy:
                raise LinkError("Bridge stopped or busy.")
            self._busy = True
        try:
            if not isinstance(message, str) or TOKEN.search(message):
                raise LinkError("Credentials cannot be sent in messages.")
            started = self.clock()
            request = uuid4().hex
            turn = self.client.turn(message, request_id=request)
            with self._lock:
                if (self._closed or self.clock() - started >= MAX_TURN_SECONDS or
                        not isinstance(turn, dict) or turn.get("entity_id") != self.entity_id or
                        turn.get("request_id") != request or type(turn.get("revision")) is not int or
                        turn["revision"] <= self.revision or not isinstance(turn.get("reply"), str) or
                        turn.get("delivery") not in POSES[1:]):
                    raise LinkError("Turn was stale or invalid.")
                display(self.port, turn["delivery"])
                self.revision = turn["revision"]
                self._busy = False
                return turn
        except BaseException:
            self.stop()
            raise

    def stop(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self.revision >= 0:
                _rest(self.port)


def demo():
    """Produce the preview fixtures from real offline kernel deliveries."""
    from .core import Profile
    from .lumen import Conversation
    from .study import GOV

    inputs = ("My robot took its first step.", "I'm building a walking robot.", "Hello.",
              "How are you feeling?", "My robot fell over.")
    port = Loopback()
    for message in inputs:
        entity = Conversation(Profile("desk-demo", "Sol"), GOV)
        context = ""
        if message == "How are you feeling?":
            context = "Nine seconds ago, you promised an update in ten seconds."
            entity.hear("I'll show you in ten seconds.")
            entity.delivered(entity.reply(), False)
            entity.advance(9)
        entity.hear(message)
        display(port, entity.context()["delivery"])
        yield dict(message=message, reply=entity.reply(), context=context,
                   delivery=port.pose, wire=port.last.decode().strip())


def _open(port):
    if port is None:
        return nullcontext(Loopback())
    try:
        import serial
    except ImportError:
        raise LinkError("The USB adapter requires pyserial.") from None
    return serial.Serial(port, 115200, timeout=.25, write_timeout=.25)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--chat", action="store_true", help="Connect the SDK and type one message at a time.")
    parser.add_argument("--serial", metavar="PORT", help="Explicit local USB serial port for the eye sketch.")
    parser.add_argument("--display-only", action="store_true", help="Confirm the dedicated display sketch.")
    args = parser.parse_args(argv)
    if bool(args.serial) != args.display_only or (args.serial is not None and not args.serial):
        parser.error("USB requires both --serial PORT and --display-only.")
    try:
        if args.chat:
            client = EntityClient.from_env()
        with _open(args.serial) as port:
            if not args.chat:
                sent = False
                try:
                    for sample in demo():
                        if args.serial:
                            sample["wire"] = display(port, sample["delivery"]).decode().strip()
                            sent = True
                            time.sleep(1)
                        print(json.dumps(sample, ensure_ascii=False), flush=True)
                finally:
                    if sent:
                        _rest(port)
                return 0
            bridge = Bridge(client, port)
            try:
                print("Display only. Enter /stop to end the session.", flush=True)
                for line in sys.stdin:
                    message = line.strip()
                    if message.casefold() == "/stop":
                        break
                    if message:
                        turn = bridge.turn(message)
                        reply = TOKEN.sub("[redacted]", turn["reply"])
                        print(json.dumps({"reply": reply, "delivery": turn["delivery"]}), flush=True)
            finally:
                bridge.stop()
    except KeyboardInterrupt:
        return 130
    except (LinkError, OSError, ValueError):
        print("Display bridge stopped. Check the SDK configuration or dedicated eye sketch.", file=sys.stderr)
        return 1
    except EntityError:
        print("Entity request failed. Display bridge stopped.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
