# Underwriter

Set one price for 100 puzzle players. Keep the premiums and pay $100 for each insured player who fails.

![Daily pricing screen](screenshot.png)

## Run locally

Use Node 24. From this directory run

```sh
npm ci
npm run build
python3 -m http.server 8000 --directory dist
```

Open http://localhost:8000. The three files in `dist/` also work offline. For a public link, upload just that directory to a static host.

## Rules

`game.ts` uses the UTC date to draw each club’s risk, then varies it per player. Each player has five past results, a fixed outcome for tomorrow and a budget of 125–160% of their expected payout, rounded to dollars. Charging more filters out safer players first.

`app.ts` starts at the historical cost per player. Try another price to replay the same outcomes. Hindsight checks every whole dollar from $1 to $100 and takes the lowest price in a tie. Reload after midnight UTC for a new round.

Run `npm test` for the rules or `npm run simulate` to compare 10,000 days. The simulation counts days with a profitable price, days the historical average loses money and days charging twice that average wins.
