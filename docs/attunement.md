# Voice attunement

In **My entities**, open **Cognitive observer → Voice attunement**. The experiment asks whether a temporary change in delivery makes a conversation feel more responsive. It makes no claim about the speaker's identity, mood or intentions.

## Try it

1. Leave the microphone off. Compare **Steady**, **Pitch shifts** and **Pauses**. Each button uses the entity's current state and synthetic readings. Turn on **Speak** to compare the same sentence with the selected voice. The examples create no exchanges and need no model calls.
2. On a device with Organism and speech recognition, enable **Respond to my pitch changes and pauses** before starting the mic. Try the same sentence with a broad pitch sweep, then with a short pause between phrases. The default recognition mode requires on-device English support. The separate browser recognition option may send audio off the device.
3. Inspect the cue strengths, curiosity, excitement and delivery before and after the adjustment. A cautious delivery stays cautious. Short utterances, late transcripts, overlap or insufficient pitch evidence can result in no change.
4. Stop the mic or uncheck the option to clear the readings and turn off attunement. Unchecking also stops microphone capture. A phrase already playing can finish with its existing delivery. New phrases revert to the ordinary delivery.

## What changes

The client reuses the Organism microphone track and its optional local pitch detector. Analysis starts at speech onset. During an utterance the meter holds at most 360 pitch and quiet readings covering at most eight seconds. No audio buffer is kept. Playback and its 500 ms echo guard are excluded. Each final transcript consumes the readings once. A stop command, discarded turn, paused capture, entity switch or session end clears them.

The meter requires ten voiced frames spanning 180 ms, at least 35% pitched coverage of audible frames and a last voiced reading within 1.2 seconds. It trims the top and bottom tenth of pitch samples. Relative span from two to eight semitones and internal quiet gaps from 160 to 560 ms each map to a cue strength from zero to one. The percentages in the inspector are normalized strengths. Pauses temper pitch-driven excitement. Excitement can shift at most 12 percentage points either way, and curiosity can rise by at most six. Both stay within the unit interval.

Only the current spoken reply and its displayed signals use the projection. The inspector retains a comparison until the next turn or reset. Adjusted replies and synthetic examples cannot teach persistent voice preferences. Text generation, goal selection, memory and permissions use their usual inputs. No acoustic data or adjusted state is sent to the model or database. The existing transcript and reply still follow the normal private conversation rules.

These are experimental thresholds. Background sound, browser speech segmentation, room echo and recognition latency can affect the result. Live measurements need the optional Organism assets. The synthetic examples also work with text-only output.

## Check locally

Run `node --test tests/attunement.test.mjs tests/lumen-audio.test.mjs`. Set `ORGANISM_WEB` to an authorized local Organism web directory to include the synthetic waveform test with the real pitch detector. The tests use no physical microphone or live account.
