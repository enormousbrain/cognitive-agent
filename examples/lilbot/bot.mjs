// Golden fixtures produced by python -m cognitive_agent.lilbot. Tests
// compare every reply and frame to the live kernel / loopback.
export const examples = [
  {"message": "My robot took its first step.", "reply": "That sounds promising. Does it happen again under the same conditions?", "context": "", "delivery": "neutral", "wire": "EYE1 SHOW 00000001 1"},
  {"message": "I'm building a walking robot.", "reply": "How does it know when it's about to fall?", "context": "", "delivery": "curious", "wire": "EYE1 SHOW 00000002 2"},
  {"message": "Hello.", "reply": "Hi, I'm Sol. What have you been exploring?", "context": "", "delivery": "warm", "wire": "EYE1 SHOW 00000003 3"},
  {"message": "How are you feeling?", "reply": "I'm excited about the update you mentioned!", "context": "Nine seconds ago, you promised an update in ten seconds.", "delivery": "excited", "wire": "EYE1 SHOW 00000004 4"},
  {"message": "My robot fell over.", "reply": "That changes the picture. What happened just before it went wrong?", "context": "", "delivery": "cautious", "wire": "EYE1 SHOW 00000005 5"}
];
export const hold = 2400;

// Integer pixel coordinates and truncating division match eye_link.h.
export function lit(pose, age, x, y) {
  const left = x < 64;
  let dx = x - (left ? 37 : 91), dy = y - 32;
  let w = 17, h = 16;
  if (!pose || age >= hold || age >= 1120 && age < 1240) h = 2;
  else if (pose === 2) {
    dx -= 4;
    dy += left ? 4 : 0;
    h = left ? 21 : 14;
  } else if (pose === 3) {
    dy -= 5;
    if (dy > Math.trunc(dx * dx / 32) - 2) return false;
  } else if (pose === 4) {
    w = 20;
    h = 22;
    dy += Math.trunc(age / 220) % 2 ? 3 : 0;
  } else if (pose === 5) {
    dx += 4;
    h = 13;
    if (dy < Math.trunc((left ? dx : -dx) / 3) - 5) return false;
  }
  const r = Math.min(h, 10);
  const u = Math.max(0, Math.abs(dx) - w + r), v = Math.max(0, Math.abs(dy) - h + r);
  return u * u + v * v <= r * r;
}

function paint(screen, reduced, pose, age, name) {
  screen.canvas.setAttribute("aria-label", "Lil-Bot’s eyes · " + name);
  screen.clearRect(0, 0, 128, 64);
  screen.fillStyle = "#bdffed";
  for (let y = 0; y < 64; y++)
    for (let x = 0; x < 128; x++)
      if (lit(pose, reduced.matches ? 0 : age, x, y)) screen.fillRect(x, y, 1, 1);
}



// The playground passes just the approved delivery label. No conversation
// text, grant or serial device ever reaches the display renderer.
export function attachFace(canvas) {
  const screen = canvas.getContext('2d');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let timer;
  function rest() {
    clearTimeout(timer);
    paint(screen, reduced, 0, 0, 'resting');
  }
  function show(delivery) {
    const code = examples.findIndex(sample => sample.delivery === delivery) + 1;
    if (!code || document.hidden) return rest();
    clearTimeout(timer);
    const began = performance.now();
    function frame() {
      const age = performance.now() - began;
      if (age >= hold || document.hidden) return rest();
      paint(screen, reduced, code, age, delivery);
      timer = setTimeout(frame, reduced.matches ? hold : 50);
    }
    frame();
  }
  rest();
  return {show,rest};
}

function start() {
  const el = id => document.getElementById(id);
  const screen = el("eyes").getContext("2d");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let selected = examples[1], timer;

  function stop() {
    clearTimeout(timer);
    el("stop").disabled = true;
    el("state").textContent = "At rest";
    el("clock").textContent = "Idle";
    el("life").value = 0;
    paint(screen, reduced, 0, 0, "resting");
  }

  function show(sample, still = false) {
    clearTimeout(timer);
    selected = sample;
    const {delivery, context, wire, message, reply} = sample;
    const code = Number(wire.at(-1));
    const began = performance.now();
    for (const button of el("poses").children)
      button.setAttribute("aria-pressed", String(button.value === delivery));
    el("message").textContent = message;
    el("reply").textContent = reply;
    el("context").hidden = !context;
    el("context").textContent = context;
    el("state").textContent = (still ? "Still · " : "") + delivery;
    el("wire").textContent = "EYE1 READY " + wire.split(" ")[2] + "\n" + wire + "\n" + wire.replace("SHOW", "ACK");
    el("stop").disabled = false;
    const update = () => {
      const age = performance.now() - began;
      if (age >= hold) return stop();
      el("clock").textContent = still ? "Preview" : ((hold - age) / 1000).toFixed(1) + " s";
      el("life").value = still ? 0 : hold - age;
      paint(screen, reduced, code, age, delivery);
      if (!still) timer = setTimeout(update, 50);
    };
    update();
  }

  for (const sample of examples) {
    const button = document.createElement("button");
    button.textContent = sample.delivery[0].toUpperCase() + sample.delivery.slice(1);
    button.value = sample.delivery;
    button.onclick = () => show(sample);
    el("poses").append(button);
  }
  el("play").onclick = () => show(selected);
  el("stop").onclick = stop;
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  document.addEventListener("keydown", event => { if (event.key === "Escape") stop(); });
  show(selected, true);
}

if (typeof document !== "undefined" && document.getElementById("eyes")) start();
