export const payout = 100
export const maxPrice = 100

const profiles = [
  ["Early Birds", "They warm up with yesterday’s puzzle.", 8],
  ["Commuters", "They play until the train pulls in.", 18],
  ["Lunch Club", "They trade hints over sandwiches.", 27],
  ["Speedsters", "They race the clock and skip checks.", 39],
  ["Night Owls", "They start just before midnight.", 53],
] as const

// Park–Miller generator. One stream per UTC calendar day.
export function round(date: Date) {
  const day = date.toISOString().slice(0, 10)
  let seed = Number(day.replace(/-/g, ""))
  function random() {
    seed = seed * 48271 % 2147483647
    return seed / 2147483647
  }

  // Mix nearby dates before drawing the first club’s risk.
  random()
  random()
  const clubs = profiles.map(([name, story, base]) => {
    const risk = base + (random() - 0.5) * 20
    const history = [0, 0, 0, 0, 0]
    const players = Array.from({ length: 20 }, () => {
      const chance = Math.max(2, risk + (random() - 0.5) * 16) / 100
      for (let i = 0; i < history.length; i++) {
        if (random() < chance) history[i]++
      }
      // Players will pay a little extra to avoid a large bill.
      const budget = Math.round(chance * payout * (1.25 + random() * 0.35))
      return { budget, failed: random() < chance }
    })
    return { name, story, history, players }
  })
  const pastFailures = clubs.flatMap(c => c.history).reduce((a, b) => a + b)
  const average = Math.round(payout * pastFailures / (5 * 20 * clubs.length))
  return { day, clubs, average }
}

type Round = ReturnType<typeof round>

export function settle(game: Round, price: number) {
  if (!Number.isInteger(price) || price < 1 || price > maxPrice) {
    throw new RangeError("Choose a whole dollar price from 1 to 100")
  }
  let buyers = 0
  let claims = 0
  for (const club of game.clubs) {
    for (const player of club.players) {
      if (player.budget < price) continue
      buyers++
      if (player.failed) claims++
    }
  }
  const premiums = buyers * price
  const paid = claims * payout
  return { price, buyers, claims, premiums, paid, profit: premiums - paid,
    lossRatio: premiums ? paid / premiums : null }
}

export function bestPrice(game: Round) {
  let best = settle(game, 1)
  for (let price = 2; price <= maxPrice; price++) {
    const result = settle(game, price)
    if (result.profit > best.profit) best = result
  }
  return best
}
