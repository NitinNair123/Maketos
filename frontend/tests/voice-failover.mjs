import {test} from "node:test";
import assert from "node:assert/strict";
import {canFailOver, mayResumeMic} from "../src/lib/voice-failover.ts";
import {minimumQuiet} from "../src/lib/duplex.ts";

test("only provider or transport failure can switch the live call", () => {
  for (const status of [401, 403, 409, 422, 429]) assert.equal(canFailOver("bootstrap", "Practice limit", status), false);
  assert.equal(canFailOver("bootstrap", "Gemini Live session creation failed (HTTP 429)", 429), true);
  assert.equal(canFailOver("bootstrap", "Bad gateway", 502), true);
  assert.equal(canFailOver("transport", "Live audio disconnected"), true);
  assert.equal(canFailOver("bootstrap", "Signal timed out"), true);
  assert.equal(canFailOver("microphone", "Permission denied"), false);
  assert.equal(canFailOver("transcript", "The transcript stopped saving"), false);
});
test("automatic mic resume respects privacy and session state", () => {
  const active = {automatic:true,synced:true,sarvam:true,muted:false,hidden:false,cowork:false,ended:false};
  assert.ok(mayResumeMic(active));
  for(const k of Object.keys(active)) assert.equal(mayResumeMic({...active,[k]:!active[k]}),false,k);
});
test("fast endpoint needs a complete, uninterrupted question",()=>{
  for(const text of ["Kya abhi baat kar sakte hain?", "क्या अभी दो मिनट बात कर सकते हैं?", "JEE में आपको क्या चाहिए?"]){
    assert.ok(minimumQuiet(text,false,2500)<300);
    assert.ok(minimumQuiet(text,true,2500)>=380);
    assert.ok(minimumQuiet(text,false,600)>=380);
  }
  for (const text of ["Ek second, main clear kar doon", "हाँ, लेकिन", "फीस पच्चीस हज़ार?","Haan meri baat suno, classes?"]) {
    assert.ok(minimumQuiet(text,false,2500)>=380);
  }
});
