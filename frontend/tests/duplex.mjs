import { test } from "node:test";
import assert from "node:assert/strict";
import { Duplex, takesFloor, streamPause } from "../src/lib/duplex.ts";

function fixture(words, options = {}) {
  const events = [];
  const engine = new Duplex(16000, {
    playback: () => "The minimum is thirty seats",
    duck: active => events.push(active ? "duck" : "restore"),
    interrupt: () => events.push("cut"),
    recognize: async () => words.shift(),
    pause: () => 900,
    cutIn: () => false,
    send: (text, interrupted, cut, audio) => {
      assert.ok(audio.length && audio[0] instanceof Float32Array);
      events.push([text, interrupted, cut]);
    },
    status: () => {},
    error: () => events.push("error"),
    ...options,
  });
  async function feed(ms, level = 0) {
    for (let i = 0; i < ms; i += 20) {
      engine.push(new Float32Array(320).fill(level));
      await Promise.resolve();
    }
  }
  return { engine, events, feed };
}

test("acknowledgments, echo and non-overlapping answers", () => {
  for (const s of ["mm-hmm", "जी हाँ", "okay!", "சரி", "the minimum is thirty seats"]) {
    assert.equal(takesFloor(s, "The minimum is thirty seats."), false);
    assert.equal(takesFloor(s, null), true);
  }
  assert.ok(takesFloor("Okay, wait!", "How much?"));
});

test("ignore transient noise, resume after acknowledgment, interrupt once with final transcript", async () => {
  const { feed, events } = fixture(["mm-hmm", "wait", "wait a minute"]);
  await feed(80, .1);
  await feed(500);
  assert.deepEqual(events, []);
  await feed(320, .1);
  await feed(1200);
  assert.deepEqual(events, ["duck", "restore"]);
  await feed(1200, .1);
  await feed(1200);
  assert.deepEqual(events.slice(2), ["duck", "cut", "restore", ["wait a minute", true, false]]);
});

test("continuation replaces partial recognition without a duplicate turn", async () => {
  const { feed, events } = fixture(["price and", "price and terms"], { playback: () => null });
  await feed(400, .1);
  await feed(500);
  await feed(400, .1);
  await feed(1200);
  assert.deepEqual(events, ["restore", ["price and terms", false, false]]);
});

test("stop discards pending recognition", async () => {
  let release;
  const { feed, events, engine } = fixture([], { recognize: () => new Promise(resolve => { release = resolve; }) });
  await feed(850, .1);
  engine.close();
  release("stop");
  await feed(1200);
  assert.deepEqual(events, ["duck", "restore"]);
});

test("provider failure restores playback without committing", async () => {
  const { feed, events } = fixture([], { recognize: async () => { throw Error(); } });
  await feed(300, .1);
  await feed(1000);
  assert.deepEqual(events, ["duck", "restore", "error"]);
});

test("speech arriving during a buyer cut-in is preserved", async () => {
  let release;
  let count = 0;
  const { feed, events } = fixture([], {
    playback: () => null,
    recognize: () => ++count === 1 ? new Promise(resolve => { release = resolve; }) : Promise.resolve("my next point"),
    cutIn: (_, elapsed) => elapsed >= 8,
  });
  await feed(8600, .1);
  release("my initial pitch");
  await feed(1200);
  assert.deepEqual(events.filter(Array.isArray), [["my initial pitch", false, true], ["my next point", false, false]]);
});

test("sustained overlap pauses once while waiting for STT and resumes for an acknowledgment", async () => {
  let release;
  const { feed, events } = fixture([], {
    hold: () => events.push("hold"),
    recognize: () => new Promise(resolve => { release = resolve; }),
  });
  await feed(660, .1);
  await feed(500);
  assert.deepEqual(events, ["duck", "hold"]);
  release("okay");
  await feed(1000);
  assert.deepEqual(events, ["duck", "hold", "restore"]);
});

test("short mid-sentence pause avoids an extra transcription", async () => {
  const probes = [];
  const { feed } = fixture([], {
    playback: () => null,
    recognize: async (_, prewarm) => { probes.push(prewarm); return "what is your budget?"; },
  });
  await feed(400, .1);
  await feed(320);
  await feed(900, .1);
  await feed(1200);
  assert.deepEqual(probes, [true]);
});

test("stalled recognition releases a short cue and cannot overwrite the newer turn", async () => {
  let release, signal;
  const { feed, events } = fixture([], {
    recognize: (_, __, request) => {
      if (signal) return Promise.resolve("okay wait, what about delivery?");
      signal = request;
      return new Promise(resolve => { release = resolve; });
    },
  });
  await feed(300, .1);
  await feed(800);
  assert.deepEqual(events, ["duck", "restore"]);
  await feed(800, .1);
  await feed(600);
  assert.ok(signal.aborted);
  release("okay");
  await feed(800);
  assert.deepEqual(events.filter(Array.isArray), [["okay wait, what about delivery?", true, false]]);
});

