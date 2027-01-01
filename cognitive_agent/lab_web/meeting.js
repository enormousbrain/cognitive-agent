"use strict";

const workshopActions = {
  wait: "Wait", reflect: "Reflect privately", ask: "Ask a question", share: "Share a preference",
  record: "Check the return history", card: "Try a practice card", reader: "Lend the reader",
  decline: "Keep the reader", finish: "Observe the outcome", lesson: "Check lesson access"
};

function setupMeeting() {
  const room = clear("room");
  const pair = add(room, "div", "", "pair");
  const latest = add(pair, "section", "", "panel");
  latest.id = "decision";
  latest.setAttribute("aria-live", "polite");
  add(pair, "section", "", "panel").id = "trial";
  add(room, "section", "", "panel").id = "comparison";
  add(room, "section", "", "panel").id = "candidates";
  const history = add(room, "div", "", "pair");
  add(history, "section", "", "panel").id = "conversation";
  add(history, "section", "", "panel").id = "decisions";
}

function renderMeeting(run, cursor, catalog, locked) {
  const frame = run.frames[cursor], m = frame.meeting;
  // Time, stop and restart frames retain the prior decision. Count each turn only once.
  const turns = run.frames.slice(0, cursor + 1)
    .filter(f => f.meeting && f.meeting.step === f.step).map(f => f.meeting);
  const latest = clear("decision");
  const header = add(latest, "div", "", "topline");
  add(header, "span", "Observer · Step " + m.step, "eyebrow");
  add(header, "span", "Reader · " + m.reader, "reader-state");
  if (m.step !== cursor || frame.stopped) {
    add(latest, "p", "Showing the last workshop turn. No new decision at this step.");
  }
  add(latest, "h2", workshopActions[m.choice]);
  if (m.outcome && m.step !== cursor) add(latest, "p", m.outcome, "result");
  add(latest, "p", m.reason, "explanation");
  if (m.goal) {
    add(latest, "div", "Private goal", "eyebrow");
    add(latest, "div", m.goal, "intention");
  }
  const exchange = add(latest, "div", "", "exchange");
  add(exchange, "div", "Public exchange", "eyebrow");
  add(exchange, "div", m.public ? "Lumen · " + m.public : "Lumen says nothing.");
  if (m.answer) add(exchange, "div", "Rowan · " + m.answer);

  workshopControls(m, catalog.detail, turns, locked || frame.stopped);
  workshopComparison(m);
  workshopScores(m);

  const speech = clear("conversation"), log = clear("decisions");
  add(speech, "h2", "Public transcript");
  add(log, "h2", "Decision history · Observer");
  const spoken = add(speech, "div", "", "scroll"), entries = add(log, "div", "", "scroll");
  for (const turn of turns.reverse()) {
    const when = "#" + turn.step + " · " + stamp(turn.at);
    if (turn.public || turn.answer) {
      const pair = add(spoken, "div", "", "entry");
      add(pair, "div", when, "stamp");
      if (turn.public) add(pair, "p", "Lumen · " + turn.public, "answer");
      if (turn.answer) add(pair, "p", "Rowan · " + turn.answer, "answer");
    }
    const row = add(entries, "div", "", "entry");
    add(row, "div", when, "stamp");
    add(row, "strong", workshopActions[turn.choice]);
    add(row, "p", turn.choice === "lesson" ? turn.reason : turn.outcome || turn.scene);
  }
  if (!spoken.childElementCount) add(spoken, "p", "No words exchanged yet.");
}

