import assert from "node:assert/strict";
import test from "node:test";
import { extendPath, zipRoute } from "./trace.js";

const zip = { kind: "circuit", size: 4, labels: { 0: 1, 15: 2 }, walls: [[5, 6]] };

test("Wend retracts MATE one letter at a time, then allows a new branch", () => {
  const game = { kind: "trails", size: 4, cells: "MATEBC·DEFGHIJKL", found: [[8, 9]] };
  const path = [0];
  for (const [i, word] of [[3, "MATE"], [2, "MAT"], [1, "MA"], [0, "M"], [4, "MB"], [8, "MB"], [7, "MBC"]]) {
    extendPath(game, path, i, true, true);
    assert.equal(path.map((j) => game.cells[j]).join(""), word);
  }
});

test("Zip retracts through a corner and saves only the remaining branch", () => {
  const original = [0, 1, 2, 3, 7];
  const path = original.slice();
  extendPath(zip, path, 2, true, true);
  assert.deepEqual(path, [0, 1, 2]);
  extendPath(zip, path, 1, true, true);
  extendPath(zip, path, 5, true, true);
  assert.deepEqual(path, [0, 1, 5]);
  assert.equal(zipRoute(original, path, 4), "ULLD");
  extendPath(zip, path, 0, true, true);
  assert.equal(zipRoute([0], path, 4), "");
});

test("Zip respects walls, disabled trimming, checkpoints and diagonal moves", () => {
  const path = [0, 1, 5];
  for (const i of [7, 1, 10]) extendPath(zip, path, i, false, true);
  assert.deepEqual(path, [0, 1, 5]);
  const bottom = [0, 4, 8, 12];
  extendPath(zip, bottom, 15, true, true);
  assert.deepEqual(bottom, [0, 4, 8, 12, 13, 14]);
});
