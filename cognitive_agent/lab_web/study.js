"use strict";

const $ = id => document.getElementById(id);
const colors = {sky: "#7bdcca", rhythm: "#ffa567", garden: "#b3a4ff"};
const percent = n => Math.round(100 * n) + "%";
const day = time => Math.floor(time / 86400) + 1;
const stamp = time => "Day " + day(time) + " · " + String(Math.floor(time / 3600) % 24).padStart(2, "0") + ":00";
const sources = steps => steps.map(step => "#" + step).join(", ");
let catalog, run, cursor, timer, base = null, busy = false, edited = false;
const meetingRun = () => run && run.frames[1] && !!run.frames[1].meeting;
const firstStep = () => meetingRun() ? 1 : 0;

function add(parent, tag, text = "", css = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = css;
  parent.append(element);
  return element;
}

function clear(id) {
  $(id).textContent = "";
  return $(id);
}

function notice(text = "", error = false) {
  $("notice").className = error ? "error" : "";
  $("notice").textContent = text;
  $("notice").hidden = !text;
  if (error) $("notice").scrollIntoView({block: "nearest"});
}

async function api(body) {
  const response = await fetch("/api/study", body ? {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
  } : {});
  const data = await response.json();
  if (!response.ok) {
    if (response.status === 409) {
      catalog = await api();
      if (base && base.version !== catalog.slots[base.slot].version) base = null;
      drawSlots();
    }
    throw new Error(data.error);
  }
  return data;
}

// Only one in-flight operation may change the run or its checkpoint reference.
async function change(operation) {
  if (busy) return;
  busy = true;
  pause();
  notice();
  try {
    await operation();
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
    if (run) render();
  }
}

function accept(result, reference = null, dirty = false) {
  run = result;
  cursor = run.frames.length - 1;
  base = reference;
  edited = dirty;
  $("temperament").value = run.scenario.temperament;
  $("reflection").value = run.scenario.reflection ? "on" : "off";
  if (meetingRun() && !["meeting", "example"].includes($("preset").value)) $("preset").value = "meeting";
  if (!meetingRun() && ["meeting", "example"].includes($("preset").value)) $("preset").value = "sky";
  const moments = clear("moments");
  const names = {formed: "goal", settled: "settled", reopened: "reopened", faded: "faded"};
  for (const [i, r] of run.reflections.entries()) {
    if (!names[r.action]) continue;
    const frame = run.frames.find(f => f.reflections > i);
    const label = "D" + day(r.at) + " · " + catalog.topics[r.topic][0] + " " + names[r.action];
    const button = add(moments, "button", label);
    button.dataset.step = frame.step;
    button.onclick = () => seek(frame.step);
  }
  const events = clear("events");
  for (const frame of run.frames.slice(firstStep()).reverse()) {
    const button = add(events, "button", "", "event");
    add(button, "span", "#" + frame.step + " · D" + day(frame.time), "stamp");
    add(button, "span", frame.label);
    button.onclick = () => seek(frame.step);
  }
}

function prefix() {
  return {...run.scenario, events: run.scenario.events.slice(0, cursor)};
}

function append(event) {
  if (cursor !== run.frames.length - 1) return;
  change(async () => {
    const scenario = prefix();
    scenario.events.push(event);
    accept(await api({op: "run", scenario, base}), base, true);
  });
}

function goal(id) {
  if (!id) return "No eligible goal";
  if (id === "prepare") return "Prepare for visit";
  if (id === "routine") return "Daily routine";
  return "Explore " + catalog.topics[id.slice(8)][0].toLowerCase();
}

function metrics(parent, values) {
  const grid = add(parent, "div", "", "metrics");
  for (const [key, value] of Object.entries(values)) {
    const row = add(grid, "div", key, "metric");
    add(row, "b", value.toFixed(3));
  }
}

