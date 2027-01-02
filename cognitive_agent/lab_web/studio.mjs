// This page plays the reference host's observations. It never simulates a score.
import {createGallery, dailyGuide, journeys} from "./becoming.mjs";
import {createRehearsal} from "./rehearsal.mjs";
import {createStays} from "./stays.mjs";

const key = "cognitive-lab.studio.v1";
const titles = {
  becoming: "One shared voice. Run a month of encounters, or listen to the turning points.",
  together: "Equal experiences should keep the same preferences, goals and voice.",
  reverse: "Their histories are reversed. Do their voices follow?",
  paths: "One discovers a robot. The other hears a song. Will they ask the same question tomorrow?",
  matched: "Give both the same experiences. Their scores and choices should stay in sync.",
  swapped: "Reverse the original histories. See whether interests follow the experience.",
  social: "The same questions get different reactions. Who speaks after 14 seconds of silence?",
  promise: "Make the same promise to both, then cancel one. Watch the preparation goal.",
  names: "Try the name Pip. Make one name public and keep one private to Mira.",
  custom: "Choose an experience for each entity below. You control the clock."
};
const signals = {
  confidence: "Social confidence", curiosity: "Curiosity", caution: "Caution",
  excitement: "Excitement", energy: "Energy", frustration: "Frustration",
  surprise: "Surprise", satisfaction: "Satisfaction", uncertainty: "Uncertainty",
  interest: "Felt interest", Robotics: "Robotics interest", Music: "Music interest",
  Nature: "Nature interest", Astronomy: "Astronomy interest", temperament:"Expression"
};
const $ = (selector, root = document) => root.querySelector(selector);
const percent = x => Math.round(x * 100) + "%";
const cap = word => word[0].toUpperCase() + word.slice(1);
const person = e => cap(e.person_id);
const goal = e => e.goals.find(g => g.id === e.selected);
const put = (el, content) => { el.textContent = content; };

export function measure(e, metric) {
  if (metric === "confidence") return e.confidence;
  if (metric === "temperament") return e.self?.temperament ?? .5;
  return e.signals[metric] ?? e.interests.find(t => t.label === metric)?.interest ?? 0;
}

export function contrast(frame, metric) {
  const values = frame.entities.map(e => measure(e, metric));
  return {metric, values, delta: Math.abs(values[0] - values[1])};
}

export function widest(frame) {
  return Object.keys(signals).map(k => contrast(frame, k))
    .reduce((best, item) => item.delta > best.delta ? item : best);
}

export function duration(total) {
  const units = [[86400, "d"], [3600, "h"], [60, "m"], [1, "s"]];
  const parts = [];
  for (const [size, label] of units) {
    const whole = Math.floor(total / size);
    if (whole) parts.push(whole + label);
    total %= size;
  }
  return parts.join(" ") || "0s";
}

export function describe(e) {
  const x = e.experience, d = x.decision;
  if (d) return `Would ${d.action} · ${d.question || d.reason}`;
  if (x.reply) return `“${x.reply}${x.cut ? "…" : ""}”`;
  if (e.naming.pending) return `${e.naming.pending} is only a suggestion. Choose who can use it.`;
  if (e.naming.scope !== "canonical" || /name|approval/.test(x.event)) return nameInfo(e);
  if (e.relationship.sessions && /question/.test(x.event))
    return `Confidence with ${person(e)} is now ${percent(e.confidence)}.`;
  if (e.follow_up) return follow(e);
  if (e.interests.length) return e.interests[0].question;
  return `Ready to listen to ${person(e)}. No topic has caught my attention yet.`;
}

function nameInfo(e) {
  const audience = {relationship: `with ${person(e)} only`, entity: "with everyone", canonical: "original name"};
  return `${e.name} · ${audience[e.naming.scope]}`;
}

function follow(e) {
  const f = e.follow_up;
  if (f.status !== "pending") return "Follow-up " + f.status + ".";
  if (!e.capabilities.includes("prepare")) return "Still expected. This device can’t prepare.";
  return e.time < f.start ? `Expecting a return in ${duration(f.start - e.time)}.` : "The return window is open.";
}

