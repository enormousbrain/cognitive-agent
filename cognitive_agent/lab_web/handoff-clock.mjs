// A visible lab clock, four simulated seconds per real second. Time away from
// the page never counts as a pause. An elapsed timer only asks for a decision.
export function handoffClock({progress, check, active, later = setTimeout, clear = clearTimeout}) {
  let generation = 0, timer;
  function stop() {
    clear(timer);
    generation++;
  }
  function start(scene) {
    stop();
    const {lease, elapsed, phase, inspection} = scene;
    if (!lease || !['ready', 'waiting'].includes(phase)) return;
    const target = phase === 'ready' ? 6 : elapsed + inspection.retry;
    if (!(target > elapsed && target <= 60)) return;
    const ticket = generation;
    function tick(second) {
      if (ticket !== generation || !active()) return;
      progress(second, target);
      if (second === target) check(['check', lease, second]);
      else timer = later(() => tick(second + 1), 250);
    }
    tick(elapsed);
  }
  return {start, stop};
}
