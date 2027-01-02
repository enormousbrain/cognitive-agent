import test from 'node:test';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {attune, example, utteranceMeter} from '../cognitive_agent/lab_web/attunement.mjs';
import {createAudio} from '../cognitive_agent/lab_web/lumen-audio.mjs';

const base = Object.freeze({
  delivery:'neutral', signals:Object.freeze({excitement:.37, curiosity:.5, caution:.12, satisfaction:0}),
  goals:Object.freeze([{id:'learn'}]), selected:'learn'
});

test('synthetic examples change one reply without overriding caution, goals or base state', () => {
  assert.equal(attune(base, example('steady')), base);
  const pitch = attune(base, example('pitch')), spaced = attune(base, example('pauses'));
  assert.equal(pitch.delivery, 'excited');
  assert.equal(pitch.signals.excitement, .49);
  assert.equal(pitch.signals.curiosity, .56);
  assert.equal(spaced.delivery, 'warm');
  assert.equal(spaced.signals.excitement, .25);
  assert.equal(spaced.signals.curiosity, .53);
  assert.equal(pitch.goals, base.goals);
  assert.equal(pitch.selected, base.selected);
  assert.equal(spaced.signals.caution, base.signals.caution);
  for (const cue of [example('pitch'), example('pauses')])
    assert.equal(attune({...base, delivery:'cautious'}, cue).delivery, 'cautious');
  for (const cue of [{}, {movement:Infinity,pause:0}, {movement:1,pause:-1}, {movement:2,pause:0}])
    assert.equal(attune(base, cue), base);
  for (const excitement of [0,.5,1]) for (const movement of [0,.5,1]) for (const pause of [0,.5,1]) {
    const projected = attune({...base, signals:{...base.signals, excitement, curiosity:1}}, {movement, pause});
    assert.ok(Object.values(projected.signals).every(x => x >= 0 && x <= 1));
  }
});

test('meter measures relative changes only, trims outliers and excludes nonverbal gaps', () => {
  const meter = utteranceMeter();
  for (const pitch of [45, 63]) {
    for (let i = 0; i < 50; i++) meter.read(i*22, .1, pitch + (i < 25 ? 0 : 5));
    assert.deepEqual(meter.take(1100), {movement:.5,pause:0});
    assert.equal(meter.take(1100), null);
  }
  for (let i = 0; i < 100; i++) {
    const quiet = i < 20 || i > 80;
    const pitch = i > 30 && i < 55 ? null : i === 60 ? 70 : 50;
    meter.read(i*22, quiet ? 0 : .1, pitch);
  }
  assert.equal(meter.take(2200), null);
});

test('short, stale, discontinuous, reset and predominantly unvoiced readings are ignored', () => {
  const meter = utteranceMeter();
  for (const n of [5, 25]) {
    for (let i = 0; i < n; i++) meter.read(i*22, .1, i%2 ? 62 : 50);
    assert.equal(meter.take(n === 5 ? 110 : 2000), null);
  }
  for (const invalid of ['reset','dropped','noise','invalid']) {
    for (let i = 0; i < 20; i++) meter.read(i*22, .1, i%2 ? 60 : 50);
    if (invalid === 'reset') meter.reset();
    if (invalid === 'dropped') meter.read(700, .1, 55);
    if (invalid === 'invalid') meter.read(440, NaN, 60);
    if (invalid === 'noise') {
      for (let i = 20; i < 80; i++) meter.read(i*22, .08, null);
      meter.read(1760, .08, 62);
    }
    assert.equal(meter.take(invalid === 'noise' ? 1800 : 720), null);
  }
});

