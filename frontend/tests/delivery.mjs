import { test } from "node:test";
import assert from "node:assert/strict";
import { fitTurns, REVIEW_FRAMES } from "../src/lib/delivery-selection.ts";

test("review every accepted turn on a call below four minutes", () => {
  const turns = Array.from({ length: 12 }, () => new Float32Array(15 * 16000));
  assert.equal(fitTurns(turns), turns);
  assert.equal(REVIEW_FRAMES, 240 * 16000);
});

test("spread longer calls over the whole conversation and preserve the close", () => {
  const seq = Float32Array.from({length: 12}, (_, i) => i);
  const selected = fitTurns([seq, seq.slice(0, 2), seq, seq], 17);
  assert.deepEqual(selected.map(t => t.length), [5, 2, 5, 5]);
  assert.equal(selected[0][0], 0);
  assert.equal(selected.at(-1).at(-1), 11);
});
