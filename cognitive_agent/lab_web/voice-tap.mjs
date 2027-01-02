// One in-flight phrase. A late result, an interruption or an unavailable ear
// must never block the conversation or transfer evidence to another phrase.
export async function createVoiceTap(env, ctx, output) {
  await ctx.audioWorklet.addModule(new URL('./voice-worklet.mjs', import.meta.url));
  const rate = ctx.sampleRate;
  const node = new env.AudioWorkletNode(ctx, 'lumen-voice-tap', {
    numberOfInputs: 1, outputChannelCount: [1]
  });
  let worker, closed, current, sequence = 0;

  function settle(measurement) {
    if (!current) return;
    clearTimeout(current.timer);
    current.resolve?.(measurement);
    current = null;
  }

  function discard() {
    if (!current) return;
    try { node.port.postMessage({type:'discard', id:current.id}); } catch { /* detached */ }
    settle();
  }

  function close() {
    if (closed) return;
    closed = true;
    discard();
    worker?.terminate();
    try { node.port.postMessage({type:'close'}); } catch { /* detached */ }
    try { output.disconnect(node); } catch { /* already disconnected */ }
    node.disconnect();
    node.port.close();
  }

  function start() {
    if (closed) return;
    discard();
    const id = ++sequence;
    current = {id};
    try {
      // Allocate off the render thread. Leave headroom for message delivery,
      // device latency and the caption poll on either side of the score.
      const buffer = new Float32Array(Math.ceil(rate * 6));
      node.port.postMessage({type:'arm', id, buffer}, [buffer.buffer]);
    } catch { close(); }
  }

  async function finish({clock, duration}) {
    if (!current) return;
    if (!Number.isFinite(clock?.start) || !Number.isFinite(clock?.end) ||
        !(duration >= .2 && duration <= 5)) return discard();
    const start = Math.round(clock.start * rate), end = Math.round(clock.end * rate);
    if (end - start !== Math.round(duration * rate)) return discard();
    return new Promise(resolve => {
      current.resolve = resolve;
      current.timer = setTimeout(discard, 180);
      try { node.port.postMessage({type:'finish', id:current.id, start, end}); }
      catch { close(); }
    });
  }

  try {
    worker = new env.Worker(new URL('./voice-analysis.mjs', import.meta.url), {type:'module'});
    worker.onerror = worker.onmessageerror = node.onprocessorerror = close;
    node.port.onmessage = ({data: {id, samples}}) => {
      if (current?.id !== id || !current.resolve) return;
      if (!samples) return settle();
      try { worker.postMessage({id, samples, rate}, [samples.buffer]); }
      catch { close(); }
    };
    worker.onmessage = ({data: {id, measurement, unavailable}}) => {
      if (unavailable) return close();
      if (current?.id === id && current.resolve) settle(measurement);
    };
    output.connect(node);
    node.connect(ctx.destination); // Silent output keeps the branch scheduled.
    return {start, finish, discard, close};
  } catch { close(); }
}