// Time is the x axis. Several observations can share one timestamp.
function chart() {
  if (!run || meetingRun()) return;
  const canvas = $("chart");
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const scale = window.devicePixelRatio || 1;
  canvas.width = w * scale;
  canvas.height = h * scale;
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  const frames = run.frames, current = frames[cursor];
  const start = frames[0].time, end = frames[frames.length - 1].time;
  const x = t => 36 + (w - 52) * (t - start) / Math.max(end - start, 1);
  const y = value => 11 + (h - 40) * (1 - value);
  function line(points, color, width) {
    ctx.beginPath();
    points.forEach(([a, b]) => ctx.lineTo(a, b));
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  }
  ctx.font = "11px monospace";
  ctx.fillStyle = "#a9b4b7";
  for (const value of [0, .25, .5, .75, 1]) {
    line([[36, y(value)], [w - 16, y(value)]], "#343d40", 1);
    ctx.fillText(percent(value), 0, y(value) + 4);
  }
  ctx.textAlign = "center";
  const stride = Math.max(1, Math.ceil(day(end) * 36 / (w - 52)));
  for (let d = 1; d <= day(end); d += stride) {
    ctx.fillText("D" + d, x(Math.max(start, (d - 1) * 86400)), h - 6);
  }
  line([[x(current.time), y(0)], [x(current.time), y(1)]], "#d8e1df", 1);
  for (const [key, color] of Object.entries(colors)) {
    const point = f => [x(f.time), y(f.topics[key].interest)];
    if (frames.some(f => f.topics[key].interest)) {
      ctx.globalAlpha = .32;
      line(frames.map(point), color, 2);
      ctx.globalAlpha = 1;
      line(frames.slice(0, cursor + 1).map(point), color, 2.5);
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(...point(current), 4, 0, 2 * Math.PI);
      ctx.fill();
    }
  }
  canvas.onclick = e => {
    const nearest = frames.reduce((a, b) =>
      Math.abs(x(a.time) - e.offsetX) < Math.abs(x(b.time) - e.offsetX) ? a : b);
    seek(nearest.step);
  };
}

function drawTopics(frame) {
  const topics = clear("topics"), legend = clear("legend");
  $("episodes").textContent = frame.episodes + " encounters";
  for (const [key, [name, question]] of Object.entries(catalog.topics)) {
    const t = frame.topics[key], item = add(topics, "div", "", "topic");
    const entry = add(legend, "span");
    add(entry, "i", "", "dot").style.background = colors[key];
    add(entry, "span", name + " " + percent(t.interest));
    const title = add(item, "div", "", "topline");
    add(title, "strong", name).style.color = colors[key];
    add(title, "span", t.status + " · " + percent(t.interest));
    const bar = add(add(item, "div", "", "track"), "i");
    bar.style.width = percent(t.interest);
    bar.style.background = colors[key];
    if (t.status === "unseen") continue;
    add(item, "div", question);
    add(item, "p", "Evidence weight " + t.mass + " · Belief " + percent(t.probability) +
        " · Information gap " + percent(t.gap));
    if (t.origin.length) add(item, "p", "Goal from steps " + sources(t.origin));
    if (t.plan) add(item, "p", "Next idea · " + t.plan);
  }
  const actions = {consider: "Considered", review: "Planned a follow-up", formed: "Formed a goal",
    settled: "Settled the question", reopened: "Reopened the question", revisited: "Revisited", faded: "Let go"};
  const activity = clear("activity");
  if (!frame.reflections) add(activity, "p", run.scenario.reflection ?
    "Record an experience, then cross noon or midnight to give Lumen time to reflect." :
    "Private reflection is off for this run.");
  for (const r of run.reflections.slice(0, frame.reflections).reverse()) {
    const entry = add(activity, "div", "", "entry");
    add(entry, "span", stamp(r.at) + " · " + sources(r.sources), "stamp");
    add(entry, "strong", actions[r.action] + " · " + catalog.topics[r.topic][0]);
    if (r.plan) add(entry, "p", r.plan + " · Goal score " + r.score.toFixed(3), "answer");
    add(entry, "p", "Interest " + percent(r.interest) + " · Gap " + percent(r.gap));
  }
}

function drawContinuity(frame) {
  const turns = run.turns.slice(0, frame.turns);
  const checks = turns.filter(t => t.question !== "greeting");
  $("checks").textContent = checks.filter(t => t.correct).length + " / " + checks.length + " checks passed";
  $("voice").textContent = "Offline faculty · " + frame.style + " · Scripted restarts " + frame.restores +
    " · Shared label " + (frame.shared || "none") +
    (base ? " · Restored from " + base.slot.toUpperCase() + " v" + base.version : "");
  const probes = clear("probes");
  if (!turns.length) add(probes, "p", "Ask a question to check what this faculty can recall.");
  for (const turn of turns.reverse()) {
    const entry = add(probes, "div", "", "entry");
    add(entry, "span", stamp(turn.at) + " · " + turn.style +
      (turn.question === "greeting" ? "" : turn.correct ? " · Pass" : " · Fail"), "stamp");
    add(entry, "strong", turn.message);
    add(entry, "p", turn.reply, "answer");
  }
  const panel = clear("visit"), visit = frame.visit;
  if (visit.status) {
    add(panel, "div", "Observatory visit · " + visit.status);
    add(panel, "p", stamp(visit.start) + " to " + stamp(visit.end));
    if (frame.anticipation) metrics(panel, frame.anticipation);
    if (visit.prediction_error !== undefined) add(panel, "p", "Prediction error " + visit.prediction_error.toFixed(2));
  } else add(panel, "p", "Schedule one visit, then advance to its two-hour observation window.");
  metrics(clear("signals"), frame.signals);
}

