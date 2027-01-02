// The host replays synthetic encounters and makes every retention and return
// decision. Browsing the four snapshots never adds evidence or sends a turn.
const $ = id => document.getElementById(id);
const pct = value => Math.round(value * 100) + "%";
const quote = text => "“" + text + "”";
const days = n => n + (n === 1 ? " day" : " days");

function add(parent, tag, text, style) {
  const node = document.createElement(tag);
  if (style) node.className = style;
  if (text) node.textContent = text;
  parent.append(node);
  return node;
}

export function initiative(decision) {
  if (decision.action === "speak" && decision.question)
    return {label:"Would ask", line:quote(decision.question)};
  return {label:"Would stay quiet", line:decision.reason};
}

export function sharedMemories(entity, step) {
  const sources = new Set(entity.choices.filter(choice => choice.kept).map(choice => choice.source));
  return entity.stages[step].memories.filter(memory => sources.has(memory.source));
}

function terms(parent, weights) {
  const list = Object.entries(weights).filter(([, value]) => value !== 0)
    .map(([key, value]) => key + " " + (value > 0 ? "+" : "") + value.toFixed(3));
  if (list.length) add(parent, "p", list.join(" · "), "s-terms");
}

function metrics(box, entry) {
  const row = add(box, "div", "", "s-metrics");
  for (const [name, n] of [["Importance", entry.importance], ["Strength now", entry.strength],
                           ["Confidence", entry.confidence]]) {
    const cell = add(row, "div");
    add(cell, "span", name);
    add(cell, "strong", pct(n));
    const line = add(cell, "div", "", "track");
    add(line, "i").style.width = pct(n);
  }
}

function inspect(card, entity, step) {
  const state = entity.stages[step], panel = add(card, "details", "", "s-inspect");
  add(panel, "summary", "Inspect memory · " + state.memories.length + " retained");
  if (step === 3) {
    const d = entity.decision;
    add(panel, "strong", "Initiative");
    add(panel, "p", d.reason);
    if (d.score || d.delay) {
      add(panel, "p", "Score " + d.score.toFixed(3) + " · Threshold " + d.threshold.toFixed(3)
        + " · Delay " + d.delay + "s", "s-terms");
      terms(panel, d.terms);
      terms(panel, d.terms);
    }
    add(panel, "strong", "If asked to recall");
    add(panel, "p", entity.recall);
  }
  if (state.themes.length) {
    add(panel, "strong", "Recurring interests");
    for (const t of state.themes)
      add(panel, "p", t.topic + " · " + days(t.days) + " · Weight " + pct(t.weight));
  }
  for (const m of state.memories) {
    const block = add(panel, "div", "", "s-record");
    add(block, "strong", ["Exchange #" + m.source, m.kind, m.topic].filter(Boolean).join(" · "));
    add(block, "p", quote(m.text));
    add(block, "p", m.reason);
    terms(block, m.terms);
    metrics(block, m);
    add(block, "p", m.open ? "Eligible for a follow-up with permission." : "No proactive follow-up.");
  }
}

function past(card, entity) {
  const list = add(card, "ol", "", "s-past");
  for (const [index, line] of entity.history.entries()) {
    const item = add(list, "li");
    add(item, "span", "Day " + (index + 1), "tag");
    add(item, "p", quote(line));
  }
}

function choices(card, entity) {
  for (const choice of entity.choices) {
    const block = add(card, "div", "", "s-choice");
    block.dataset.kept = choice.kept;
    add(block, "span", [choice.kept ? "Kept" : "Passed over", choice.topic].filter(Boolean).join(" · "), "tag");
    add(block, "p", quote(choice.text), "s-line");
    add(block, "p", choice.reason);
    const info = add(block, "details");
    add(info, "summary", "Importance " + pct(choice.importance) + " · Exchange #" + choice.source);
    terms(info, choice.terms);
  }
  if (!entity.choices.length) add(card, "p", "No eligible detail in this exchange.");
}

function recent(card, state) {
  add(card, "span", "Recent conversation", "tag");
  const roll = add(card, "div", "", "s-roll");
  roll.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 40; i++) add(roll, "i", "", i >= 40 - state.count ? "s-visible" : "");
  add(card, "p", "Only the last " + state.count + " of 40 unrelated turns remain. The story has rolled off.");
}

function returnVisit(card, decision) {
  const {label, line} = initiative(decision);
  const exchange = add(card, "div", "", "s-proposal");
  add(exchange, "span", label, "tag");
  add(exchange, "p", line, "s-line");
}

export function lane(entity, step) {
  const card = document.createElement("article");
  const head = add(card, "div", "", "s-head");
  add(head, "h2", entity.name);
  add(head, "span", step === 3 ? entity.before + " → " + entity.after : entity.before);
  const body = add(card, "div", "", "s-body");
  if (step === 0) past(body, entity);
  else if (step === 1) choices(body, entity);
  else {
    if (step === 2) recent(body, entity.stages[step]);
    else returnVisit(body, entity.decision);
    const kept = sharedMemories(entity, step);
    if (!kept.length) add(body, "p", "No long-term memory of the shared story.");
    for (const memory of kept) {
      const box = add(body, "div", "", "s-survivor");
      add(box, "span", "Kept from the story · #" + memory.source, "tag");
      add(box, "p", quote(memory.text), "s-line");
      metrics(box, memory);
    }
  }
  inspect(card, entity, step);
  return card;
}

export function createStays() {
  const root = $("stays-lab"), result = $("stays-result"), status = $("stays-status");
  const tabs = [...$("stays-steps").children], retry = $("stays-retry");
  let data, request, step = 3;

  function show(next) {
    step = next;
    tabs.forEach((tab, i) => tab.setAttribute("aria-current", step === i ? "step" : "false"));
    status.textContent = [
      "Both start alike. These are the three conversations each has before the shared story.",
      "The same words reach both entities. Compare which details they choose to keep.",
      "Forty more exchanges fill the journal in ten minutes. What remains in long-term memory?",
      "After " + days(data.days) + " away, both switch models and resume on a phone. "
        + (data.quiet ? "You asked for quiet." : "You wait 20 seconds before speaking.")
    ][step];
    $("stays-source").textContent = step === 0 ? "Up next" : "Laptop · Shared story";
    $("stays-quote").textContent = quote(data.story);
    $("stays-pair").replaceChildren(...data.entities.map(entity => lane(entity, step)));
    result.hidden = false;
  }

  async function replay() {
    request?.abort();
    const active = request = new AbortController();
    result.hidden = retry.hidden = true;
    tabs.forEach(tab => { tab.disabled = true; });
    status.textContent = "Replaying both histories…";
    const settings = {op:"stays", paths:$("stays-paths").value, story:$("stays-story").value,
      days:Number($("stays-days").value), quiet:$("stays-quiet").checked};
    try {
      const response = await fetch("/api/lumen", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify(settings), signal:active.signal
      });
      if (!response.ok) throw Error("Trial unavailable");
      const next = await response.json();
      if (active !== request) return;
      data = next;
      show(step);
      tabs.forEach(tab => { tab.disabled = false; });
    } catch {
      if (active !== request) return;
      status.textContent = "Couldn’t run this experiment. Check the connection and try again.";
      retry.hidden = false;
    }
  }

  tabs.forEach((tab, i) => { tab.onclick = () => show(i); });
  retry.onclick = $("stays-paths").onchange = $("stays-story").onchange = replay;
  $("stays-days").onchange = $("stays-quiet").onchange = () => { step = 3; return replay(); };
  return {
    open() { root.hidden = false; return replay(); },
    hide() { root.hidden = true; request?.abort(); request = null; }
  };
}
