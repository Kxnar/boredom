import test from "node:test"
import assert from "node:assert/strict"
import { bestPrice, round, settle } from "./game.ts"

const game = round(new Date("2026-12-28"))

test("same UTC day, same five clubs and outcomes", () => {
  assert.deepEqual(round(new Date("2026-12-29T00:59:59+01:00")), game)
  assert.notDeepEqual(round(new Date("2026-12-29")), game)
  assert.equal(game.clubs.length, 5)
  for (const club of game.clubs) {
    assert.equal(club.players.length, 20)
    assert.equal(club.history.length, 5)
    assert.ok(club.history.every(n => Number.isInteger(n) && n >= 0 && n <= 20))
  }
  assert.equal(game.average, 29)
})

test("only insured failures cost money, including buyers right at budget", () => {
  const sample = { clubs: [{ players: [
    { budget: 29, failed: true },
    { budget: 30, failed: true },
    { budget: 45, failed: false },
  ] }] }
  assert.deepEqual(settle(sample, 30), {
    price: 30, buyers: 2, claims: 1, paid: 100, premiums: 60, profit: -40, lossRatio: 100 / 60,
  })
  assert.equal(settle(sample, 46).lossRatio, null)
  assert.equal(settle(sample, 46).profit, 0)
  for (const invalid of [0, 101, NaN, 3.5]) assert.throws(() => settle(sample, invalid), RangeError)
})

test("all quotes keep the same outcomes and hindsight finds the maximum", () => {
  const original = structuredClone(game)
  const best = bestPrice(game)
  assert.deepEqual(best, settle(game, best.price))
  let previous = 100
  for (let price = 1; price <= 100; price++) {
    const result = settle(game, price)
    assert.ok(result.buyers <= previous)
    assert.ok(result.profit <= best.profit)
    previous = result.buyers
  }
  assert.deepEqual(game, original)
})

test("most days are winnable, average pricing usually loses and optimal prices vary", () => {
  let wins = 0
  let losses = 0
  const prices = new Set()
  for (let i = 1; i <= 365; i++) {
    const day = round(new Date(Date.UTC(2025, 0, i)))
    const best = bestPrice(day)
    prices.add(best.price)
    if (best.profit > 0) wins++
    if (settle(day, day.average).profit < 0) losses++
  }
  assert.ok(wins > 330)
  assert.ok(losses > 290)
  assert.ok(prices.size > 20)
})