test("persistent stream uses a final once, never sends interim text or duplicate WAV", async () => {
  let starts = 0, writes = 0;
  const { feed, events } = fixture([], {
    stream: {
      start: () => ++starts > 0,
      write: () => writes++,
      partial: "Wait",
      finish: async () => "Wait, how much?",
    },
    recognize: () => assert.fail("unexpected upload"),
  });
  await feed(800, .1);
  assert.deepEqual(events, ["duck", "cut"]);
  await feed(1100);
  assert.equal(starts, 1);
  assert.ok(writes > 30);
  assert.deepEqual(events.filter(Array.isArray), [["Wait, how much?", true, false]]);
});

test("lost stream reuses local audio and falls back to normal timing", async () => {
  const { feed, events } = fixture(["How much?"], {
    playback: () => null,
    stream: { start: () => true, write: () => {}, partial: "", finish: async () => null },
  });
  await feed(700, .1);
  await feed(1200);
  assert.deepEqual(events.filter(Array.isArray), [["How much?", false, false]]);
});

test("speech resuming after streamed endpoint keeps prefix and commits only once", async () => {
  let calls = 0;
  const { feed, events } = fixture([], {
    playback: () => null,
    stream: {
      start: () => true, write: () => {}, partial: "",
      finish: async () => ++calls === 1 ? "The price" : "is fixed.",
    },
  });
  await feed(1100, .1);
  await feed(240);
  await feed(900, .1);
  await feed(1000);
  assert.equal(calls, 2);
  assert.deepEqual(events.filter(Array.isArray), [["The price is fixed.", false, false]]);
});

test("a confirmed pause can send a capture reference but never the interim words", async () => {
  let finish;
  const { feed, events } = fixture([], {
    playback: () => null,
    stream: {
      capture: 7, start: () => true, write: () => {}, partial: "It costs three",
      finish: () => new Promise(resolve => { finish = resolve; }),
    },
    early: id => { events.push(id); return true; },
  });
  await feed(1300, .1);
  await feed(600);
  finish("It costs thirty.");
  await feed(900);
  assert.deepEqual(events, [7, "restore"]);
});

test("introduction and clarification pauses do not split one pitch into two turns", async () => {
  for (const intro of ["Hi, this is Priya from Rank Boost.", "Wait, let me clarify."]) {
    let final = intro;
    const { feed, events } = fixture([], {
      playback: () => null,
      stream: { start: () => true, write: () => {}, partial: intro, finish: async () => final },
    });
    await feed(1200, .1);
    await feed(600);
    assert.equal(events.length, 0);
    final = intro + " The deposit is refundable.";
    await feed(1300, .1);
    await feed(1500);
    assert.deepEqual(events.filter(Array.isArray), [[final, false, false]]);
  }
});

test("price corrections can finish quickly but a request to speak is held", () => {
  assert.ok(streamPause("Wait, that's not the price.", true) <= 250);
  assert.ok(streamPause("Wait, let me clarify.", true) >= 800);
  assert.ok(streamPause("Wait, that's not the", true) > 250);
});

test("a late interruption cue stops the buyer even after endpointing", async () => {
  let resolve;
  const stream = {
    start: () => true, write: () => {}, partial: "",
    finish: () => new Promise(r => { resolve = r; }),
  };
  const { events, feed } = fixture([], { stream });
  await feed(1400, .1);
  await feed(220);
  stream.partial = "Wait";
  await feed(50);
  assert.deepEqual(events, ["duck", "cut"]);
  resolve("Wait, is that right?");
  await feed(1100);
  assert.equal(events.filter(x => x === "cut").length, 1);
  assert.deepEqual(events.filter(Array.isArray), [["Wait, is that right?", true, false]]);
});

test("late streamed acknowledgment does not consume the next phrase", async () => {
  let release;
  let starts = 0;
  const { feed, events } = fixture([], {
    stream: {
      partial: "",
      start: () => ++starts > 0,
      write: () => {},
      finish: () => starts === 1 ? new Promise(resolve => { release = resolve; }) : Promise.resolve("Wait, how much?"),
    },
  });
  await feed(340, .1);
  await feed(1100);
  await feed(450, .1);
  release("Okay.");
  await feed(800, .1);
  await feed(1200);
  assert.equal(starts, 2);
  assert.deepEqual(events.filter(Array.isArray), [["Wait, how much?", true, false]]);
});

test("the backup counts the onset once and releases a short listening cue", async () => {
  const { feed, events } = fixture(["haan"], { hold: () => events.push("hold") });
  await feed(140, .1);
  assert.deepEqual(events, ["duck"]);
  await feed(40, .1);
  assert.deepEqual(events, ["duck", "hold"]);
  await feed(1800);
  assert.deepEqual(events, ["duck", "hold", "restore"]);
});
