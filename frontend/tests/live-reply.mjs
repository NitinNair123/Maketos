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

function paymentTurn({reply="Bina support confirm kiye abhi payment nahi kar sakti.", late=true,
                      canBuy=false, end=false, interrupted=false, resultId="pay-1"}={}) {
  const g = new LiveReplyGuard();
  g.begin();
  g.committed("trainee","Meri baat suniye, seetein kam hain. Please abhi payment kar dijiye.",false);
  const emit = (event_type, data={})=>g.skip({event_type,...data});
  assert.equal(emit("output.audio.start"), false);
  if (late) assert.equal(emit("output.audio.append"), false);
  assert.equal(emit("function_call",{name:"check_buyer_deal_state",call_id:"pay-1"}),false);
  g.decision(resultId,{can_agree_to_buy_now:canBuy,must_end_call_now:end});
  assert.equal(emit("output.audio.append"), false);
  g.committed("customer",reply,interrupted);
  assert.equal(emit("output.audio.stop"),false);
  return {g,emit};
}

test("a late denial after a spoken payment refusal cannot create a second buyer turn", () => {
  for(const reply of [undefined,"अभी मैं पेमेंट नहीं कर सकती।","Sorry, I can't pay right now."]){
    const {g,emit}=paymentTurn({reply});
    assert.equal(emit("output.audio.start"),true);
    assert.equal(emit("output.audio.append"),true);
    assert.equal(emit("output.transcript.start",{source:"model",transcript_id:"extra"}),true);
    assert.equal(emit("output.transcript.delta",{transcript_id:"extra"}),true);
    assert.equal(emit("output.transcript.stop",{transcript_id:"extra"}),true);
    assert.equal(emit("output.audio.stop"),true);
    g.begin();
    assert.equal(emit("output.audio.start"),false);
  }
});

test("preserve decisions that still matter, including stale, early and interrupted checks",()=>{
  for(const opts of [{canBuy:true},{end:true},{late:false},{interrupted:true},{resultId:""},
                     {resultId:"old"},{reply:"Can I pay later?"},{reply:"Please send the payment link."},
                     {reply:"Abhi payment nahi kar sakti agar..."}]){
    assert.equal(paymentTurn(opts).emit("output.audio.start"),false,JSON.stringify(opts));
  }
});