function drawGoals(frame) {
  $("winner").textContent = goal(frame.selected);
  $("compare").textContent = "Reflection off · " + goal(frame.control);
  const samples = run.frames.slice(1, cursor + 1);
  const different = samples.filter(f => f.selected !== f.control).length;
  $("stats").textContent = "Top choice differed at " + different + " of " + cursor +
    " steps with the same experiences and clock.";
  $("gates").textContent = frame.stopped ? "Activity stopped" :
    frame.reflections + " private updates · " + frame.episodes + " encounters";
  const scores = clear("scores");
  for (const row of frame.goals) {
    const item = add(scores, "details", "", "goal");
    add(item, "summary", goal(row.id) + " · " + row.score.toFixed(3) + (row.eligible ? "" : " · Blocked"));
    metrics(item, row.terms);
  }
}

function controls(f) {
  const past = cursor < run.frames.length - 1;
  const locked = past || cursor >= 120;
  const blocked = locked || f.stopped;
  $("back").disabled = cursor <= firstStep();
  $("next").disabled = $("end").disabled = !past;
  $("play").disabled = run.frames.length < firstStep() + 2;
  for (const id of ["back", "play", "next", "end", "branch"]) {
    $(id).hidden = !!f.meeting && run.frames.length === 2;
  }
  $("branch").disabled = !past;
  $("pause-meeting").hidden = !f.meeting;
  $("pause-meeting").disabled = $("stop").disabled = locked;
  $("pause-meeting").textContent = $("stop").textContent = f.stopped ? "Resume activity" : "Stop activity";
  $("editing").textContent = past ? "Viewing history. Branch here to try a different future, or go to End." :
    locked ? "Step limit reached. Start a new run or branch from an earlier step." :
    f.stopped ? "Time can pass. Private reflection and conversation are paused." :
    f.meeting ? "Time changes curiosity and affect. Only a workshop turn can trigger a decision or resolve a check." :
    run.scenario.reflection ? "Experiences update evidence immediately. Lumen can reflect at noon and midnight." :
    "Private reflection is off. Experiences can still change evidence, affect and anticipation.";
  const topic = $("topic").value, t = f.topics[topic];
  $("observe").disabled = blocked || ($("signal").value === "repeat" && !t.mass);
  $("withdraw").disabled = blocked || !f.shared;
  $("share").disabled = blocked || t.status !== "open" || f.shared === catalog.topics[topic][0];
  $("ask").disabled = $("swap").disabled = blocked;
  $("book").disabled = blocked || !!f.visit.status || f.time / 3600 + 50 >= 720;
  for (const b of document.querySelectorAll("[data-hour]")) {
    b.disabled = locked || f.time / 3600 + Number(b.dataset.hour) >= 720;
  }
  for (const b of document.querySelectorAll("[data-outcome]")) {
    b.disabled = blocked || f.visit.status !== "pending" ||
      (b.dataset.outcome !== "cancelled" && (f.time < f.visit.start || f.time > f.visit.end));
  }
}

function render() {
  const f = run.frames[cursor];
  document.querySelector("main").classList.toggle("workshop", !!f.meeting);
  $("room").hidden = !f.meeting;
  $("title").textContent = f.meeting ? "Lumen meets Rowan" : day(run.frames[run.frames.length - 1].time) === 7 ? "Lumen’s week" : "Lumen’s study";
  for (const b of $("moments").children) b.classList.toggle("current", Number(b.dataset.step) === cursor);
  $("description").textContent = "Synthetic study · " + run.scenario.temperament +
    " · Reflection " + (run.scenario.reflection ? "on" : "off");
  $("time").textContent = stamp(f.time);
  $("position").textContent = "Step " + cursor + " of " + (run.frames.length - 1);
  $("scrub").hidden = run.frames.length <= firstStep() + 1;
  $("scrub").min = firstStep();
  $("scrub").max = run.frames.length - 1;
  $("scrub").value = cursor;
  $("moment").textContent = f.label;
  [...$("events").children].forEach((b, i) => b.classList.toggle("current", i === run.frames.length - cursor - 1));
  controls(f);
  if (f.meeting) {
    renderMeeting(run, cursor, catalog, cursor !== run.frames.length - 1 || cursor >= 120);
    return;
  }
  chart();
  drawTopics(f);
  drawContinuity(f);
  drawGoals(f);
}

function pause() {
  clearInterval(timer);
  timer = null;
  $("play").textContent = "Play";
}

function seek(step) {
  if (!run || busy) return;
  pause();
  cursor = Math.max(firstStep(), step);
  render();
}

function canReplace() {
  return !edited || confirm("Replace your edits? Save a checkpoint first if you want to keep them.");
}

