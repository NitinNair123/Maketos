import {test} from "node:test";
import assert from "node:assert/strict";
import {registerHooks} from "node:module";

// Resolve the same extensionless import as the Next bundle.
const hooks = registerHooks({
  resolve(specifier, context, resolve) {
    return resolve(specifier === "./turn-taking" ? "./turn-taking.ts" : specifier, context);
  },
});
const {AudioPlayerQueue} = await import("../src/lib/audio-recorder.ts");
hooks.deregister();

function fixture(t) {
  const buffers = [];
  const old = globalThis.AudioContext;
  globalThis.AudioContext = class {
    state = "running";
    currentTime = 0;
    createGain() { return {connect() {}, gain: {value: 1}}; }
    createBuffer(_, length, rate) {
      return {duration: length/rate, getChannelData: () => new Float32Array(length)};
    }
    createBufferSource() {
      const node = {connect() {}, start() {}, stop() { this.stopped = true; }, stopped: false};
      buffers.push(node);
      return node;
    }
    resume() { this.state = "running"; }
    close() { this.state = "closed"; }
  };
  const player = new AudioPlayerQueue();
  player.enablePCM();
  t.after(() => {player.disablePCM(); globalThis.AudioContext = old;});
  player.enqueuePCM("कल शाम", "////");
  player.enqueuePCM("पाँच बजे", "////");
  return {player, buffers, ctx:player.pcm};
}

test("server hangup lets all queued confirmation audio play", t => {
  const {player, buffers, ctx} = fixture(t);
  player.disablePCM(true);
  assert.equal(ctx.state, "running");
  buffers[0].onended();
  assert.equal(ctx.state, "running");
  assert.equal(player.isPlaying(), true);
  buffers[1].onended();
  assert.equal(ctx.state, "closed");
  assert.equal(player.isPlaying(), false);
  assert.ok(buffers.every(node => !node.stopped));
});

test("manual stop still silences a draining last reply", t => {
  const {player, buffers, ctx} = fixture(t);
  player.disablePCM(true);
  player.stop();
  assert.ok(buffers.every(node => node.stopped));
  assert.equal(ctx.state, "closed");
  assert.equal(player.isPlaying(), false);
});