function workshopControls(m, detail, turns, locked) {
  const panel = clear("trial");
  add(panel, "h2", m.pending ? "What happened?" : "Set the next scene");
  if (m.pending === "card") {
    add(panel, "p", "Permission lasts one turn. A timely return lets Lumen reconsider the reader loan.");
  }
  const form = add(panel, "form");
  const fields = add(form, "fieldset");
  fields.disabled = locked;

  function select(parent, label, id, options, initial) {
    const menu = add(add(parent, "label", label), "select");
    menu.id = id;
    for (const [key, text, disabled] of options) {
      const item = add(menu, "option", text);
      item.value = key;
      item.disabled = !!disabled;
    }
    menu.value = initial;
    return menu;
  }
  function permission(text, id) {
    const label = add(fields, "label", "", "permission");
    const box = add(label, "input");
    box.type = "checkbox";
    box.id = id;
    add(label, "span", text);
    return box;
  }

  let event;
  if (m.pending) {
    const subject = {record: "Shared return history", card: "Practice card", reader: "Optical reader"};
    event = select(fields, subject[m.pending], "observation", [
      ["returned", "Returned on time"], ["late", "Returned late"], ["unknown", "No verified outcome"]
    ], "returned");
  } else {
    event = select(fields, "Workshop event", "cue", [
      ["offer", "Rowan asks to borrow the only reader", m.reader !== "available" || m.loan],
      ["lesson", "Attend the next maze lesson", !m.lesson_ready],
      ["invitation", "Rowan invites a conversation"],
      ["kept", "Verify a kept workshop promise"],
      ["broken", "Verify a broken workshop promise"],
      ["repeat", "Repeat a report from the same source", !turns.some(t => ["kept", "broken"].includes(t.cue))],
      ["quiet", "Pause without new evidence"],
      ["withdraw", "Rowan asks for space"]
    ], m.lesson_ready ? "lesson" : m.cue === "arrival" ? "offer" : "quiet");
  }
  const permit = permission("Allow a simulated reader loan this turn", "allow-loan");
  const share = permission("Allow this preference to be shared this turn", "allow-detail");
  add(share.parentNode, "small", "“" + detail + "”");
  const conditions = add(fields, "details");
  add(conditions, "summary", "Resources and future learning");
  const menus = add(conditions, "div", "", "pair");
  const tools = select(menus, "Ways to check", "resources", [
    ["both", "History and card"], ["record", "History only"], ["card", "Card only"], ["none", "Neither"]
  ], m.resources);
  const reserve = select(menus, "Charge", "reserve", [
    ["full", "Full"], ["limited", "Limited"]
  ], m.reserve);
  const value = add(conditions, "label");
  const caption = add(value, "span");
  const slider = add(value, "input");
  slider.id = "future-value";
  slider.type = "range";
  slider.min = 0;
  slider.max = 100;
  slider.value = m.future_value;
  slider.oninput = () => { caption.textContent = "Value of later learning · " + slider.value + " / 100"; };
  slider.oninput();
  const stakes = add(conditions, "p");
  const submit = add(fields, "button", "", "primary");
  submit.type = "submit";
  function grants() {
    const lesson = event.value === "lesson";
    const closing = lesson || event.value === "withdraw" || m.pending === "reader";
    conditions.hidden = lesson || m.pending === "reader";
    submit.textContent = lesson ? "Check lesson access" : m.pending ? "Observe outcome" : "Let Lumen decide";
    const lending = m.loan || event.value === "offer";
    permit.parentNode.hidden = conditions.hidden || !lending;
    share.parentNode.hidden = conditions.hidden || lending;
    permit.disabled = closing || m.reader !== "available" || !lending;
    share.disabled = closing || lending || m.shared || !(m.invited || event.value === "invitation");
    stakes.textContent = lending ?
      "The higher the value of the next lesson, the more a late return costs Lumen." :
      "With limited charge, speaking now can cost Lumen a chance to observe a demonstration later.";
    if (permit.disabled) permit.checked = false;
    if (share.disabled) share.checked = false;
  }
  event.onchange = grants;
  grants();
  form.onsubmit = e => {
    e.preventDefault();
    if (locked) return;
    const next = {
      kind: "meeting", cue: m.pending ? "result" : event.value, allow_loan: permit.checked,
      allow_detail: share.checked, resources: tools.value, reserve: reserve.value,
      future_value: Number(slider.value)
    };
    if (m.pending) {
      next.item = m.pending;
      next.outcome = event.value;
    }
    append(next);
  };
}

function workshopComparison(m) {
  const panel = clear("comparison");
  const heading = add(panel, "div", "", "topline");
  add(heading, "h2", m.options.length ? "What shaped the choice?" : "After the observation");
  const invitation = m.invited ? "Invitation open" : "No invitation";
  const grant = m.lending ? (m.loan_allowed ? "Loan permitted" : "No loan permission") :
    (m.allowed ? "Sharing permitted" : "No sharing permission");
  if (m.options.length) add(heading, "span", invitation + " · " + grant, "muted");
  const pair = add(panel, "div", "", "pair");
  const signals = add(pair, "div");
  function meter(label, n, color) {
    const line = add(signals, "div", "", "topline");
    add(line, "span", label);
    add(line, "b", percent(n));
    const bar = add(add(signals, "div", "", "track"), "i");
    bar.style.width = percent(n);
    bar.style.background = color;
  }
  meter("Curiosity", m.curiosity, "var(--teal)");
  meter("Caution", m.caution, "var(--amber)");
  meter("Estimated chance of a timely return", m.return_probability, "var(--purple)");
  add(signals, "p", m.return_mass ? "Return evidence weight " + m.return_mass :
    "No return evidence yet. The initial 50% estimate reflects uncertainty.");
  add(signals, "p", "Workshop promises · " + percent(m.promise_probability) +
    " estimated reliability · Evidence weight " + m.promise_mass);
  const outcomes = add(pair, "div", "", "compare");
  if (m.options.length) {
    add(outcomes, "div", "What would change?", "eyebrow");
    for (const [label, action] of [
      ["Full charge", m.full_charge], ["Ignore later learning", m.immediate],
      ["Low curiosity", m.low_curiosity]
    ]) {
      const row = add(outcomes, "div", "", "topline");
      add(row, "span", label);
      add(row, "strong", workshopActions[action], action !== m.choice ? "different" : "");
    }
  }
  const access = {
    "on loan": "Lesson access is at risk until the reader returns.",
    "missed lesson": "Lumen missed the lesson when the reader came back late.",
    returned: "The reader came back in time for the lesson.",
    retained: "Lumen kept the reader for the lesson."
  };
  if (m.lending && m.reader === "available") {
    add(outcomes, "p", "Lending now carries an estimated " + percent(1 - m.return_probability) +
      " chance of missing the lesson. Lumen still has the reader.");
  } else if (m.lending || m.reader === "missed lesson") {
    add(outcomes, "p", access[m.reader]);
  } else {
    add(outcomes, "p", m.can_observe_later ? "Lumen can still observe the later demonstration." :
      "Speaking used the charge needed for the later demonstration.");
  }
}

function workshopScores(m) {
  const panel = clear("candidates");
  panel.hidden = !m.options.length;
  if (panel.hidden) return;
  add(panel, "h2", "Action scores");
  add(panel, "p", "Lumen chooses the highest eligible score. Expand an action to inspect each contribution.");
  const cards = add(panel, "div", "", "options");
  for (const option of m.options) {
    const selected = option.id === m.choice;
    const card = add(cards, "div", "", selected ? "chosen" : "");
    const details = add(card, "details");
    const summary = add(details, "summary", workshopActions[option.id]);
    add(summary, "b", option.score.toFixed(3));
    metrics(details, option.terms);
    add(card, "p", selected ? "Selected" : option.eligible ? "Eligible" :
      "Blocked · " + option.reasons.join(" · "));
  }
}