function guide(preset, step, events, frame) {
  if (!step) return titles[preset];
  const [kind, left, right] = events[step - 1];
  const [a, b] = frame.entities;
  if ([left,right].includes("original")) return "A listener preference can influence the next trial. It cannot set a voice.";
  switch (kind) {
    case "restart": return "Both resumed from JSON checkpoints with fresh permissions.";
    case "pause": return "After 14 seconds of silence, would either ask a question? Preview only.";
    case "time": return `${duration(left)} elapsed on both clocks. Watch what lasts and what fades.`;
    case "person": return `${person(a)} is here. Each entity opens its own history with this person.`;
    case "body": return left === "speaker" ? "The speaker only permits routine replies." : "The lab can investigate and prepare again.";
  }
  if (left === "identity" && right === left) return `${person(a)} asks both entities their names.`;
  if (left === "interests" && right === left) return "Same question. Compare the topics they choose.";
  if (left === "adopt" && right === "nickname") return "Mira approves one public name and one private nickname.";
  if (left === right) return "Both received the same experience.";
  if (a.selected !== b.selected) return "Different goals are leading. Inspect each decision to see why.";
  return "The experiences differ. Both still favor the same goal.";
}

function append(parent, tag, value, cls) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (value) put(node, value);
  parent.append(node);
  return node;
}

function breakdown(terms) {
  return Object.entries(terms).filter(([,v]) => Math.abs(v) >= .0005)
    .map(([k,v]) => `${k} ${v > 0 ? "+" : ""}${v.toFixed(3)}`).join("  ·  ");
}

function inspect(root, e) {
  root.replaceChildren();
  const heading = s => append(root, "strong", s);
  const line = s => append(root, "p", s);
  heading(nameInfo(e));
  line(`${e.label} · ${person(e)} · ${e.capabilities.join(", ")}`);
  line(`${e.relationship.sessions} feedback events in memory. Confidence shift ${(100 * e.relationship.adjustment).toFixed(1)} points.`);
  if (e.follow_up) line(follow(e));
  const d = e.experience.decision;
  if (d) {
    heading(`Initiative · ${d.action}`);
    line(d.reason);
    line(`Delay ${d.delay}s · score ${d.score.toFixed(3)} · threshold ${d.threshold.toFixed(3)}`);
    if (d.candidate) line("Candidate · " + d.candidate);
    if (Object.keys(d.terms).length) line(breakdown(d.terms));
  }
  for (const g of e.goals) {
    heading(`${g.label} · ${g.score.toFixed(3)}`);
    if (!g.eligible) line("Blocked by " + g.reasons.join(", "));
    line(breakdown(g.terms));
  }
  for (const t of e.interests) {
    heading(`${t.label} · ${percent(t.interest)} · ${t.status}`);
    line(t.question);
    line(`Evidence weight ${t.mass.toFixed(2)} · conflict ${percent(t.conflict)} · knowledge gap ${percent(t.gap)}`);
  }
  if (e.reflections.length) heading("Recent reflection");
  for (const r of e.reflections.slice(-4)) line(duration(r.at) + " · " + r.label);
}

function paintLane(card, e) {
  const result = goal(e);
  put($(".identity .tag", card), e.label === "Lumen" ? "Entity A" : "Entity B");
  put($(".identity h2", card), e.label);
  put($(".tone", card), e.name !== e.label ? nameInfo(e) : e.delivery);
  put($(".stimulus", card), e.experience.event);
  put($(".answer", card), describe(e));
  put($(".objective strong", card), result?.label || "No eligible goal");
  put($(".objective span", card), result?.score.toFixed(3) ?? "—");
  const main = e.interests[0]?.label;
  const rows = [main || "topic", "curiosity", "confidence", "caution", "excitement"];
  const meters = $(".meters", card);
  rows.forEach((metric, i) => {
    let row = meters.children[i];
    if (!row) {
      row = append(meters, "div", "", "meter");
      append(row, "span");
      append(append(row, "div", "", "track"), "i");
      append(row, "b");
    }
    const value = percent(measure(e, metric));
    put($("span", row), signals[metric] || "Top interest");
    $("i", row).style.width = value;
    put($("b", row), metric === "topic" ? "—" : value);
  });
  inspect($(".why div", card), e);
}