async function mic(t, pitch) {
  const log = {turns:[], errors:[], analyses:0, loads:[], now:100};
  t.mock.method(performance, 'now', () => log.now);
  const env = {
    AudioContext:class {
      state = 'running';
      audioWorklet = {addModule() {}};
      createGain() { return {gain:{}, connect() {}}; }
      async resume() {}
      async close() {}
    },
    AudioWorkletNode:class { port = {}; connect() {} }
  };
  const load = async name => {
    log.loads.push(name);
    return {
      'conversation-mic':{startMic:hooks => { log.hooks = hooks; hooks.onReady(); }},
      'conversation-policy':{decide:() => 'answer'},
      'conversation-voice':{conversationVoice:() => ({
        play:(_,intent) => { log.intent = intent; return {words:[]}; }, stop() {}, duck() {}
      }), speechProgress:() => ({elapsed:0,complete:true})},
      dsp:{presets:{Velvet:[]}},
      melody:pitch && {measurePitch:(samples, rate) => { log.analyses++; return pitch(samples,rate); }}
    }[name];
  };
  const audio = createAudio({
    onDraft() {}, onMic() {}, onInterrupt() {}, onError:msg => log.errors.push(msg),
    onTurn:(text,cue) => log.turns.push({text,cue})
  }, {env,load});
  t.after(() => audio.close());
  await audio.init(true,false);
  log.read = samples => {
    log.now += 22;
    log.hooks.onLevel(.1, samples, 48000);
  };
  return {audio,log};
}

test('the pitch dependency is opt-in and missing support fails before opening the microphone', async t => {
  const {audio,log} = await mic(t);
  await audio.startMic(false, utteranceMeter());
  assert.match(log.errors[0], /Pitch analysis unavailable/);
  assert.equal(log.hooks, undefined);
  await audio.startMic(false);
  assert.equal(log.hooks.withPitch, false);
  assert.equal(log.hooks.mode, 'local');
  assert.equal(log.loads.filter(name => name === 'melody').length, 1);
});

test('mic cues attach only to the final recognized turn, never to playback, tail, stop or stale callbacks', async t => {
  const {audio,log} = await mic(t, samples => ({pitch:samples[0] > 0 ? 60 : 50}));
  await audio.startMic(true, utteranceMeter());
  const hooks = log.hooks;
  assert.equal(hooks.withPitch, true);
  assert.equal(hooks.mode, 'browser');
  const feed = () => { for (let i = 0; i < 18; i++) log.read(Float32Array.of(i%2 ? .1 : -.1)); };
  feed();
  assert.equal(log.analyses, 0);
  hooks.onSpeech();
  hooks.onTranscript('look', false);
  feed();
  hooks.onTranscript('look here', true);
  assert.deepEqual(log.turns, [{text:'look here',cue:{movement:1,pause:0}}]);
  hooks.onTranscript('another', true);
  assert.equal(log.turns.at(-1).cue, null);
  await audio.prepare('Velvet', 1);
  const reply = attune(base, log.turns[0].cue);
  const playing = audio.speak('I see it.', reply.delivery, new AbortController().signal, () => {});
  assert.equal(log.intent, 'excitement');
  hooks.onSpeech();
  feed();
  hooks.onTranscript('I see it.', true);
  await playing;
  hooks.onSpeech();
  feed();
  hooks.onTranscript('thanks',true);
  assert.equal(log.turns.at(-1).cue,null);
  assert.equal(log.analyses,18);
  log.now += 600;
  hooks.onSpeech();
  feed();
  hooks.onTranscript('stop', true);
  assert.deepEqual(log.turns.map(t => t.text), ['look here','another','thanks']);
  hooks.onSpeech();
  feed();
  audio.stopMic();
  feed();
  hooks.onTranscript('stale', true);
  assert.equal(log.turns.length, 3);
  assert.equal(log.analyses,54);
});

test('optional mounted Organism measures synthetic pitch movement in real mic-shaped frames',
  {skip:!process.env.ORGANISM_WEB}, async t => {
    const {measurePitch} = await import(pathToFileURL(resolve(process.env.ORGANISM_WEB,'melody.mjs')));
    const {audio,log} = await mic(t,measurePitch);
    await audio.startMic(false, utteranceMeter());
    log.hooks.onSpeech();
    for (let i = 0; i < 40; i++) {
      const hz = i < 20 ? 200 : 320;
      log.read(Float32Array.from({length:4096}, (_,j) => .1 * Math.sin(j * 2 * Math.PI * hz / 48000)));
    }
    log.hooks.onTranscript('synthetic example',true);
    assert.ok(log.turns[0].cue.movement > .95);
  });
