import assert from "node:assert/strict";
import test from "node:test";
import { matches, merge, mergeError, press, restore } from "./fusion.js";

const start = { size: 3, cells: [-1, 2, 0, 0, 4, 8, 0, 0, 0], undo: false };

test("only occupied, matching orthogonal neighbours can merge, with ×2 in either direction", () => {
  const game = { size: 3, cells: [-1, 2, 2, 2, 4, 0, 0, 0, 0] };
  for (const [a, b] of [[0, 1], [1, 0], [0, 3], [1, 2]]) {
    assert.equal(mergeError(game, a, b), undefined);
    const { cells } = merge(game, a, b);
    assert.equal(cells[a], 0);
    assert.equal(cells[b], 4);
  }
  for (const [a, b] of [[2, 3], [0, 4], [4, 1], [2, 5], [5, 2], [0, 0]]) {
    assert.ok(mergeError(game, a, b));
  }
});

test("rapid merges and repeated undo keep independent snapshots until confirmation", () => {
  const first = merge(start, 0, 1, true);
  const second = merge(first, 1, 4, true);
  const back = restore(second);
  assert.deepEqual(back, first);
  assert.deepEqual(restore(back).cells, start.cells);
  assert.equal(restore(back).undo, false);
  assert.equal(matches(second, first), false);
  assert.equal(matches(first, { ...first, conflict: true }), false);
  assert.equal(matches(first, back), true);
  const final = merge(second, 4, 5, true);
  assert.equal(final.finishing, true);
  assert.equal(final.undo, false);
  assert.equal(final.outcome, undefined);
  assert.equal(final.cells[5], 16);
});

test("dead ends honour the warning preference and undo clears the warning", () => {
  const dead = merge(start, 1, 0, true);
  assert.match(dead.note, /No merges/);
  assert.equal(restore(dead).note, "");
  assert.equal(merge(start, 1, 0, false).note, "");
});

test("touch jitter stays a tap, quick drags use the release point, and cancel clears the target", (t) => {
  globalThis.getComputedStyle = () => ({ columnGap: "3px" });
  t.after(() => delete globalThis.getComputedStyle);
  const children = start.cells.map(() => {
    const classes = new Set();
    const classList = { add: (c) => classes.add(c), remove: (...names) => names.forEach((c) => classes.delete(c)) };
    return { style: {}, classes, classList };
  });
  const board = { children, getBoundingClientRect: () => ({ left: 0, top: 0, width: 300, height: 300 }) };
  const at = (clientX, clientY = 50) => ({ clientX, clientY, pointerType: "touch", pointerId: 1 });
  const hold = () => press(board, start, 0, at(50));
  assert.ok(hold().release(at(58)).tap);
  assert.equal(hold().release(at(150)).target, 1);
  const drag = hold();
  drag.track(at(150));
  assert.ok(children[1].classes.has("drop"));
  assert.equal(drag.release(at(310)).target, undefined);
  const canceled = hold();
  canceled.track(at(150));
  canceled.cancel();
  assert.equal(children[0].style.transform, "");
  assert.ok(children.every((tile) => tile.classes.size === 0));
});

test("archived operators work in either direction and need a number", () => {
  const game = { size: 2, cells: [-2, 3, -3, 3] };
  assert.ok(mergeError(game, 0, 2));
  for (const [a, b, expected] of [[0, 1, 12], [1, 0, 12], [2, 3, 5], [3, 2, 5]]) {
    assert.equal(mergeError(game, a, b), undefined);
    assert.equal(merge(game, a, b).cells[b], expected);
  }
});
