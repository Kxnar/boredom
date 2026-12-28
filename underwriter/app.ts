import { bestPrice, maxPrice, payout, round, settle } from "./game.ts"

const game = round(new Date())
const main = document.querySelector("main")!
document.querySelector("time")!.textContent = game.day + " UTC"
const money = (n: number) => (n < 0 ? "−$" : "$") + Math.abs(n).toLocaleString("en-US")
const badges = ["✳", "▲", "●", "ϟ", "☾"]

function screen(step: number, title: string, intro: string, body: string) {
  main.innerHTML = `
    <small>0${step} / 03 &nbsp; · &nbsp; DAILY PUZZLE INSURANCE</small>
    <h1>${title}</h1><p>${intro}</p>
    <div class="layout">${body}</div>`
  main.focus()
  window.scrollTo(0, 0)
}

function clubs(price?: number) {
  const reveal = price !== undefined
  const rows = game.clubs.map((club, i) => {
    const cells = price === undefined
      ? club.history.map(n => `<span style="--level:${n / 20}">${n}</span>`).join("")
      : club.players.map(p => {
          const covered = p.budget >= price
          const label = (covered ? "Insured" : "Uninsured") + (p.failed ? " failed" : " solved")
          return `<span class="${covered ? "covered" : ""}" title="${label}" aria-label="${label}" role="img">${p.failed ? "×" : "·"}</span>`
        }).join("")
    const count = reveal ? club.players.filter(p => p.failed && p.budget >= price).length : ""
    return `<div class="row">
      <i aria-hidden="true">${badges[i]}</i>
      <div><b>${club.name}</b><p>${club.story}</p></div>
      <div class="${reveal ? "players" : "days"}">${cells}</div>
      <strong>${count}</strong>
    </div>`
  }).join("")
  return `<section>
    <div class="labels"><span>Club · 20 each</span><span>${reveal ? "Players" : "Failures · last 5 days"}</span><span>${reveal ? "Claims" : "Buyers"}</span></div>
    ${rows}
    <footer>${reveal ? "Purple = insured &nbsp; · &nbsp; × failed &nbsp; · &nbsp; dot solved" :
      `Oldest to newest &nbsp; · &nbsp; Average cost per player <b>${money(game.average)}</b>`}</footer>
  </section>`
}

function quote(price: number) {
  screen(1, "Price the risk.", `Set one price for all 100 players. You pay $${payout} for each buyer who fails tomorrow’s puzzle.`, `
    ${clubs()}
    <aside>
      <label for="price">Price per player</label>
      <output for="price"></output>
      <input type="range" id="price" min="1" max="${maxPrice}" value="${price}">
      <div class="limits"><span>$1</span><span>$${maxPrice}</span></div>
      <div id="totals" aria-live="polite"></div>
      <button>Lock price →</button>
      <p>Watch who stays as you raise the price. Each player knows their own risk.</p>
    </aside>`)
  const slider = main.querySelector("input")!
  function update() {
    price = slider.valueAsNumber
    main.querySelector("output")!.value = money(price)
    main.querySelectorAll(".row strong").forEach((el, i) => {
      el.textContent = String(game.clubs[i].players.filter(p => p.budget >= price).length)
    })
    const { buyers, premiums } = settle(game, price)
    main.querySelector("#totals")!.innerHTML = line("Players covered", buyers + " / 100") +
      line("Premiums", money(premiums))
  }
  slider.oninput = update
  update()
  main.querySelector("button")!.onclick = () => results(price)
}

function line(label: string, value: string) {
  return `<div class="line"><span>${label}</span><b>${value}</b></div>`
}

function results(price: number) {
  const r = settle(game, price)
  const failed = game.clubs.flatMap(c => c.players).filter(p => p.failed).length
  screen(2, "The results are in.", `${failed} players failed the puzzle. You covered ${r.claims} of them at ${money(price)} per player.`, `
    ${clubs(price)}
    <aside><small>Claims paid</small><output>${money(r.paid)}</output>
      ${line("Players covered", String(r.buyers))}
      ${line("Premiums", money(r.premiums))}
      ${line("Claims / premiums", r.lossRatio === null ? "N/A" : Math.round(r.lossRatio * 100) + "%")}
      <button>See final profit →</button>
      <p>${r.buyers ? "Above 100% means claims cost more than you collected." : "Nobody bought cover, so there’s no ratio to calculate."}</p>
    </aside>`)
  main.querySelector("button")!.onclick = () => finish(price)
}

function finish(price: number) {
  const r = settle(game, price)
  const best = bestPrice(game)
  const average = settle(game, game.average)
  screen(3, r.profit > 0 ? "You made a profit." : r.profit ? "You took a loss." : "You broke even.",
    `You collected ${money(r.premiums)} and paid out ${money(r.paid)} in claims.`, `
    <section class="recap">
      <h2>Profit by price</h2>
      ${line("Your price · " + money(price), money(r.profit))}
      ${line("Average cost · " + money(game.average), money(average.profit))}
      ${line("Best in hindsight · " + money(best.price), money(best.profit))}
      <h2>Why the average can lose</h2>
      <p>Safer players often skip cover at the average price, so you’re left paying for a riskier group.</p>
    </section>
    <aside><small>Final profit</small><output>${money(r.profit)}</output>
      ${line("Behind best", money(best.profit - r.profit))}
      <button>Try another price ↻</button>
      <p>Same players, same outcomes. A new round arrives at midnight UTC.</p>
    </aside>`)
  main.querySelector("button")!.onclick = () => quote(price)
}

quote(game.average)