function drawSlots() {
  const list = clear("slot-list");
  for (const [slot, {version, time}] of Object.entries(catalog.slots)) {
    const row = add(list, "div", "", "slot");
    const label = "Slot " + slot.toUpperCase();
    add(row, "strong", label + " · " + (time === null ? "Empty" : stamp(time) + " · v" + version));
    const actions = add(row, "div", "", "actions");
    for (const [op, title] of [["save", "Save here"], ["load", "Restore"], ["delete", "Delete"]]) {
      const b = add(actions, "button", title);
      b.disabled = op !== "save" && time === null;
      b.onclick = () => change(async () => {
        if (op === "load") {
          if (!canReplace()) return;
          const saved = await api({op, slot});
          accept(saved.run, {slot, version: saved.version});
          catalog.slots[slot] = {version: saved.version, time: run.frames[cursor].time};
          notice(label + " restored. New steps will continue from this snapshot.");
        } else {
          if (time !== null && !confirm((op === "save" ? "Overwrite " : "Delete ") + label + "?")) return;
          const payload = {op, slot, version};
          if (op === "save") payload.scenario = prefix();
          catalog.slots[slot] = await api(payload);
          if (base && base.slot === slot) base = null;
          if (op === "save" && cursor === run.frames.length - 1) edited = false;
          notice(label + (op === "save" ? " saved through step " + cursor + "." : " deleted."));
        }
        drawSlots();
      });
    }
  }
}

$("storage").onclick = () => change(async () => {
  if ($("slots").hidden) {
    catalog = await api();
    drawSlots();
  }
  $("slots").hidden = !$("slots").hidden;
});
$("preset").onchange = () => {
  $("temperament").value = ["meeting", "example"].includes($("preset").value) ? "exploratory" : "balanced";
};
$("setup").onsubmit = e => {
  e.preventDefault();
  change(async () => {
    if (!canReplace()) return;
    const preset = $("preset").value;
    const week = ["meeting", "example"].includes(preset) ? catalog[preset] : catalog.weeks[preset];
    const scenario = {version: 1, events: week ? week.events : [],
      reflection: $("reflection").value === "on", temperament: $("temperament").value};
    accept(await api({op: "run", scenario, base: null}));
  });
};
$("back").onclick = () => seek(cursor - 1);
$("next").onclick = () => seek(cursor + 1);
$("end").onclick = () => seek(run.frames.length - 1);
$("scrub").oninput = e => seek(Number(e.target.value));
$("play").onclick = () => {
  if (busy) return;
  if (timer) return pause();
  const last = run.frames.length - 1;
  if (cursor === last) seek(firstStep());
  $("play").textContent = "Pause";
  timer = setInterval(() => {
    cursor++;
    render();
    if (cursor === last) pause();
  }, 850);
};
$("branch").onclick = () => change(async () => {
  if (edited && !confirm("Discard later edits from this run? Saved checkpoints will be unchanged.")) return;
  accept(await api({op: "run", scenario: prefix(), base: null}), null, true);
  notice("Branched at step " + cursor + ". Use the experiment controls to change what happens next.");
});
$("pause-meeting").onclick = $("stop").onclick = () => append({kind: run.frames[cursor].stopped ? "resume" : "stop"});
$("signal").onchange = $("topic").onchange = () => controls(run.frames[cursor]);
$("observe").onclick = () => append({kind: "encounter", topic: $("topic").value, signal: $("signal").value});
$("share").onclick = () => append({kind: "share", topic: $("topic").value});
$("withdraw").onclick = () => append({kind: "share", topic: null});
$("swap").onclick = () => append({kind: "swap"});
$("ask").onclick = () => append({kind: "probe", question: $("question").value});
$("book").onclick = () => append({kind: "book", hours: 48});
for (const b of document.querySelectorAll("[data-hour]")) {
  b.onclick = () => append({kind: "advance", hours: Number(b.dataset.hour)});
}
for (const b of document.querySelectorAll("[data-outcome]")) {
  b.onclick = () => append({kind: "outcome", outcome: b.dataset.outcome});
}
$("export").onclick = () => {
  const blob = new Blob([JSON.stringify(run.scenario, null, 2)], {type: "application/json"});
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "lumen-study.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
$("import").onclick = () => $("file").click();
$("file").onchange = () => change(async () => {
  const file = $("file").files[0];
  $("file").value = "";
  if (!file || !canReplace()) return;
  if (file.size > 256000) throw new Error("Study file exceeds 256 KB.");
  const scenario = JSON.parse(await file.text());
  accept(await api({op: "run", scenario, base: null}));
  notice("Replayed the imported input journal.");
});
window.addEventListener("resize", chart);

change(async () => {
  catalog = await api();
  for (const [key, [name]] of Object.entries(catalog.topics)) {
    add($("topic"), "option", name).value = key;
  }
  setupMeeting();
  const scenario = location.hash === "#meeting" ? catalog.meeting : catalog.weeks.sky;
  accept(await api({op: "run", scenario, base: null}));
});
