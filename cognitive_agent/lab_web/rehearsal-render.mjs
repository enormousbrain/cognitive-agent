// Render a fixed speech probe inside the rehearsal worker. No microphone,
// audio destination, transcript or model is involved.
export const line = 'I want to try that again.';
const sampleRate = 48000;
const quantum = 128;

async function instrument(load, physical) {
  if (physical) {
    try {
      const [{loadChimera}, {createPhysicalProcessor}] =
        await Promise.all([load('load-chimera'), load('physical-worklet')]);
      const {module, planner} = await loadChimera();
      if (module && planner && createPhysicalProcessor)
        return {processor: createPhysicalProcessor, module, planner};
    } catch {
      // Select one renderer for the entire comparison before recording any take.
    }
  }
  return {processor: (await load('worklet')).createReferenceProcessor};
}

export async function createRenderer({load, physical = false}) {
  const [{conversationVoice}, {presetVoice}, {processor, module, planner}] =
    await Promise.all([load('conversation-voice'), load('project'), instrument(load, physical)]);

  function render({preset, rate, ending = 'level', expression = 'natural'}) {
    if (!['Velvet', 'Giant', 'Moth'].includes(preset) ||
        !Number.isFinite(rate) || rate < .75 || rate > 1.75 ||
        !['level', 'rising', 'falling'].includes(ending) ||
        !['natural', 'calmer', 'livelier'].includes(expression)) throw Error('Invalid rehearsal recipe');
    const preferences = {};
    if (ending !== 'level') preferences.ending = ending;
    if (expression !== 'natural') preferences.expression = expression;

    // A fresh instrument keeps the previous take's release out of the next one.
    const ctx = {sampleRate, currentTime: 0};
    let speaker;
    const Processor = processor(class {
      port = {postMessage(data) {
        if (data.type === 'physicalError') throw Error('Chimera rehearsal failed');
        if (data.type === 'speechBoundary') speaker.onSpeech(data);
      }};
    }, sampleRate);
    const node = new Processor({processorOptions: {module}});
    try {
      speaker = conversationVoice({
        ctx, planner, current: () => true, setLevel() {},
        captureVoice: () => presetVoice(preset, {engine: planner ? 'physical' : 'reference'}),
        send(data) {
          if (planner && data.type === 'params')
            data = {...data, posture: planner.posture(data.vowel, 'male')};
          node.port.onmessage({data});
        }
      });
      const {duration, clock} = speaker.play(line, 'neutral', rate, preferences, 'conversational');
      if (!Number.isFinite(duration) || duration <= 0 || duration > 4)
        throw Error('Invalid rehearsal duration');
      // A score ending exactly on a quantum posts its final marker in the next one.
      const size = Math.round(duration * sampleRate);
      const pcm = new Float32Array(size);
      const block = new Float32Array(quantum);
      for (let i = 0; i <= size; i += quantum) {
        ctx.currentTime = i / sampleRate;
        node.process([], [[block]]);
        for (let j = 0; j < quantum && i + j < size; j++) {
          if (!Number.isFinite(block[j])) throw Error('Invalid rehearsal audio');
          const fade = Math.min(1, (size - 1 - i - j) / (.005 * sampleRate));
          pcm[i + j] = block[j] * .6 * fade;
        }
      }
      if (clock.start == null || clock.end == null) throw Error('Incomplete rehearsal');
      return pcm;
    } finally {
      node.dispose?.();
    }
  }
  return {renderer: planner ? 'Chimera' : 'Reference', render};
}
