import assert from "node:assert/strict";
import test from "node:test";
import { bindLadder, reorderWithSwaps } from "./ladder.js";

function ladder() {
  const moves = [];
  const rows = Array.from({ length: 7 }, (_, i) => ({
    disabled: i === 0 || i === 6,
    offsetTop: i * 50,
    offsetHeight: 44,
    style: {},
    classList: { add() {}, remove() {} },
    setPointerCapture() {},
    setAttribute(key, value) { this[key] = value; },
  }));
  const board = { children: rows, getBoundingClientRect: () => ({ top: 100, left: 10, right: 310 }) };
  bindLadder(board, command => moves.push(command), () => {});
  return { rows, moves };
}

const at = (i) => ({
  pointerId: 1, button: 0, isPrimary: true, clientX: 80, clientY: 120 + 50 * i, preventDefault() {},
});

test("two taps swap once, including the browser's follow-up click", () => {
  const { rows, moves } = ladder();
  function tap(i) {
    rows[i].onpointerdown(at(i));
    rows[i].onpointerup(at(i));
    rows[i].onclick({ detail: 1 });
  }
  tap(1);
  assert.equal(rows[1]["aria-pressed"], true);
  tap(1);
  assert.equal(rows[1]["aria-pressed"], false);
  tap(2);
  tap(4);
  assert.deepEqual(moves, ["3 5"]);
});

test("drag up opens a gap and shifts every intervening word down one slot", () => {
  const { rows, moves } = ladder();
  rows[5].onpointerdown(at(5));
  rows[5].onpointermove(at(1));
  for (const row of rows.slice(1, 5)) assert.equal(row.style.transform, "translateY(50px)");
  rows[5].onpointermove(at(3));
  assert.equal(rows[1].style.transform, "");
  assert.equal(rows[2].style.transform, "");
  assert.equal(rows[3].style.transform, "translateY(50px)");
  assert.deepEqual(moves, []);
  rows[5].onpointerup(at(3));
  assert.deepEqual(moves, ["reorder 6 4"]);
});

test("dragging across the starting slot reverses the preview", () => {
  const { rows, moves } = ladder();
  rows[3].onpointerdown(at(3));
  rows[3].onpointermove(at(1));
  rows[3].onpointermove(at(5));
  assert.equal(rows[2].style.transform, "");
  assert.equal(rows[4].style.transform, "translateY(-50px)");
  assert.equal(rows[5].style.transform, "translateY(-50px)");
  rows[3].onpointerup(at(5));
  assert.deepEqual(moves, ["reorder 4 6"]);
});

test("an older server receives sequential swaps and stops on a stale revision", async () => {
  const sent = [];
  const send = (move, revision) => {
    sent.push([move, revision]);
    return { stage: "sort", revision: sent.length, conflict: sent.length === 2 };
  };
  await reorderWithSwaps("reorder 6 2", send, ["Locked", "SEAM", "SLAM", "BEAR", "BEAN", "SEAR", "Locked"]);
  assert.deepEqual(sent, [["6 5", undefined], ["5 4", 1]]);
});

test("locked ends, lost capture and cancelled drags leave the order intact", () => {
  const { rows, moves } = ladder();
  for (const end of ["onpointercancel", "onlostpointercapture", "onpointerup"]) {
    rows[2].onpointerdown(at(2));
    rows[2].onpointermove(at(4));
    rows[2][end](at(0));
    assert.equal(rows[2].style.transform, "");
    assert.equal(rows[4].style.transform, "");
  }
  assert.deepEqual(moves, []);
});

test("older servers do not see a solved intermediate order when dragging past it", async () => {
  const words = ["Locked", "SEAM", "SLAM", "SEAR", "BEAR", "BEAN", "Locked"];
  await reorderWithSwaps("reorder 2 5", command => {
    const [a, b] = command.split(" ").map(n => Number(n) - 1);
    [words[a], words[b]] = [words[b], words[a]];
    assert.notEqual(words.slice(1, -1).join(" "), "SLAM SEAM SEAR BEAR BEAN");
    return { stage: "sort" };
  }, words);
  assert.equal(words.slice(1, -1).join(" "), "SLAM SEAR BEAR SEAM BEAN");
});
