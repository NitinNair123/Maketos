import { test } from "node:test";
import assert from "node:assert/strict";
import { LiveReplyGuard } from "../src/lib/live-reply.ts";

function result(text, reply = "इतने में रोज़ का सपोर्ट मिलेगा क्या?", checked = true) {
  const g = new LiveReplyGuard();
  g.begin();
  g.committed("trainee", text, false);
  const skip = (event_type, data={}) => g.skip({event_type,...data});
  assert.equal(skip("output.audio.start"), false);
  if (checked) assert.equal(skip("function_call",{name:"check_buyer_deal_state"}),false);
  assert.equal(skip("output.audio.append"),false);
  assert.equal(skip("output.audio.stop"),false);
  g.committed("customer", reply, false);
  return { g, skip };
}

test("a delayed opinion check cannot generate a second spoken or saved price reaction", () => {
  for (const quote of ["पूरे साल की फीस 25 हजार रुपए है। क्या आपके लिए यह ठीक रहेगा?", "Fees 25000 hai, budget mein fit hota hai?"]) {
    const {g,skip}=result(quote);
    assert.ok(skip("output.audio.start"));
    assert.ok(skip("output.audio.append"));
    assert.ok(skip("output.transcript.start",{source:"model",transcript_id:"two"}));
    assert.ok(skip("output.transcript.delta",{transcript_id:"two"}));
    assert.equal(skip("output.transcript.start",{source:"user",transcript_id:"next"}),false);
    g.begin();
    assert.ok(skip("output.transcript.stop",{transcript_id:"two"}));
    assert.equal(skip("output.audio.start"),false);
  }
});

test("keep actual negotiation, uncompleted answers and speech without a tool result", () => {
  for(const t of ["Is the price okay? Please pay now.", "फ़ीस ठीक है? छूट दूँ?","How about a discount?", "Can you buy now?"]){
    assert.equal(result(t).skip("output.audio.start"),false);
  }
  assert.equal(result("Does the price fit your budget?", "Ek second…").skip("output.audio.start"),false);
  assert.equal(result("Is the fee in your budget?",undefined,false).skip("output.audio.start"),false);
});