// Draw only the observed prefix. The dashed trace remains visible on equal paths.
function plot(frames, step) {
  const {metric, values, delta} = $("#metric").value === "auto" ? widest(frames[step])
    : contrast(frames[step], $("#metric").value);
  const past = frames.slice(0, step + 1).map(f => contrast(f, metric));
  const first = past.findIndex(x => x.delta > 1e-8);
  const suffix = first > 0 ? "First difference at step " + first + "." : "Equal so far.";
  const points = (delta * 100).toFixed(1);
  put($("#gap"), delta === 0 ? "Equal on this signal" : points === "0.0" ? "Under 0.1 point" : points + " points apart");
  put($("#explain"), signals[metric] + " · " + suffix);
  const svg = $("#history");
  svg.replaceChildren();
  function draw(tag, attrs) {
    const node = document.createElementNS(svg.namespaceURI, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    svg.append(node);
  }
  for (let y = 6; y <= 98; y += 23)
    draw("line", {x1:0, x2:480, y1:y, y2:y, stroke:"#30404e", "stroke-dasharray":"3 5"});
  const x = i => 5 + 470 * i / Math.max(1, frames.length - 1);
  const y = v => 98 - 92 * v;
  draw("line", {x1:x(step), x2:x(step), y1:0, y2:104, stroke:"#637383"});
  values.forEach((value, i) => {
    put($("#values").children[i], frames[step].entities[i].label + " " + percent(value));
    const color = i ? "var(--b)" : "var(--a)";
    draw("polyline", {points:past.map((p,k) => x(k) + "," + y(p.values[i])).join(" "),
      fill:"none", stroke:color, "stroke-linejoin":"round", "stroke-width":2.5,
      "stroke-dasharray":i ? "5 4" : "none"});
    draw("circle", {cx:x(step), cy:y(value), r:i ? 3 : 5, fill:color});
  });
}

// A projected surface of longitude rings. Both portraits use the same phase
// and geometry for matching inputs, with color as the only lane identifier.
function portrait(canvas, accent) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return () => {};
  let width, height, ratio;
  const resize = () => {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    ratio = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, width / 2, height / 2);
  };
  resize();
  return (e, t) => {
    if (width !== canvas.clientWidth || height !== canvas.clientHeight) resize();
    const {sin, cos, PI} = Math;
    const {curiosity, excitement, caution} = e.signals;
    const field = (e.interests[0]?.interest || 0);
    const radius = Math.min(height, width) * .389;
    const roll = .45 + e.confidence + .22 * sin(t);
    const twist = 1.05 + .6 * sin(t * .8) + 1.3 * field;
    const tilt = -.32 + caution + .25 * sin(t * .63);
    ctx.clearRect(-width/2, -height/2, width, height);
    ctx.globalCompositeOperation = "lighter";
    ctx.lineWidth = .68;
    const glow = ctx.createRadialGradient(0, 0, 0, 0, 0, 1.32 * radius);
    glow.addColorStop(0, accent + "12");
    glow.addColorStop(.66, accent + "27");
    glow.addColorStop(1, accent + "00");
    ctx.fillStyle = glow;
    ctx.fillRect(-width/2, -height/2, width, height);
    ctx.fillStyle = ctx.strokeStyle = accent;
    for (let i = 0; i < 60; i++) {
      const a = PI * i / 30;
      ctx.beginPath();
      for (let j = 0; j <= 72; j++) {
        const b = PI * j / 72;
        const angle = a + twist * sin(2 * b + t) + t * .45;
        const r = radius * (1 + (.1 + .12 * excitement) * sin(3*a + t) * sin(b)
                         + (.075 + field * .09) * sin(5*b + a + t) * sin(b));
        const x = r * sin(b) * cos(angle);
        const y = r * cos(b);
        const z = r * sin(b) * sin(angle);
        const v = y * cos(tilt) + z * sin(tilt);
        const depth = (z * cos(tilt) - y * sin(tilt)) / Math.max(1, radius);
        const scale = 1 + depth * .14;
        const u = (x * cos(roll) - v * sin(roll)) * scale;
        const w = (x * sin(roll) + v * cos(roll)) * scale;
        ctx.lineTo(u, w);
        if (j % 2 === 0 && j > 2 && j < 70) {
          const flash = Math.max(0, sin(j * 3 + i * 11 + t * 2)) ** 12;
          const dot = .85 + depth * .38 + flash * (1 + curiosity);
          ctx.globalAlpha = .39 + .28 * depth + .28 * flash;
          ctx.fillRect(u - dot / 2, w - dot / 2, dot, dot);
        }
      }
      ctx.globalAlpha = .12 + .07 * sin(a * 4 + t);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  };
}

