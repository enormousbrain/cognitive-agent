import {createAudition} from "./becoming-audio.mjs";

const $ = (selector, root = document) => root.querySelector(selector);
export const journeys = ["becoming", "together", "reverse"];
export const sentence = "I wonder what we could discover together.";
const day = frame => Math.floor(frame.at / 86400);
const percent = value => Math.round(value * 100) + "%";
const tag = (entity, frame) => `${entity.label} · Day ${day(frame)} · ${entity.self.voice.preset}`;

export function clip(frames, step, lane, script) {
  const frame = frames[step], e = frame.entities[lane];
  const portrait = script === "self" && e.capabilities.includes("investigate");
  return {...e.self.voice, label:tag(e, frame), step, lane,
    text:portrait ? e.self.portrait : sentence};
}

// Read recorded decisions in the same visit only. A host inspection can see
// earlier people, but an audition must never replay their private portraits.
export function tour(frames, cursor, script) {
  const {person_id, body_id} = frames[cursor].entities[0];
  const same = f => f.entities[0].person_id === person_id && f.entities[0].body_id === body_id;
  let start = cursor, end = cursor;
  while (start > 0 && same(frames[start-1])) start--;
  while (end + 1 < frames.length && same(frames[end+1])) end++;
  const sample = (i, lane) => clip(frames, i, lane, script);
  const clips = [sample(start, 0)];
  const first = sample(start, 1);
  if (first.preset !== clips[0].preset || first.rate !== clips[0].rate || first.text !== clips[0].text)
    clips.push(first);
  if (end === start) return clips;
  // Include a first trial, a reversal if one happened, and each adoption.
  const trials = new Set();
  let reversal = false;
  for (let i = start + 1; i < end; i++) {
    for (const [lane, e] of frames[i].entities.entries()) {
      const state = e.self;
      if (state.at !== frames[i].at || state.at === frames[i-1].entities[lane].self.at) continue;
      if (state.decision === "try" && !trials.has(lane)) trials.add(lane);
      else if (state.decision === "release" && !reversal) reversal = true;
      else if (state.decision !== "adopt") continue;
      if (clips.length < 6) clips.push(sample(i, lane));
    }
  }
  return [...clips, sample(end, 0), sample(end, 1)];
}

export function decisionLabel(e) {
  const s = e.self;
  if (!e.capabilities.includes("try-voice")) return "Device default";
  if (s.trial) return `Trial · ${s.count} of ${s.required}`;
  if (s.at === e.time && s.decision === "release") return "Trial ended";
  if (s.at === e.time && s.decision === "adopt") return "New preference";
  return s.at === null && s.preferred === "Velvet" ? "Starting voice" : "Preferred voice";
}

export function dailyGuide(frame, previous, event) {
  if (!previous || event[0] !== "day") return "";
  if (event[1] === "original" && event[2] === "original")
    return "Mira prefers their original voices. Will that change either choice?";
  const changes = [];
  frame.entities.forEach((e,i) => {
    const s = e.self, before = previous.entities[i].self;
    if (s.at === null || before.at === s.at) return;
    if (s.decision === "adopt") changes.push(`${e.label} adopts ${s.preferred} after ${s.required} trials.`);
    if (s.decision === "try" && s.count === 1) changes.push(`${e.label} tries ${s.trial}.${s.terms.conflict < 0 ? " Conflicting reports favor a slower pace." : ""}`);
    if (s.decision === "release") changes.push(`${e.label} goes back to ${s.preferred}.`);
    if (s.affinity && !before.affinity && s.decision === "keep")
      changes.push(`${e.label} keeps returning to ${s.affinity.toLowerCase()}.`);
  });
  if (changes.length) return changes.join(" ");
  if (event[1] === "interests" && event[2] === "interests")
    return "Both hear the same question. Listen to their self-portraits.";
  if (event[1] === event[2]) return "Same experience. Earlier observations still shape how each responds.";
  return "Follow their changing pace. Open Memory & identity to inspect the evidence.";
}

function detail(el, frames, step, lane) {
  el.replaceChildren();
  const entity = frames[step].entities[lane], s = entity.self;
  const add = (type, text) => {
    const node = document.createElement(type);
    node.textContent = text;
    el.append(node);
  };
  add("strong", "Self-perception");
  add("p", `I feel ${s.style}. ${s.aspiration}`);
  add("p", `Curiosity ${percent(s.signals.curiosity)} · Caution ${percent(s.signals.caution)} · Social confidence ${percent(s.confidence)}`);
  if (s.at !== null && Object.keys(s.terms).length) {
    add("strong", `Reflection · Day ${day(s)}`);
    add("p", `Expression shifted from ${percent(s.prior)} to ${percent(s.temperament)} toward a target of ${percent(s.target)}. Higher values favor a livelier delivery.`);
    const terms = Object.entries(s.terms).filter(([,v]) => Math.abs(v) >= .005);
    add("p", ["Baseline 50", ...terms.map(([k,v]) => k + " " + (v < 0 ? "−" : "+") + Math.round(Math.abs(v)*100))].join(" · "));
    add("p", s.retained ? "Retained a private memory about " + s.retained.toLowerCase() + "." : "Low salience. No lasting note from this encounter.");
  }
  add("strong", "Private themes · Last 14 days");
  if (!s.memories.length) add("p", "No lasting theme yet.");
  for (const m of s.memories) add("p", `${m.topic} · ${m.days} ${m.days === 1 ? "day" : "days"} · weight ${m.weight.toFixed(2)}`);
  add("strong", "Voice preference · " + s.preferred);
  add("p", (s.listener ? `The listener prefers ${s.listener}. ` : "") +
    "Predicted fit, including listener preference");
  add("p", Object.entries(s.scores).map(([name,score]) => name + " " + score.toFixed(2)).join(" · "));
  add("p", "A trial requires a gain of 0.065. Three wins on separate days set a new preference.");
  add("strong", "Identity history");
  let count = 0;
  for (let i = step; i >= 1; i--) {
    const entry = frames[i].entities[lane], past = entry.self;
    if (entry.person_id !== entity.person_id || past.at !== entry.time ||
        frames[i-1].entities[lane].self.at === past.at) continue;
    const before = frames[i-1].entities[lane];
    const change = {adopt:"Adopted " + past.preferred, release:"Returned to " + past.preferred,
      try:past.count === 1 ? "Tried " + past.trial : ""}[past.decision];
    if (change) { add("p", `Day ${day(past)} · ${change}`); count++; }
    if (before.person_id === entity.person_id && past.affinity && past.affinity !== before.self.affinity) {
      add("p", `Day ${day(past)} · Developed an interest in ${past.affinity.toLowerCase()}`);
      count++;
    }
  }
  if (!count) add("p", "No changes yet.");
}

