import assert from "node:assert/strict";
import test from "node:test";
import { bestMarks, puzzleNumber, reviewUrl, shareText, stats } from "./five.js";

test("archive dates are UTC calendar days, including leap years", () => {
  assert.equal(puzzleNumber("2021-06-19"), 0);
  assert.equal(puzzleNumber("2026-12-16"), 2006);
});

test("reviews use the previous publication date and the selected puzzle number", () => {
  assert.equal(reviewUrl("2026-12-16"), "https://www.nytimes.com/2026/12/15/crosswords/wordle-review-2006.html");
  assert.equal(reviewUrl("2027-01-01"), "https://www.nytimes.com/2026/12/31/crosswords/wordle-review-2022.html");
});

test("repeated letters and later misses cannot downgrade a key", () => {
  assert.deepEqual(bestMarks([["SPEED", [0, 1, 2, 0, 1]], ["DEPOT", [2, 0, 0, 1, 0]]]),
    { S: 0, P: 1, E: 2, D: 2, O: 1, T: 0 });
});

test("streaks follow completion order and ignore unfinished dates", () => {
  assert.deepEqual(stats({
    "2023-12-14": [3, "won"], "2021-06-19": [4, "won"], "2025-10-16": [6, "lost"],
    "2023-12-13": [2, "won"], "2021-06-20": [1, null],
  }), { played: 4, rate: 75, streak: 1, best: 2 });
  assert.equal(stats({}).rate, 0);
});

test("shared results include the date, marks and mode but no words", () => {
  const game = { guesses: [["SPEED", [2, 0, 1, 0, 0]]], record: { number: 1 },
    day: "2021-06-20", hard: true, outcome: "lost" };
  assert.equal(shareText(game, false), "boerdom · Wordle #1 · 2021-06-20 · X/6*\n\n🟩⬛🟨⬛⬛");
  assert.match(shareText({ ...game, practice: true }, true), /\(retry\)\n\n🟧⬛🟦⬛⬛/);
});
