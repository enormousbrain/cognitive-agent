# Lil-Bot display bridge

Try the same delivery in three places. The playground animates each new reply. The simulator previews five fixed examples.
The command line runs either those examples or a conversation with one
entity. An optional USB connection shows the delivery on a dedicated OLED.

## Start without a device

Run from the repository root with Python 3.11+.

```sh
python -m cognitive_agent.lilbot
python -m cognitive_agent.lab --port 8765
```

The first command runs five synthetic conversations with Sol through the
offline kernel and a simulated serial port. The second starts the lab.
Open the [display simulator](http://127.0.0.1:8765/lilbot), select **Curious**
and then **Cautious**. Compare the messages with the eye shapes. Open
**What goes over USB?** to inspect each exchange. **Stop**, Escape and hiding
the page return the preview to rest. The initial still is a preview, and
**Play expression** starts its 2.4 seconds on screen.

The page uses fixtures from the first command. It has no credentials, live
model calls or Web Serial access. Tests compare its messages, frames and
pixels against the kernel, loopback and native renderer.

## Talk to a configured entity

Create a test entity in the [local developer console](http://127.0.0.1:8765/entities).
Choose offline models and send “I’m building a walking robot.” The small face above the conversation uses the same 128 × 64 renderer as the simulator. It receives only the completed delivery label and rests on timeout, tab hiding or entity switch. Select **Lil-Bot** to open the standalone simulator.

To use the terminal bridge, issue a dedicated key under **Integrations**. Configure the SDK in the bridge process
with `EB_ENTITY_ID`, a scoped `EB_API_KEY` with permission to talk, and optionally
`EB_BASE_URL` (defaults to `http://127.0.0.1:8765`). Prefer a short-lived session
token for the key. Use a secret manager or a hidden prompt. Keep credentials
out of chat, files, command arguments, screenshots and firmware.

```sh
python -m cognitive_agent.lilbot --chat
```

Type a message, e.g. “I’m building a walking robot.” Each line makes one
normal SDK turn. The terminal shows the reply and delivery after a successful
display acknowledgment. USB stays off. Enter `/stop` between turns or press
Ctrl+C to quit. The bridge creates no transcript file. Terminal scrollback,
the API's conversation state, usage limits and any configured provider still
apply. A missing display acknowledgment can occur **after** the API saved a
turn. The bridge never retries it automatically.

## Optional physical face

The [Lil-Bot pin map](https://github.com/jessebarrueta/lil-bot/blob/4cc4908933209cf8965cbe1d41b400e90d966142/firmware/README.md)
and [display notes](https://github.com/jessebarrueta/lil-bot/blob/4cc4908933209cf8965cbe1d41b400e90d966142/docs/UPSTREAM-README.md)
inform this standalone target. Use a spare ESP32-C3 SuperMini with a 128 × 64
SH1106 I²C OLED (SDA GPIO10, SCL GPIO7), USB CDC on boot and **all actuators
and their power disconnected**. Keep the walking robot and its firmware
separate. Opening a serial port can reset a board. Never point this bridge
at a motion controller.

The [eye sketch](../examples/lilbot/eyes/eyes.ino) uses
[U8g2](https://github.com/olikraus/u8g2/wiki/u8g2setupcpp). With the ESP32
Arduino core installed, the build check is

```sh
arduino-cli lib install U8g2
arduino-cli compile --fqbn esp32:esp32:esp32c3:CDCOnBoot=cdc examples/lilbot/eyes
```

This compiles only. Flashing a board would replace its existing firmware.
The bridge never flashes, scans for devices, sends servo commands, reads
sensors or enables radios. Only after independently verifying the dedicated
board is running the eye sketch, install
[pySerial](https://pyserial.readthedocs.io/en/latest/pyserial_api.html) on
the host and select its exact port. Both USB flags are required.

```sh
python -m pip install pyserial
python -m cognitive_agent.lilbot --serial "$DISPLAY_PORT" --display-only
python -m cognitive_agent.lilbot --chat --serial "$DISPLAY_PORT" --display-only
```

The first USB run shows the five offline samples. The second uses typed
conversation. The face receives **only** one of six display codes.

| Code | Delivery | Eyes |
| --- | --- | --- |
| 0 | Rest | Two short horizontal lines |
| 1 | Neutral | Open, level |
| 2 | Curious | One raised, looking right |
| 3 | Warm | Smiling arcs |
| 4 | Excited | Wide, bouncing |
| 5 | Cautious | Narrow, looking left |

## Limits and failure behavior

- A single SDK turn can be in flight. The bridge checks entity, request ID,
  increasing turn revision, known delivery and elapsed time under 30 seconds.
  It ignores instructions encoded in reply text. A stale response, API error
  or link failure ends the session. A stopped bridge cannot be rearmed by a
  late reply.
- USB uses 115200 baud, ASCII and LF. The board announces
  `EYE1 READY 00000001` with a fresh eight-digit hexadecimal value every
  400 ms. The host discards buffered announcements before each request,
  waits for a valid announcement and can send `EYE1 SHOW 00000001 2` once.
  The board rejects malformed, expired or consumed values. The host requires
  the matching `EYE1 ACK 00000001 2`. This freshness check assumes a trusted
  physical connection. It does not authenticate devices.
- An ACK means the parser accepted the pose. It cannot confirm pixels reached
  the screen. On exit the host tries to return the display to rest. The running
  board also returns to rest on its own after 2.4 seconds without a new command,
  including if the host disconnects. Reconnect by starting a new process.
  The device keeps no conversation state.
- Simulation covers command handling and rendering. Native parser tests
  require g++ and Node. An Arduino build and a bench check of the actual
  display, I²C wiring and USB timing are separate checks.

```sh
python -m unittest discover -s tests -p 'test_lilbot.py' -v
```
