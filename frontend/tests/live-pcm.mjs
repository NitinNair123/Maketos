import { test } from "node:test";
import assert from "node:assert/strict";
import { LiveEndpoint, LivePlayback } from "../src/lib/live-pcm.ts";
import { waitingForClock } from "../src/lib/duplex.ts";

function session() {
  const events = [];
  const stream = new LiveEndpoint(16000, () => events.push("start"),
    frame => events.push(frame[0] ? "speech" : "quiet"), () => events.push("end"));
  const feed = (ms, volume = 0, playing = false) => {
    for (let i = 0; i < ms; i += 20) stream.push(new Float32Array(320).fill(volume), playing);
  };
  return { events, feed, stream };
}

test("a date and its clock stay together across a short pause", () => {
  for (const x of ["can I call you tomorrow evening?", "कैन आई कॉल यू बैक टुमा", "मैं आपको कल शाम"]) {
    assert.ok(waitingForClock(x));
  }
  for (const x of ["can I call you tomorrow evening at 5", "कैन आई कॉल यू बैक टुमारो इवनिंग पाँच बजे", "कल"]) {
    assert.equal(waitingForClock(x),false);
  }
});

test("no idle audio, bounded pre-roll, a pause after hello, then one end signal", () => {
  const {feed, events} = session();
  feed(60000);
  assert.deepEqual(events, []);
  feed(100, .1);
  assert.equal(events[0],"start");
  assert.ok(events.length < 26);
  assert.equal(events.filter(x => x === "speech").length, 5);
  feed(390);
  feed(1500, .08);
  feed(280);
  assert.ok(!events.includes("end"));
  feed(500);
  assert.deepEqual(events.filter(x=>/^(start|end)$/.test(x)),["start","end"]);
  const count = events.length;
  feed(1000);
  assert.equal(events.length,count);
});

test("ignore blips, yield on sustained interruption, discard frames on mute", () => {
  const {feed, events, stream} = session();
  feed(120,.1,true);
  feed(300,0,true);
  assert.deepEqual(events,[]);
  feed(180,.1,true);
  assert.equal(stream.active,true);
  stream.reset();
  events.length = 0;
  feed(200);
  feed(80,.08);
  assert.equal(events.filter(x => x === "speech").length,4);
});

test("manual playback keeps the onset, preserves internal silence and cancels the entire queue", () => {
  const sources=[], changes=[];
  const ctx={
    currentTime:1,state:"running",
    createBuffer:(_,n,hz)=>({duration:n/hz,getChannelData:()=>new Float32Array(n)}),
    createBufferSource:()=>{
      const s={connect(){},disconnect(){},start(t){s.started=t},stop(){s.stopped=true}};
      sources.push(s);return s;
    }
  };
  const player=new LivePlayback(ctx, active=>changes.push(active));
  const block=x=>Buffer.from(new Int16Array(2400).fill(x).buffer).toString('base64');
  player.begin();
  player.append(block(0));
  assert.equal(sources.length,0);
  player.append(block(600));
  player.append(block(0));
  assert.ok(sources[0].buffer.duration>.1);
  assert.equal(sources[1].started,sources[0].started+sources[0].buffer.duration);
  player.interrupt();
  assert.ok(sources.every(s=>s.stopped));
  assert.deepEqual(changes,[true,false]);
});


test("a long fluent phrase can finish faster than fragmented speech", () => {
  const a = session();
  a.feed(2800,.06);
  a.feed(220);
  assert.equal(a.events.at(-1),"end");
  const b = session();
  b.feed(2100,.06);
  b.feed(270);
  b.feed(520,.06);
  b.feed(220);
  assert.ok(b.stream.active);
  b.feed(140);
  assert.equal(b.events.at(-1),"end");
});

test("quiet words can continue a thought but cannot take the floor on their own", () => {
  const { feed, stream, events } = session();
  feed(2500);
  feed(300, .004);
  assert.equal(stream.active, false);
  feed(2600, .08);
  feed(140);
  feed(160, .004);
  feed(140);
  assert.equal(stream.active, true);
  feed(130);
  assert.deepEqual(events.filter(x=>/^(start|end)$/.test(x)),["start","end"]);
});

test("a fluent second clause can yield promptly after a language switch", () => {
  const {feed, events} = session();
  feed(1900, .08);
  feed(260);
  assert.ok(!events.includes("end"));
  feed(1300, .09);
  feed(40, .025);
  feed(40, .005);
  feed(120);
  assert.equal(events.filter(x => x === "end").length, 1);
});

test("a bare time fragment after hesitation cannot use the quick release", () => {
  const {feed, stream} = session();
  feed(2000, .09);
  feed(280);
  feed(300, .03);
  feed(40, .006);
  feed(260);
  assert.ok(stream.active);
  feed(600, .08);
  feed(400);
  assert.equal(stream.active, false);
});

test("a short listening gap after an emphatic phrase does not swallow its ending", () => {
  const {feed, events} = session();
  feed(2500, .08);
  feed(20, .02);
  feed(80);
  feed(240, .004);
  feed(400);
  assert.deepEqual(events.filter(x=>/^(start|end)$/.test(x)), ["start", "end"]);
});

test("an elevated room noise floor disables the fast path", () => {
  const {feed, stream} = session();
  feed(4000, .009);
  feed(2900, .1);
  feed(20, .025);
  feed(140, .009);
  assert.ok(stream.active);
  feed(160, .009);
  assert.equal(stream.active, false);
});

test("a short fluent phrase can end on a fading consonant at desktop capture rates", () => {
  for (const rate of [16000, 44100, 48000]) {
    const endpoints = [];
    const stream = new LiveEndpoint(rate, () => {}, () => {}, () => endpoints.push("end"));
    const frame = (amplitude, hz) => stream.push(
      Float32Array.from({length: Math.round(rate / 50)}, (_, i) => amplitude*Math.sin(2*Math.PI*hz*i/rate)), false
    );
    for (let i=0;i<95;i++) frame(.12, 160);
    for (const v of [.10,.045,.009]) frame(v, 2900);
    for (let i=0;i<4;i++) frame(0, 0);
    assert.equal(endpoints.length, 0);
    frame(0, 0);
    assert.equal(endpoints.length, 1);
  }
});

test("a breath between clauses or a resumed vowel keeps the conservative window", () => {
  for (const gap of [true, false]) {
    const {feed, stream, events} = session();
    feed(1000, .09);
    if (gap) feed(180);
    feed(740, .08);
    for (const v of [.06, .03, .009]) {
      stream.push(Float32Array.from({length:320}, (_,i) => v*Math.sin(i)), false);
    }
    if (!gap) feed(100, .08);
    feed(240);
    assert.ok(stream.active);
    feed(100);
    assert.equal(events.filter(x=>x==="end").length,1);
  }
});
