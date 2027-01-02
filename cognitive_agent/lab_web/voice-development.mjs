// Only a completed, ordinary reply can contribute one numeric observation.
// Keep one representative phrase, regardless of how a model chunks the reply.
export const original = Object.freeze({
  preset:'Velvet', rate:1.35, ending:'level', expression:'natural'
});

export function describe({preset, rate, ending, expression}) {
  return [preset, rate.toFixed(2) + '×', expression,
    ending === 'level' ? 'default ending' : ending + ' ending'].join(' · ');
}

export function decision({last, recipe}) {
  if (!last) return 'Waiting for a clear spoken reply.';
  if (last.action === 'considering') return 'Waiting for a second similar reading.';
  if (last.action === 'kept') return 'Kept the current voice.';
  const before = last.recipe, changes = [];
  if (recipe.rate !== before.rate) changes.push(recipe.rate > before.rate ? 'faster' : 'slower');
  if (recipe.expression !== before.expression)
    changes.push(recipe.expression === 'natural' ? 'natural expression' : recipe.expression);
  if (recipe.ending !== before.ending)
    changes.push((recipe.ending === 'level' ? 'default' : recipe.ending) + ' endings');
  return 'Next reply · ' + changes.join(' · ');
}

export function plan({own, recipe, preset, rate, learn, automatic}) {
  const voice = own ? recipe || original : {preset, rate};
  return {...voice, observe:!!(own && learn && !automatic)};
}

export function sample(turn, phrase, result) {
  if (!turn.plan.observe || !result?.measurement ||
      !['Chimera', 'Reference'].includes(result.renderer)) return;
  const words = phrase.trim().split(/\s+/).length;
  if (!phrase.trim() || words > 40) return;
  const {durationMs, medianHz, range, finalChange, voiced, pauseMs, brightness} = result.measurement;
  if (![durationMs, range, finalChange, pauseMs].every(Number.isInteger) ||
      ![medianHz, voiced, brightness].every(Number.isFinite) ||
      durationMs < 200 || durationMs > 5000 || medianHz < 60 || medianHz > 1100 ||
      range < 0 || range > 50 || Math.abs(finalChange) > 12 || voiced < .18 || voiced > 1 ||
      (pauseMs !== 0 && (pauseMs < 120 || pauseMs >= durationMs)) ||
      brightness < 0 || brightness > 1) return;
  const heard = {durationMs, medianHz, range, finalChange, voiced, pauseMs, brightness};
  const previous = turn.observation?.heard;
  if (previous && previous.durationMs * previous.voiced >= durationMs * voiced) return;
  const {preset, rate, ending, expression} = turn.plan;
  turn.observation = {version:1, renderer:result.renderer, recipe:{preset, rate, ending, expression},
    heard, words, statement:/[.!]$/.test(phrase.trim())};
}

export function evidence(turn, cut) {
  if (turn.plan.observe && turn.message && !cut && !turn.muted && turn.done && turn.reply.trim())
    return turn.observation;
}

// Compare on the same sentence, through the current device's real instrument.
// No dialogue, microphone, model, commit or new learning during an audition.
export async function audition(audio, recipe, signal) {
  const {preset, rate, ending, expression} = recipe;
  await audio.prepare(preset, rate, {observe:false, ending, expression});
  if (signal.aborted) return;
  await audio.speak('I want to try that again.', 'curious', signal, () => {});
}