function ribbon(frames, lane, step) {
  const root = document.createElement("div");
  root.className = "ribbon";
  const name = document.createElement("span");
  name.textContent = frames[0].entities[lane].label;
  root.append(name);
  const track = document.createElementNS("http://www.w3.org/2000/svg","svg");
  track.setAttribute("viewBox","0 0 750 24");
  track.setAttribute("preserveAspectRatio","none");
  const xy = i => [4 + 742 * i / Math.max(1, frames.length - 1), 12 - (frames[i].entities[lane].self.voice.rate - 1.30) * 34];
  function draw(type, attrs) {
    const node = document.createElementNS(track.namespaceURI, type);
    for (const [key,value] of Object.entries(attrs)) node.setAttribute(key, value);
    track.append(node);
  }
  const points = frames.map((f,i) => xy(i).join(","));
  draw("polyline",{points:points.join(" "),opacity:.33});
  draw("polyline",{points:points.slice(0, step+1).join(" ")});
  frames.forEach((f,i) => {
    const [x,y] = xy(i), e = f.entities[lane];
    if (i && e.self.at === f.at && e.self.decision === "adopt" && frames[i-1].entities[lane].self.at !== f.at)
      draw("circle",{cx:x,cy:y,r:2.8,fill:"currentColor"});
    if (i === step) draw("line",{x1:x,x2:x,y1:1,y2:23,stroke:"white"});
  });
  root.append(track);
  return root;
}

export function createGallery(cards, {pause, move}) {
  let frames, step, clips = [], loading = true, playing = false, busy = false;
  const buttons = [...document.querySelectorAll("[data-audio]")];
  const enable = () => {
    for (const button of buttons) button.disabled = busy || loading ||
      (button.id === "tour" && frames?.length < 2);
  };
  const state = ({phase, message, index}) => {
    playing = index !== undefined;
    loading = phase === "loading" && !playing;
    $("#silence").hidden = !playing;
    $("#audio-state").textContent = message;
    $("#audio-state").classList.toggle("error", phase === "error");
    const active = clips[index];
    if (phase === "playing" && active?.text === sentence)
      $("#audio-state").textContent += " · “" + sentence + "”";
    if (active && active.step !== step) move(active.step);
    cards.forEach(({card},i) => card.classList.toggle("audible", active?.lane === i));
    enable();
  };
  const audio = createAudition({onState:state});
  function play(sequence) {
    pause();
    clips = sequence;
    audio.play(clips);
  }
  const sample = i => clip(frames, step, i, $("#script").value);
  $("#tour").onclick = () => play(tour(frames, step, $("#script").value));
  $("#duet").onclick = () => play([sample(0),sample(1)]);
  $("#silence").onclick = $("#script").onchange = audio.stop;
  cards.forEach(({card},i) => {
    $(".listen", card).onclick = () => play([sample(i)]);
    $(".inner", card).ontoggle = ev => { if (ev.target.open) pause(); };
  });
  function preload() {
    fetch("/api/lumen").then(r => r.ok ? r.json() : {})
      .catch(() => ({})).then(meta => audio.init(meta));
  }
  window.addEventListener("pagehide", () => { audio.stop(); audio.dispose(); });
  window.addEventListener("pageshow", ev => { if (ev.persisted) preload(); });
  preload();

  function paint(all, cursor, active) {
    frames = all;
    step = cursor;
    $("#voices").hidden = !active;
    $(".twins").classList.toggle("evolving", active);
    cards.forEach(({card},i) => {
      $(".persona",card).hidden = !active;
      if (!active) return;
      const entity = frames[step].entities[i], s = entity.self;
      $(".choice",card).textContent = decisionLabel(entity);
      $(".preset",card).textContent = s.voice.preset;
      $(".pace",card).textContent = s.voice.rate.toFixed(2) + "×";
      $(".listen",card).setAttribute("aria-label", "Listen to " + entity.label);
      $(".portrait-text",card).textContent = "“" + s.portrait + "”";
      $(".aim",card).textContent = s.affinity ? s.style + " · " + s.affinity : s.style + " · Finding interests";
      detail($(".inner div",card), frames, step, i);
    });
    if (active) $(".ribbons").replaceChildren(...[0,1].map(i => ribbon(frames,i,step)));
    enable();
  }
  return {paint, stop:audio.stop, lock(value) { busy = value; enable(); }};
}