const comparable = ["paths", "matched", "swapped"];
export function fork(events, cursor, event) {
  return [...events.slice(0, cursor), event];
}

// Only send event codes we recognize, even if local data has been edited.
export function validSavedRun(run, {presets, experiences, limit}) {
  if (!run || typeof run.preset !== "string" || !Object.hasOwn(presets, run.preset)
      || !Number.isInteger(run.step) || run.step < 0 || !Array.isArray(run.custom)
      || run.custom.length > limit) return false;
  let seconds = 0;
  return run.custom.every(event => {
    if (!Array.isArray(event)) return false;
    const [type, value] = event;
    switch (type) {
      case "restart": return event.length === 1;
      case "day":
      case "pair":
        if (type === "day") seconds += 86400;
        return seconds <= 2592000 && event.length === 3 && (value !== "idle" || event[2] !== "idle")
        && event.slice(1).every(k => typeof k === "string" && Object.hasOwn(experiences, k));
      case "person": return event.length === 2 && ["mira","rowan"].includes(value);
      case "body": return event.length === 2 && ["lab","speaker"].includes(value);
      case "time":
      case "pause":
        if (event.length !== 2 || !(type === "time" ? [14,60,300,600,3600,43200,86400,259200].includes(value) : value === 14))
          return false;
        seconds += value;
        return seconds <= 2592000;
      default: return false;
    }
  });
}

async function evaluate(events) {
  const response = await fetch("/api/lumen", {
    method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify({op:"studio", version:1, events})
  });
  if (!response.ok) throw Error("Unable to replay experiment");
  const data = await response.json();
  if (data.version !== 1 || data.frames.length !== events.length + 1) throw Error("Unexpected replay");
  return data;
}

