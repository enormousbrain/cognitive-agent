# Developer console

Start the lab with Python 3.11+ from the repository root.

```sh
python -m cognitive_agent.lab
```

Open [Entities](http://127.0.0.1:8765/entities) and choose **New entity**. Name it Sol, turn up curiosity and try “I'm building a robot.” Save the link to resume this playground. Create Nova with lower curiosity and try the same message. Inspect the delivery, intent, chosen route and elapsed time beneath each conversation. Latency measures generation on the host, excluding upload, replay and speech.

## Ownership and portability

The local console assumes a trusted single-user machine. Every process on that machine can potentially manage these entities. Never proxy the lab or open it on a shared machine. The console checks the loopback Host and browser Origin and stores data in a separate SQLite file, by default `~/.cognitive-agent/developers.sqlite3`. Set `--developer-db PATH` to select an isolated project. Use appropriate disk protection. Deletion removes database records and cannot erase external backups or provider copies.

The protected website offers a per-tab sandbox with Sol and Nova. Reloading clears it. Under **Integrations**, export a portable profile. To start from a private Studio entity, choose **My entities → Cognitive observer → Entity profile → Export profile**. A profile includes the name, starting traits and faculty choices. An adaptive Studio voice becomes text. Inspect the file before sharing. Importing always creates a fresh ID and empty memory on save. No private ID, voice observations, retained memories, tokens, endpoint or chat text travel in that file.

## Swapping faculties

- Offline replies work without dependencies. Supply `--model-config PATH` using [the model configuration example](../lab-models.example.json) to enable host-defined Chat Completions routes. Match labels when moving between machines. Verify the configured endpoints and their data handling before enabling a model.
- The kernel routes new, supporting and contrary evidence to **Exploring evidence**. Other externally drafted replies use **Conversation**. A name, personal recall probe or boundary can be answered locally. Provider failure discards incomplete output. Choose offline fallback or stop. The identity and goal policy remain in Python.
- Remote drafting sends the current message and public cues. History is off by default. Enabling it can send up to six eligible exchanges to either configured model, including messages from before the setting changed. A playground remembers up to 32 exchanges (90 KB), with an explicit clear action. It does not promote durable private Studio memories.
- System speech needs an installed local voice. Add `--organism-web /path/to/organism/web` to render six Organism presets. The mic transcribes one turn at a time. On-device recognition depends on browser support. Browser recognition may transmit audio to the browser vendor. The separate [attunement experiment](attunement.md) lives in My entities.
- A local turn reserves one unit against the entity’s UTC daily allowance, including failed attempts. One active turn per entity holds a 90-second lease. A changed profile or cleared thread invalidates outstanding writes. In the hosted demo the tab simulates the limit, with no billing or durable quota. Other providers such as Whisper and ElevenLabs need host-side adapters before they can be selected.
