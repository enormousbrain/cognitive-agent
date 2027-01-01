import test from "node:test";
import assert from "node:assert/strict";
import {contrast, describe, duration, fork, validSavedRun, widest} from "../cognitive_agent/lab_web/studio.mjs";

const a = {
  signals: {curiosity:.62}, interests:[{label:"Music",interest:.65}], confidence:.55,
  naming:{scope:"canonical", pending:null}, name:"Sol", person_id:"mira", experience:{event:"Restart"}
};
const b = {...a, signals:{curiosity:.52}, interests:[{label:"Robotics",interest:.81}]};

test("the largest difference compares the same topic, even when each has a different favorite", () => {
  const frame = {entities:[a,b]};
  assert.deepEqual(widest(frame), {metric:"Robotics", values:[0,.81], delta:.81});
  assert.deepEqual(contrast(frame, "Music").values, [.65,0]);
  assert.equal(widest({entities:[a,a]}).delta, 0);
  assert.equal(contrast(frame, "confidence").delta, 0);
});

test("a silent decision is never presented as an actual reply", () => {
  const decision = {action:"wait", reason:"More time.", candidate:"Never spoken"};
  assert.equal(describe({...a, experience:{decision}}), "Would wait · More time.");
  assert.equal(describe({...a, experience:{reply:"I was",cut:true}}), "“I was…”");
  assert.match(describe({...a, name:"Pip", naming:{scope:"relationship"}}), /Pip · with Mira only/);
});

test("branch from a past frame without mutating the original preset", () => {
  const before = [["restart"], ["time",60]];
  assert.deepEqual(fork(before, 1, ["pause",14]), [["restart"], ["pause",14]]);
  assert.deepEqual(before, [["restart"], ["time",60]]);
  assert.equal(duration(86414), "1d 14s");
  assert.equal(duration(0), "0s");
});

test("reloading a custom run accepts only known synthetic codes", () => {
  const config = {limit:80,presets:{custom:[]}, experiences:{offer:"Propose",idle:"Idle"}};
  const valid = custom => validSavedRun({preset:"custom", step:1, custom}, config);
  assert.equal(valid([["pair","offer","idle"],["person","rowan"],["body","lab"],["pause",14]]), true);
  for (const event of [["pair","private note","idle"],["pair","toString","idle"],["time","60"],
                       ["restart", "secret"],["person","other"],["body","other"],{},null]) {
    assert.equal(valid([event]), false);
  }
  assert.equal(valid(Array(11).fill(["time",259200])), false);
});
