import test from "node:test";
import assert from "node:assert/strict";
import {clip, dailyGuide, decisionLabel, sentence, tour} from "../cognitive_agent/lab_web/becoming.mjs";
import {validSavedRun} from "../cognitive_agent/lab_web/studio.mjs";

const frame = (day, change = {}, person = "mira", body = "lab") => ({
  at: day*86400,
  entities:["Lumen","Sol"].map((label,i) => ({
    label, person_id:person, body_id:body, time:day*86400,
    capabilities:body === "lab" ? ["investigate","try-voice"] : [],
    self:{at:day*86400, voice:{preset:"Velvet", rate:1.3, delivery:"neutral"},
      portrait:person + " private portrait", preferred:"Velvet", decision:"keep",
      terms:{conflict:0}, required:3, ...(i === 1 ? change : {})}
  }))
});
const trial = {decision:"try",trial:"Giant",count:1,voice:{preset:"Giant",rate:1.1,delivery:"neutral"}};

test("tour plays a shared baseline, trial, release, adoption and both final voices in order", () => {
  const list = [frame(0),frame(1,trial),frame(2,{decision:"release"}),frame(3,trial),
    frame(4,{...trial,count:2}),frame(5,{decision:"adopt",preferred:"Giant",voice:trial.voice}),
    frame(6,{preferred:"Giant",voice:trial.voice})];
  const baseline = JSON.stringify(list);
  const clips = tour(list,0,"line");
  assert.deepEqual(clips.map(c=>[c.step,c.lane]), [[0,0],[1,1],[2,1],[5,1],[6,0],[6,1]]);
  assert.ok(clips.every(c=>c.text === sentence));
  assert.equal(clips.at(-1).preset,"Giant");
  assert.equal(decisionLabel(list[1].entities[1]),"Trial · 1 of 3");
  assert.match(dailyGuide(list[5],list[4],["day","music","music"]), /Sol adopts Giant/);
  assert.equal(JSON.stringify(list),baseline);
});

test("portrait playback stays inside the current relationship and device", () => {
  const list = [frame(0),frame(1,trial),frame(2,{},"rowan"),frame(3,trial,"rowan"),
    frame(4,{},"rowan","speaker"),frame(5)];
  const clips = tour(list,3,"self");
  assert.ok(clips.length >= 2 && clips.every(c=>c.text === "rowan private portrait"));
  assert.equal(clip(list,4,0,"self").text,sentence);
  assert.equal(decisionLabel(list[4].entities[0]),"Device default");
  assert.ok(tour(list,5,"self").every(c=>c.step === 5));
});

test("custom days and explicit time share the 30-day budget", () => {
  const config = {limit:80,presets:{custom:[]}, experiences:{robot:"Robot",music:"Music"}};
  const valid = custom => validSavedRun({preset:"custom", step:1, custom}, config);
  const month = Array(30).fill(["day","robot","music"]);
  assert.ok(valid(month));
  assert.ok(!valid([["time",60], ...month]));
  assert.ok(!valid([...month,["pause",14]]));
  assert.ok(!valid([["day","music","unknown"]]));
});
