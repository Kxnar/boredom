import { bestPrice, round, settle } from "./game.ts"

const days = 10000
let wins = 0
let averageLosses = 0
let strategyWins = 0
let bestTotal = 0
const prices = new Map()
for (let i = 0; i < days; i++) {
  const game = round(new Date(Date.UTC(2026, 0, 1 + i)))
  const best = bestPrice(game)
  bestTotal += best.profit
  if (best.profit > 0) wins++
  if (settle(game, game.average).profit < 0) averageLosses++
  if (settle(game, game.average * 2).profit > 0) strategyWins++
  prices.set(best.price, (prices.get(best.price) ?? 0) + 1)
}
console.log({ days, wins, averageLosses, strategyWins, meanBestProfit: bestTotal / days,
  mostCommonBest: [...prices].sort((a, b) => b[1] - a[1]).slice(0, 5) })
