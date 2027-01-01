// No input device or audio destination. Measure and audition the exact same bytes.
import {createRenderer, line} from './rehearsal-render.mjs';
import {listen} from './rehearsal-ear.mjs';

export async function record({recipes, sentence, physical}, load, progress = () => {}) {
  if (sentence !== line || Object.keys(recipes).length !== 9) throw Error('Unexpected rehearsal');
  const [{measurePitch}, {phrasingListener}] = await Promise.all([load('melody'), load('listening')]);
  async function run(usePhysical) {
    const {renderer, render} = await createRenderer({load, physical:usePhysical});
    const clips = {};
    for (const [key, recipe] of Object.entries(recipes)) {
      progress(renderer, key);
      const samples = render(recipe);
      clips[key] = {samples, ...listen(samples, {measurePitch, phrasingListener})};
    }
    return {renderer, clips};
  }
  // If a physical take fails, redo the entire set on one instrument.
  if (physical) {
    try { return await run(true); } catch { /* no partial evidence */ }
  }
  return run(false);
}

if (typeof self !== 'undefined' && typeof document === 'undefined') {
  self.onmessage = async ({data}) => {
    try {
      const result = await record(data, name => import('/organism/' + name + '.mjs'),
        (renderer, key) => self.postMessage({progress:key, renderer}));
      self.postMessage(result, Object.values(result.clips).map(c => c.samples.buffer));
    } catch {
      self.postMessage({error:true});
    }
  };
}
