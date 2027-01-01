import { test } from "node:test";
import assert from "node:assert/strict";
import { LiveTranscript, TurnWriter } from "../src/lib/live-transcript.ts";
import { LiveFloor } from "../src/lib/live-floor.ts";
import { LiveReview } from "../src/lib/live-review.ts";
import { streamPause, takesFloor } from "../src/lib/duplex.ts";

function fixture() {
  const shown = [], turns = [];
  const stream = new LiveTranscript("session", (...args) => shown.push(args), t => turns.push(t));
  const event = (id, action, fields) => stream.accept({
    transcript_id: id, event_type: "output.transcript." + action, ...fields,
  });
  return {
    turns, shown, stream,
    start: (id, source) => event(id, "start", {source}),
    delta: (id, text, transcription_type = "final") => event(id, "delta", {text, transcription_type}),
    stop: id => event(id, "stop"),
  };
}

test("speech stays with its original speaker across revisions and overlapping stops", () => {
  const t = fixture();
  t.start("1", "user");
  t.delta("1", "Fifty", "interim");
  t.delta("1", "Fifteen", "interim");
  t.delta("1", "Fifteen");
  t.start("2", "model");
  t.delta("2", "ठीक है");
  t.stop("2");
  assert.equal(t.turns.length, 0);
  t.delta("1", " thousand.");
  t.stop("1");
  t.stop("1");
  t.stream.flush();
  assert.deepEqual(t.shown[1], ["trainee", "Fifteen"]);
  assert.deepEqual(t.turns, [
    {speaker:"trainee", event_id:"session:1", transcript:"Fifteen thousand.", interrupted:false},
    {speaker:"customer", event_id:"session:2", transcript:"ठीक है", interrupted:false},
  ]);
});

test("barge-in ends only the buyer and discards unheard speculation", () => {
  const t = fixture();
  t.start("b", "model");
  t.delta("b", "I");
  t.delta("b", " will pay", "interim");
  t.start("s", "user");
  t.stream.accept({event_type:"output.interrupted"});
  t.delta("b", " will pay");
  t.stop("b");
  t.delta("s", "Wait");
  t.stream.flush();
  assert.deepEqual(t.turns.map(t => [t.transcript,t.interrupted]), [["I",true],["Wait",false]]);
});

test("unknown speakers and empty drafts cannot manufacture a turn at hangup", () => {
  const t = fixture();
  t.delta("x","unattributed");
  t.start("a","user");
  t.delta("a","not final","interim");
  t.start("b","model");
  t.delta("b","But");
  t.stream.flush();
  assert.deepEqual(t.turns, [{speaker:"customer",event_id:"session:b",transcript:"But",interrupted:true}]);
});

test("write order survives an ambiguous failure and waits for the last turn", async () => {
  const queue = new TurnWriter(), writes = [];
  queue.enqueue(async () => {
    writes.push("rep");
    if (writes.length === 1) throw new TypeError("lost response");
  }, assert.fail);
  queue.enqueue(async () => writes.push("buyer"), assert.fail);
  assert.equal(await queue.drain(), true);
  assert.deepEqual(writes, ["rep","rep","buyer"]);
});

test("a permanent rejection stops later turns and surfaces a partial report", async () => {
  const q = new TurnWriter(), seen = [];
  q.enqueue(async () => {throw Error("closed");}, () => seen.push("failed"));
  q.enqueue(async () => seen.push("out of order"), assert.fail);
  assert.equal(await q.drain(), false);
  assert.deepEqual(seen, ["failed"]);
});

test("a Hindi or Hinglish correction leaves room to finish", () => {
  for (const text of ["मेरा मतलब…", "रुकिए", "fees kam hai lekin", "wait that's not it because", "नमस्ते मैं मीरा बोल रही हूँ"]) {
    assert.ok(streamPause(text, true) >= 850, text);
  }
  for (const text of ["abhi baat kar sakte hain", "कितने बजे", "नमस्ते, बात कर सकते हैं?"]) {
    assert.ok(streamPause(text, true) <= 250, text);
  }
  assert.equal(takesFloor("जी हाँ", "कल बात करें?"), false);
  assert.equal(takesFloor("सुनिए", "कल बात करें?"), true);
});


test("optional mic review captures only confirmed local turns and clears the buffer on mute", () => {
  const t = fixture(), saved = [];
  const review = t.stream.review = new LiveReview(10, frames => saved.push(frames.map(x => x[0])));
  const frame = n => review.push(new Float32Array([n, n, n]));
  t.start("a", "model");
  frame(1);
  t.delta("a", "Where?");
  t.stop("a");
  frame(2); frame(3);
  t.start("b", "user");
  frame(4);
  t.delta("b", "Here.");
  t.stop("b");
  t.start("c", "user");
  frame(5);
  review.setMuted(true);
  frame(6);
  t.delta("c","muted");
  t.stop("c");
  review.setMuted(false);
  t.start("d", "user");
  frame(7);
  t.delta("d","uncertain","interim");
  t.stream.flush();
  assert.deepEqual(saved, [[2, 3, 4]]);
});


test("local talk takes the A1 floor without waiting for the transcript", () => {
  const events = [];
  const floor = new LiveFloor(16000, held => events.push(held));
  const feed = (ms, v) => {
    for(let t=0;t<ms;t+=10) floor.push(new Float32Array(160).fill(v));
  };
  feed(100,.1); feed(400,.002);
  assert.deepEqual(events, []);
  feed(200,.12); feed(180,.001); feed(90,.13);
  assert.deepEqual(events, [true]);
  feed(320,.002);
  assert.deepEqual(events, [true,false]);
  feed(200,.09); floor.reset();
  assert.deepEqual(events, [true,false,true,false]);
});


test("spoken times survive split emphasis tags", () => {
  const f = fixture();
  f.start("t","model");
  f.delta("t","Kal <e");
  f.delta("t","m>paanch baje</em> call kijiye.</em>");
  f.stop("t");
  assert.equal(f.turns[0].transcript,"Kal paanch baje call kijiye.");
});