async function start() {
  const initial = await evaluate([]);
  const {presets, limit, experiences} = initial;
  const cards = ["--a", "--b"].map(color => {
    const card = $("#lane").content.firstElementChild.cloneNode(true);
    $(".twins").append(card);
    const accent = getComputedStyle(document.documentElement).getPropertyValue(color).trim();
    return {card, draw:portrait($("canvas", card), accent)};
  });
  for (const [id, label] of Object.entries(experiences)) {
    for (const select of [$("#left"), $("#right")]) select.add(new Option(label, id));
  }
  $("#right").value = "music";
  for (const [id, label] of Object.entries({auto:"Largest difference", ...signals}))
    $("#metric").add(new Option(label, id));

  let preset = "becoming", events = presets.becoming, frames = initial.frames, step = 0;
  let timer = null, busy = false, lastDraw = 0, custom = [], saved = true;
  const gallery = createGallery(cards, {pause:stop, move:jump});
  let rehearsal, stays;
  function openLab(name) {
    if (busy) return;
    interrupt();
    error("");
    stays?.hide();
    rehearsal?.hide();
    $("#studio").hidden = true;
    $("#preset").value = name;
    put($("h1"), name === "stays" ? "What Stays With Me" : "Entity Studio");
    if (name === "stays") {
      put($("#intro"), "One story, two listeners. What will Sol and Nova bring up days later?");
      stays ??= createStays();
      stays.open();
    } else {
      put($("#intro"), "Hearing myself · What sounds right to me? What would I change for someone else?");
      rehearsal ??= createRehearsal();
      rehearsal.open();
    }
    window.history.replaceState(null, "", "#" + name);
  }
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  function animate(ms) {
    if (ms - lastDraw >= 50 && !document.hidden && !$("#studio").hidden) {
      lastDraw = ms;
      cards.forEach(({draw}, i) => draw(frames[step].entities[i], motion.matches ? 0 : ms * .00046));
    }
    if (!motion.matches) requestAnimationFrame(animate);
  }
  motion.addEventListener("change", () => { if (!motion.matches) requestAnimationFrame(animate); });
  function still() {
    if (motion.matches) cards.forEach(({draw}, i) => draw(frames[step].entities[i], 0));
  }
  window.addEventListener("resize", still);
  function remember() {
    try {
      localStorage.setItem(key, JSON.stringify({preset, custom, step}));
    } catch { saved = false; }
    put($("#storage"), "Synthetic data · No model calls · " + (saved ?
      "This browser saves your step and custom event codes." : "Storage unavailable. Changes last until reload."));
  }
  function transport() {
    gallery.lock(busy);
    put($("#play span"), timer ? "Pause" : step && step === events.length ? "Replay" : "Run");
    $("#play path").setAttribute("d", timer ? "M3 2h4v12H3zM9 2h4v12H9z" : "M3 2L14 8L3 14Z");
    $("#prev").disabled = busy || !step;
    $("#next").disabled = busy || step === events.length;
    $("#play").disabled = $("#scrub").disabled = busy || !events.length;
    $("#preset").disabled = busy;
    $("#open-stays").disabled = $("#open-hearing").disabled = busy;
    $("#apply").disabled = busy || ($("#left").value === "idle" && $("#right").value === "idle");
    $("#day").disabled = $("#apply").disabled || frames[step]?.at > 29 * 86400;
  }
  function stop() {
    clearInterval(timer);
    timer = null;
    transport();
  }
  function interrupt() {
    gallery.stop();
    stop();
  }
  function show() {
    const frame = frames[step], [first] = frame.entities;
    const developing = journeys.includes(preset) || preset === "custom";
    put($("#intro"), developing ? "Two identical starting personalities. What will they become?" :
      "Two minds start alike. Change their experiences and watch what they choose.");
    $("#preset").value = preset;
    $("#scrub").max = events.length;
    $("#scrub").value = step;
    put($("#step"), `${step} / ${events.length}`);
    put($("#clock"), journeys.includes(preset) ? "Day " + frame.at / 86400 : "+" + duration(frame.at));
    put($("#guide"), dailyGuide(frame, frames[step-1], events[step-1]) || guide(preset, step, events, frame));
    put($("#visit"), person(first) + " · " + (first.body_id === "lab" ? "Full lab" : "Speaker"));
    cards.forEach(({card}, i) => paintLane(card, frame.entities[i]));
    gallery.paint(frames, step, developing);
    plot(frames, step);
    put($("#branch"), frame.at > 29 * 86400 ? "Rewind to an earlier day to change their history or start a new month." : step < events.length ?
      "Adding a step here keeps the past and replaces the remaining steps in your experiment." :
      "Give each entity a different experience or ask them both the same question.");
    put($("#person"), "Talk with " + (first.person_id === "mira" ? "Rowan" : "Mira"));
    put($("#body"), first.body_id === "lab" ? "Use speaker" : "Use full lab");
    still();
    transport();
    remember();
  }
  function error(message) {
    put($("#error"), message);
    $("#error").hidden = !message;
    if (message) $("#error").scrollIntoView({block:"nearest"});
  }
  function jump(to) {
    step = Math.min(Math.max(0, to), events.length);
    if (step === events.length) stop();
    show();
  }
  async function load(next, list, to) {
    if (busy) return;
    interrupt();
    error("");
    busy = true;
    transport();
    $(".workbench").inert = true;
    try {
      const nextData = list.length ? await evaluate(list) : initial;
      preset = next;
      events = list;
      if (next === "custom") custom = list;
      frames = nextData.frames;
      jump(to);
    } catch {
      $("#preset").value = preset;
      error("Couldn’t replay this experiment. Your last run is intact. Check the connection and try again.");
    } finally {
      busy = false;
      $(".workbench").inert = false;
      transport();
    }
  }
  function add(event) {
    interrupt();
    const elapsed = event[0] === "day" ? 86400 : ["pause","time"].includes(event[0]) ? event[1] : 0;
    if (step >= limit || frames[step].at + elapsed > 2592000) {
      error("Limit reached. Rewind or start fresh to stay within 80 steps and 30 simulated days.");
      return;
    }
    return load("custom", fork(events, step, event), step + 1);
  }

  const metricFor = name => journeys.includes(name) ? "temperament" :
    ({social:"confidence", promise:"excitement"})[name] || "auto";
  $("#preset").onchange = event => {
    const next = event.target.value;
    if (next === "hearing" || next === "stays") return openLab(next);
    if ($("#studio").hidden) {
      rehearsal?.hide();
      stays?.hide();
      put($("h1"), "Entity Studio");
      $("#studio").hidden = false;
      window.history.replaceState(null, "", location.pathname);
      show();
    }
    const keep = [comparable,journeys].some(group => group.includes(next) && group.includes(preset));
    $("#metric").value = metricFor(next);
    load(next, next === "custom" ? custom : presets[next], keep ? step : next === "custom" ? custom.length : 0);
  };
  $("#open-hearing").onclick = () => openLab("hearing");
  $("#open-stays").onclick = () => openLab("stays");
  $("#play").onclick = () => {
    gallery.stop();
    if (timer) return stop();
    if (step === events.length) jump(0);
    timer = setInterval(() => jump(step + 1), journeys.includes(preset) ? 1600 : 2700);
    jump(step + 1);
  };
  $("#next").onclick = () => { interrupt(); jump(step + 1); };
  $("#prev").onclick = () => { interrupt(); jump(step - 1); };
  $("#scrub").oninput = ev => { interrupt(); jump(Number(ev.target.value)); };
  $("#metric").onchange = () => plot(frames, step);
  $("#left").onchange = $("#right").onchange = transport;
  $("#apply").onclick = () => add(["pair", $("#left").value, $("#right").value]);
  $("#day").onclick = () => add(["day", $("#left").value, $("#right").value]);
  $("#probe").onclick = () => add(["pair", "interests", "interests"]);
  $("#pause").onclick = () => add(["pause", 14]);
  $("#advance").onclick = () => add(["time", Number($("#elapsed").value)]);
  $("#restart").onclick = () => add(["restart"]);
  $("#person").onclick = () => add(["person", frames[step].entities[0].person_id === "mira" ? "rowan" : "mira"]);
  $("#body").onclick = () => add(["body", frames[step].entities[0].body_id === "lab" ? "speaker" : "lab"]);
  $("#clear").onclick = () => load("custom", [], 0);
  document.addEventListener("visibilitychange", () => { if (document.hidden) interrupt(); });

  let restore;
  try { restore = JSON.parse(localStorage.getItem(key)); } catch { saved = false; }
  if (validSavedRun(restore, initial)) {
    custom = restore.custom;
    preset = restore.preset;
    step = restore.step;
  }
  events = preset === "custom" ? custom : presets[preset];
  $("#metric").value = metricFor(preset);
  $("#loading").hidden = true;
  $("#studio").hidden = false;
  await load(preset, events, step);
  if (frames.length !== events.length + 1) {
    events = custom = [];
    preset = "custom";
    step = 0;
    show();
    error("The saved run couldn’t be loaded. Choose a new experiment.");
  }
  if (["#hearing", "#stays"].includes(location.hash)) openLab(location.hash.slice(1));
  if (!motion.matches) requestAnimationFrame(animate);
}

if (typeof document !== "undefined") {
  start().catch(() => {
    $("#loading").hidden = true;
    $("#error").hidden = false;
    put($("#error"), "Couldn’t load Entity Studio. Refresh to try again.");
  });
}
