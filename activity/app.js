const $ = (id) => document.getElementById(id);
const games = {
  binary: [
    "Binairo+",
    "Balance the sun and moon",
    "Tap to cycle through sun, moon and empty. Dots mark fixed pieces. Balance each line, avoid triples, and match = or oppose ×.",
  ],
  crowns: [
    "Crowns",
    "One crown per region",
    "Tap to mark, tap twice for a crown. Place one crown in every colour, row and column. Crowns cannot touch, even diagonally.",
  ],
  circuit: [
    "Circuit",
    "Trace a single path",
    "Drag from 1 or tap neighbouring cells. Visit the numbers in order, cover every cell and finish at the last number. White lines are walls.",
  ],
  patches: [
    "Patchwork",
    "Divide the grid into boxes",
    "Drag or tap two corners. Each box needs one clue. The number gives its area, the outline shows whether it’s wide, tall or square. Tap a finished box to remove it.",
  ],
  sudoku: [
    "Mini Sudoku",
    "Complete every box",
    "Select a cell and a digit. Use 1 through 6 once per row, column and 2×3 box. Dots mark fixed clues.",
  ],
  fusion: [
    "Fusion",
    "Merge down to one",
    "Select a tile and an equal neighbour to merge them onto the second tile. ×2 doubles a neighbour. Leave one tile.",
  ],
  five: [
    "Five",
    "Find the hidden word",
    "Guess in six tries. Mint means the letter is in place, gold means it belongs elsewhere and grey means absent or already counted.",
  ],
};
const tips = {
  binary: "Tap to cycle · = same · × opposite",
  crowns: "Tap to mark · Tap twice to crown",
  circuit: "Drag from 1 or tap the next square",
  patches: "Drag a box or tap opposite corners",
  sudoku: "Pick a square, then a number",
  fusion: "Pick two neighbouring tiles",
  five: "Type a five-letter word",
};
const colors = ["#ffb695", "#8ab4fc", "#95dfb2", "#eed881", "#bdabfe", "#ff97b2", "#65d0d2"];
const tile = (x, y, color, number = "") =>
  `<rect x="${x}" y="${y}" width="12" height="12" rx="2" fill="${color}"/><text x="${x + 6}" y="${y + 9.5}" text-anchor="middle" fill="#141719" font-size="10" font-weight="800">${number}</text>`;
const icon = (inner, box = 40) => `<svg viewBox="0 0 ${box} ${box}" aria-hidden="true">${inner}</svg>`;
const crown = '<path d="M3 10l9 7 8-13 8 13 9-7-4 19H7zM7 32h26v4H7z" fill="currentColor"/>';
const sun =
  '<circle fill="#ffc45c" cx="20" cy="20" r="10"/>' +
  Array.from(
    { length: 8 },
    (_, i) =>
      `<path d="M20 2v4" stroke="#ffc45c" stroke-linecap="round" stroke-width="3" transform="rotate(${i * 45} 20 20)"/>`,
  ).join("");
const moon = '<path fill="#98bafe" d="M30 5A17 17 0 1 0 35 29 15 15 0 0 1 30 5Z"/>';
const icons = {
  binary:
    '<g transform="scale(.65)">' + sun + '</g><g transform="translate(13 13) scale(.7)">' + moon + "</g>",
  crowns: '<g color="#c5acff">' + crown + "</g>",
  circuit:
    '<path d="M7 32V8h13v24h13V8" stroke="#90dfae" stroke-width="4" stroke-linejoin="round" fill="none"/><g fill="#90dfae"><circle cx="7" cy="32" r="6"/><circle cx="33" cy="8" r="6"/></g>',
  patches:
    '<rect x="1" y="1" width="21" height="21" fill="#ffa28b" rx="2"/><rect x="25" y="1" width="14" height="38" rx="2" fill="#ffc45c"/><rect x="1" y="25" width="21" height="14" fill="#f089ac" rx="2"/>',
  sudoku: Array.from("16  2  35", (v, i) =>
    tile((i % 3) * 14, Math.floor(i / 3) * 14, v === " " ? "#40506a" : "#99c1ff", v),
  ).join(""),
  fusion:
    '<g transform="translate(1 1) scale(1.45)">' +
    tile(0, 0, colors[2], 2) +
    tile(14, 0, colors[3], 4) +
    tile(0, 14, colors[0], 8) +
    tile(14, 14, "#536270") +
    "</g>",
  five: Array.from("010112220", (v, i) =>
    tile((i % 3) * 14, Math.floor(i / 3) * 14, ["#44505e", "#ffc45c", "#90dfae"][v]),
  ).join(""),
};
$("logo").innerHTML = icon(
  '<path fill="currentColor" fill-rule="evenodd" d="M0 0h3v1H1v1h2v1H1v1h2v1H0zM3 1h1v1H3zM3 3h1v1H3zM6 0h3v1H6zM5 1h1v3H5zM9 1h1v3H9zM6 4h3v1H6zM11 0h3v1h-2v1h2v1h-2v2h-1zM14 1h1v1h-1zM14 3h1v2h-1zM16 0h4v1h-3v1h2v1h-2v1h3v1h-4zM21 0h3v1h-2v3h2v1h-3zM24 1h1v3h-1zM27 0h3v1h-3zM26 1h1v3h-1zM30 1h1v3h-1zM27 4h3v1h-3zM32 0h1v1h1v1h-1v3h-1zM34 2h1v1h-1zM36 0h1v5h-1V2h-1V1h1z"/>',
).replace("40 40", "37 5");
$("date").textContent =
  new Date().toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short" }) + " · UTC";
const board = $("board");
let ticket,
  snapshot,
  game,
  startTime,
  selected,
  word,
  gesture,
  busy = false,
  page = 0;
let brush, queued;
const practice = document.documentElement.dataset.app === "practice";
function setStyle(tui) {
  document.documentElement.classList.toggle("tui", tui);
  for (const b of document.querySelectorAll(".style")) {
    b.setAttribute("aria-pressed", String(tui));
    b.setAttribute("aria-label", "Square TUI style");
    b.title = tui ? "Switch to rounded style" : "Switch to square TUI style";
    b.onclick = () => {
      setStyle(!tui);
      try {
        localStorage.setItem("boredom-style", tui ? "soft" : "tui");
      } catch {}
    };
  }
}
let savedStyle;
try {
  savedStyle = localStorage.getItem("boredom-style");
} catch {}
setStyle(savedStyle === "tui");
function button(label, onclick, cls = "") {
  const b = document.createElement("button");
  b.textContent = label;
  b.onclick = onclick;
  b.className = cls;
  return b;
}
function duration(ms) {
  const s = Math.floor(ms / 1000);
  return [Math.floor(s / 60), s % 60].map((x) => String(x).padStart(2, "0")).join(":");
}
function show(view) {
  for (const id of ["home", "play", "scores", "history"]) $(id).hidden = id !== view;
  $("error").hidden = true;
  window.scrollTo(0, 0);
  return ++page;
}
function error(e, retry) {
  $("error").hidden = false;
  $("error").querySelector("span").textContent = e.message;
  const b = $("error").querySelector("button");
  b.textContent = retry ? "Retry" : "Back to menu";
  b.onclick = retry || home;
}
async function api(action, body = {}) {
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 21000);
  try {
    const res = await fetch("./api/" + action, {
      method: "POST",
      body: JSON.stringify(body),
      signal: abort.signal,
      headers: {
        "Content-Type": "application/json",
        ...(ticket ? { Authorization: "Bearer " + ticket } : {}),
      },
    });
    if (res.status === 401 || res.status === 403)
      throw new Error("Reopen boredom from your Discord server.");
    const data = await res.json();
    if (data.error) throw new Error(data.error);
    if (!res.ok && !data.kind) throw new Error("Could not load this puzzle.");
    return data;
  } finally {
    clearTimeout(timeout);
  }
}
$("category").add(new Option("Overall", "overall"));
for (const [kind, [name, subtitle]] of Object.entries(games)) {
  const b = button("", () => openGame(kind), "game");
  b.innerHTML =
    icon(icons[kind]) +
    `<span><strong>${name}</strong><small>${subtitle}</small></span><span class="status" id="mark-${kind}"></span>`;
  $("games").append(b);
  $("category").add(new Option(name, kind));
}
function renderScores() {
  const category = $("category").value,
    scores = snapshot.boards[category];
  const rows = scores.top.slice();
  if (scores.me && !rows.some((x) => x.rank === scores.me.rank)) rows.push(scores.me);
  $("results").replaceChildren();
  for (const row of rows) {
    const line = document.createElement("div");
    line.className = "rank" + (row.alias === snapshot.alias ? " mine" : "");
    const details =
      category === "overall" ? row.solved + "/7" : category === "five" ? row.guesses + "/6" : "";
    for (const [tag, value] of [
      ["span", "#" + row.rank],
      ["b", row.alias],
      ["small", details],
      ["span", duration(row.elapsed_ms)],
    ]) {
      const item = document.createElement(tag);
      item.textContent = value;
      line.append(item);
    }
    $("results").append(line);
  }
  if (!rows.length) $("results").textContent = "No solves yet today.";
}
async function home() {
  const view = show("home");
  game = null;
  gesture = null;
  try {
    await connected;
    const snap = await api("scores");
    if (page !== view) return;
    snapshot = snap;
    $("count").textContent =
      Object.values(snap.attempts).filter((x) => x.status === "won").length + "/7 solved";
    $("player").textContent = snap.alias;
    for (const id in games) {
      const a = snap.attempts[id];
      $("mark-" + id).textContent =
        { won: "✓ " + duration(a?.elapsed_ms), lost: "×", started: "Resume", abandoned: "Closed" }[
          a?.status
        ] || "";
    }
  } catch (e) {
    if (view === page) error(e, home);
  }
}
$("ranks").onclick = async () => {
  const view = show("scores");
  $("results").textContent = "Loading rankings…";
  try {
    await connected;
    snapshot = await api("scores");
    if (page === view) renderScores();
  } catch (e) {
    if (view === page) error(e, home);
  }
};
$("category").onchange = () => {
  if (snapshot) renderScores();
};
document.querySelectorAll(".back").forEach((b) => (b.onclick = home));
$("info").onclick = () => {
  $("rules").hidden = !$("rules").hidden;
  $("info").setAttribute("aria-expanded", String(!$("rules").hidden));
};
let historyData, chosenDay;
const formatDay = (stamp, options) =>
  new Date(stamp + "T12:00Z").toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });

async function archiveMenu() {
  const view = show("history");
  game = gesture = null;
  $("chosen").textContent = "Loading…";
  $("calendar").replaceChildren();
  $("puzzles").replaceChildren();
  $("months").hidden = true;
  try {
    await connected;
    const data = await api("calendar");
    if (view !== page) return;
    historyData = data;
    const dates = Object.keys(data.dates);
    if (!dates.length) {
      $("chosen").textContent = "No past puzzles stored yet.";
      return;
    }
    if (!data.dates[chosenDay]) chosenDay = dates.at(-1);
    const months = [...new Set(dates.map((day) => day.slice(0, 7)))];
    $("month").replaceChildren();
    for (const m of months) {
      $("month").add(new Option(formatDay(m + "-01", { month: "long", year: "numeric" }), m));
    }
    $("month").value = chosenDay.slice(0, 7);
    $("months").hidden = false;
    drawMonth();
  } catch (e) {
    if (page === view) error(e, archiveMenu);
  }
}
function drawMonth() {
  const select = $("month"),
    month = select.value;
  $("prev").disabled = !select.selectedIndex;
  $("next").disabled = select.selectedIndex === select.length - 1;
  const first = new Date(month + "-01T00:00Z");
  const offset = (first.getUTCDay() + 6) % 7;
  const last = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate();
  const grid = $("calendar");
  grid.replaceChildren();
  for (const label of ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]) {
    const span = document.createElement("span");
    span.textContent = label;
    grid.append(span);
  }
  for (let d = 1; d <= last; d++) {
    const stamp = month + "-" + String(d).padStart(2, "0");
    const day = button(d, () => chooseDay(stamp));
    if (d === 1) day.style.gridColumnStart = String(offset + 1);
    day.dataset.day = stamp;
    day.setAttribute("aria-label", stamp);
    day.disabled = !historyData.dates[stamp];
    grid.append(day);
  }
  chooseDay(
    chosenDay.startsWith(month)
      ? chosenDay
      : [...grid.querySelectorAll("button:enabled")].at(-1).dataset.day,
  );
}
function chooseDay(stamp) {
  chosenDay = stamp;
  for (const day of $("calendar").querySelectorAll("button")) {
    day.setAttribute("aria-pressed", String(stamp === day.dataset.day));
  }
  $("chosen").textContent = formatDay(stamp, { weekday: "long", day: "numeric", month: "long" });
  $("puzzles").replaceChildren();
  for (const [kind, name] of Object.entries(historyData.games)) {
    if (historyData.dates[stamp].includes(kind))
      $("puzzles").append(button(name, () => openGame(kind, stamp)));
  }
}
$("archive").onclick = archiveMenu;
$("month").onchange = drawMonth;
$("prev").onclick = () => {
  $("month").selectedIndex--;
  drawMonth();
};
$("next").onclick = () => {
  $("month").selectedIndex++;
  drawMonth();
};

function renderWords() {
  board.className = "jumble";
  board.replaceChildren();
  for (const text of game.prompt) {
    const row = document.createElement("div");
    row.textContent = text;
    board.append(row);
  }
  if (game.outcome) return;
  const form = document.createElement("form");
  const input = document.createElement("input");
  input.placeholder = game.kind === "link" ? "Letter or category" : "Enter a word";
  input.setAttribute("aria-label", input.placeholder);
  input.maxLength = game.kind === "link" ? 120 : 18;
  input.autocomplete = "off";
  const submit = button("Guess", null, "action");
  form.onsubmit = (event) => {
    event.preventDefault();
    if (input.value && !busy) move(input.value);
  };
  form.append(input, submit);
  $("controls").append(form);
  input.focus({ preventScroll: true });
}

function tick() {
  if (game)
    document.querySelector("time").textContent = duration(
      game.outcome ? game.elapsed : performance.now() - startTime,
    );
}
setInterval(tick, 500);
async function openGame(kind, day = null) {
  const view = show("play");
  game = null;
  selected = null;
  gesture = null;
  word = "";
  busy = false;
  brush = null;
  queued = [];
  board.replaceChildren();
  board.className = kind;
  $("title").textContent = day ? historyData.games[kind] : games[kind][0];
  $("rules").textContent = games[kind]?.[2] || historyData.rules[kind];
  $("remix").hidden = !day;
  $("remix").textContent = day ? day + " PT · Remix · Unranked" : "";
  document.querySelector("#play .back").onclick = day ? archiveMenu : home;
  $("info").setAttribute("aria-expanded", "false");
  $("rules").hidden = true;
  $("controls").replaceChildren();
  $("message").className = "";
  $("message").textContent = day
    ? "Opening archive…"
    : practice
      ? "Practice"
      : "Daily · One ranked attempt";
  document.querySelector("time").textContent = "";
  try {
    await connected;
    if (view !== page) return;
    const state = await api(day ? "replay" : "open", { game: kind, day });
    if (view !== page) return;
    game = state;
    startTime = performance.now() - game.elapsed;
    render();
  } catch (e) {
    if (page === view) error(e);
  }
}
async function move(text) {
  if (!game || busy || game.outcome) return;
  const view = page;
  busy = true;
  try {
    // While a tap is in flight keep painting the local board. The server
    // applies the next batch in order and keeps the official time.
    while (text) {
      const state = await api("move", {
        game: game.kind,
        day: game.day,
        replay: game.replay,
        revision: game.revision,
        move: text,
      });
      if (view !== page) return;
      if (!state.outcome && queued.length) {
        game.revision = state.revision;
        text = queued.splice(0, 24).join(" ");
        continue;
      }
      if (state.guesses?.length > game.guesses?.length) word = "";
      game = state;
      selected = null;
      busy = false;
      render();
      break;
    }
  } catch (e) {
    if (view === page) {
      busy = false;
      error(e, game.replay ? archiveMenu : () => openGame(game.kind));
    }
  }
}
function status(text, style = "") {
  $("message").className = style;
  $("message").textContent = text;
}
function render() {
  const { kind, outcome } = game;
  board.style.setProperty("--n", game.size);
  $("controls").replaceChildren();
  tick();
  if (game.prompt) renderWords();
  else if (kind === "five") renderFive();
  else renderGrid();
  if (outcome && game.replay) {
    status(game.result + " · " + duration(game.elapsed), outcome === "won" ? "good" : "warn");
    controls([
      ["Replay", () => openGame(kind, game.day)],
      ["Calendar", archiveMenu, "action"],
    ]);
    return;
  }
  if (outcome) {
    status(
      game.result +
        " · " +
        duration(game.elapsed) +
        (practice ? " · Practice" : game.saved ? "" : " · Unsaved"),
      outcome === "won" ? "good" : "warn",
    );
    controls([
      ["Menu", home],
      ...(!game.saved && !practice ? [["Retry save", () => openGame(kind)]] : []),
      ["Ranks", $("ranks").onclick, "action"],
    ]);
    return;
  }
  if (kind === "trails") {
    const summary = document.createElement("div");
    summary.className = "trail-words";
    summary.textContent = game.words.join("  ");
    $("controls").append(summary);
  }
  status(game.note || tips[kind] || historyData.rules[kind], game.note ? "warn" : "");
  if (game.prompt) return;
  if (kind === "five") keyboard();
  else {
    const tools = [];
    if (kind === "sudoku") for (let i = 1; i <= 6; i++) tools.push([i, () => digit(i)]);
    if (kind === "sudoku") tools.push(["⌫", () => digit(0)]);
    if (paintable()) {
      const labels = kind === "binary" ? ["Clear", "☀", "☾"] : ["Clear", "×", "♛"];
      for (const v of [1, 2, 0])
        tools.push([
          labels[v],
          () => {
            brush = brush === v ? null : v;
            render();
          },
          brush === v ? "action" : "",
        ]);
      if (brush !== null) status("Tap squares to paint · tap the tool to stop");
    }
    tools.push(["↶", () => move("undo")]);
    controls(tools);
    const undo = $("controls").querySelector("button:last-child");
    undo.disabled = !game.undo;
    undo.setAttribute("aria-label", "Undo");
  }
}
function controls(items) {
  const box = document.createElement("div");
  box.className = "tools";
  for (const args of items) box.append(button(...args));
  $("controls").append(box);
}
function renderFive() {
  board.replaceChildren();
  for (let y = 0; y < 6; y++)
    for (let i = 0; i < 5; i++) {
      const row = game.guesses[y];
      const cell = document.createElement("div");
      const value = row?.[0][i] || (y === game.guesses.length ? word[i] : "");
      cell.className = "cell" + (row ? " mark" + row[1][i] : value ? " typed" : "");
      cell.textContent = value || "";
      board.append(cell);
    }
}
function letter(key) {
  if (!game || game.outcome || busy) return;
  if (key === "Enter") {
    if (word.length === 5) move(word);
    else status("Enter five letters", "warn");
    return;
  }
  if (key === "Backspace") word = word.slice(0, -1);
  else if (/^[A-Z]$/.test(key) && word.length < 5) word += key;
  status(tips.five);
  renderFive();
}
function keyboard() {
  const marks = {};
  for (const [guess, feedback] of game.guesses)
    [...guess].forEach((v, i) => (marks[v] = Math.max(marks[v] ?? 0, feedback[i])));
  for (const keys of ["QWERTYUIOP", "ASDFGHJKL", "!ZXCVBNM<"]) {
    const row = document.createElement("div");
    row.className = keys[0] === "A" ? "keys middle" : "keys";
    for (const key of keys) {
      const name = key === "!" ? "Enter" : key === "<" ? "Backspace" : key;
      const b = button(
        key === "<" ? "⌫" : name,
        () => letter(name),
        name.length > 1 ? "wide" : key in marks ? "mark" + marks[key] : "",
      );
      b.setAttribute("aria-label", name);
      row.append(b);
    }
    $("controls").append(row);
  }
}
const coordinate = (i) => String.fromCharCode(65 + (i % game.size)) + (Math.floor(i / game.size) + 1);
const boxAt = (i) => game.pieces?.findIndex((p) => p.includes(i));
function digit(value) {
  if (selected === null) {
    status("Pick a square first");
    return;
  }
  move(coordinate(selected) + "=" + value);
}
function paintable() {
  return game.kind === "binary" || game.kind === "crowns";
}
function line(path) {
  const points = path.map((i) => `${(i % game.size) + 0.5},${Math.floor(i / game.size) + 0.5}`).join(" ");
  return `<polyline points="${points}" stroke="#90dfae" stroke-width=".15" fill="none" stroke-linejoin="round" stroke-linecap="round"/>`;
}
function renderGrid() {
  const g = game,
    n = g.size;
  board.replaceChildren();
  for (let i = 0; i < n * n; i++) {
    const cell = document.createElement("div");
    const v = g.cells[i];
    cell.className = "cell";
    cell.dataset.i = i;
    cell.dataset.v = v;
    if (g.fixed?.includes(i)) cell.classList.add("fixed");
    if (g.errors?.includes(i)) cell.classList.add("bad");
    if (i === selected) cell.classList.add("selected");
    if (g.kind === "binary" && v) cell.innerHTML = icon(v === 1 ? sun : moon);
    if (g.kind === "sudoku") cell.textContent = v || "";
    if (g.kind === "trails") {
      cell.textContent = v;
      if (v === "·") cell.classList.add("gap");
      if (g.path.includes(i)) cell.classList.add("selected");
      const found = g.found.findIndex((path) => path.includes(i));
      if (found >= 0) {
        cell.style.background = colors[found % colors.length];
        cell.style.color = "#17181a";
      }
    }
    if (g.kind === "crowns") {
      cell.style.background =
        colors[g.regions[i]] ||
        ["#f7956a", "#b8da71", "#b3bcca", "#7fa6d8", "#ed938a"][g.regions[i] - colors.length] ||
        "hsl(" + g.regions[i] * 137 + " 50% 70%)";
      if (v === 2) cell.innerHTML = icon(crown);
      else cell.textContent = v ? "×" : "";
    }
    if (g.kind === "patches") {
      const k = boxAt(i);
      if (k >= 0) {
        const color = colors[k % colors.length];
        cell.style.background = color + "36";
        const s = g.pieces[k];
        const border = "2px solid " + color;
        if (!s.includes(i - n)) cell.style.borderTop = border;
        if (!s.includes(i + n)) cell.style.borderBottom = border;
        if (i % n === 0 || !s.includes(i - 1)) cell.style.borderLeft = border;
        if (i % n === n - 1 || !s.includes(i + 1)) cell.style.borderRight = border;
      }
      if (g.labels[i]) {
        const [area, shape] = g.labels[i];
        cell.innerHTML = `<b class="${shape}">${area}</b>`;
        cell.setAttribute("aria-label", coordinate(i) + " " + shape + " area " + area);
      }
    }
    if (g.kind === "fusion") {
      if (!v) cell.classList.add("empty");
      else {
        cell.textContent = v === -1 ? "×2" : v;
        cell.style.background = v < 0 ? "#ffc45c" : colors[Math.log2(v) % colors.length];
        cell.style.color = "#17181a";
        if (i === selected) cell.style.boxShadow = "inset 0 0 0 4px #fff";
      }
    }
    if (g.kind === "circuit") {
      cell.textContent = g.labels[i] || "·";
      if (g.labels[i]) cell.classList.add("marked");
      if (i === g.path.at(-1)) cell.classList.add("head");
    }
    if (!cell.hasAttribute("aria-label"))
      cell.setAttribute("aria-label", coordinate(i) + " " + (cell.textContent || v || "empty"));
    board.append(cell);
  }
  if (g.links)
    for (const [i, j, eq] of g.links) {
      const edge = document.createElement("i");
      edge.textContent = eq ? "=" : "×";
      edge.className = i + 1 === j ? "east" : "south";
      board.children[i].append(edge);
    }
  if (g.walls) {
    let walls = "";
    for (const [i, j] of g.walls) {
      const x = i % n,
        y = Math.floor(i / n);
      walls += j === i + 1 ? `M${x + 1} ${y}v1` : `M${x} ${y + 1}h1`;
    }
    board.insertAdjacentHTML(
      "beforeend",
      icon(`<path d="${walls}" stroke="#e5e9ec" stroke-width=".066"/>` + line(g.path), n),
    );
  }
}
function tap(i) {
  const g = game;
  if (g.fixed?.includes(i)) return;
  if (paintable()) {
    const v = brush ?? (g.cells[i] + 1) % 3;
    if (g.cells[i] === v) return;
    g.cells[i] = v;
    renderGrid();
    const text = coordinate(i) + "=" + v;
    if (busy) queued.push(text);
    else move(text);
    return;
  }
  if (g.kind === "patches" && boxAt(i) >= 0) {
    move(coordinate(i));
    return;
  }
  if (selected !== null && g.kind !== "sudoku") {
    if (selected === i && g.kind === "fusion") {
      selected = null;
      renderGrid();
      return;
    }
    move(coordinate(selected) + ":" + coordinate(i));
    return;
  }
  if (g.kind === "fusion" && !g.cells[i]) return;
  selected = i;
  renderGrid();
}
function updateGesture(i) {
  if (!gesture || i == null || gesture.last === i) return;
  const g = game,
    n = g.size;
  if (g.kind === "trails") {
    if (g.cells[i] === "·" || gesture.trail.includes(i)) return;
    gesture.trail.push(i);
    board.children[i].classList.add("selected");
  } else if (g.kind === "circuit") {
    const diff = i - gesture.last;
    const step =
      diff === n
        ? "D"
        : diff === -n
          ? "U"
          : (i % n === 0 && diff === 1) || (i % n === n - 1 && diff === -1)
            ? null
            : diff === 1
              ? "R"
              : diff === -1
                ? "L"
                : null;
    if (
      !step ||
      gesture.route.length >= 150 ||
      g.walls.some(([a, b]) => a === Math.min(i, gesture.last) && b === Math.max(i, gesture.last))
    )
      return;
    gesture.route += step;
    const path = gesture.path;
    if (path.includes(i)) path.length = path.indexOf(i) + 1;
    else path.push(i);
    board
      .querySelector("polyline")
      .setAttribute(
        "points",
        path.map((j) => [(j % n) + 0.5, Math.floor(j / n) + 0.5].join(",")).join(" "),
      );
  } else if (g.kind === "patches") {
    const a = gesture.first;
    for (const cell of board.children) {
      const k = +cell.dataset.i,
        x = k % n,
        y = Math.floor(k / n);
      cell.classList.toggle(
        "preview",
        x >= Math.min(a % n, i % n) &&
          x <= Math.max(a % n, i % n) &&
          y >= Math.floor(Math.min(a, i) / n) &&
          y <= Math.floor(Math.max(a, i) / n),
      );
    }
  }
  gesture.last = i;
}
board.onpointerdown = (e) => {
  if (!game || game.outcome || game.kind === "five" || (busy && !paintable()) || !e.isPrimary) return;
  const target = e.target.closest("[data-i]");
  if (!target) return;
  board.setPointerCapture(e.pointerId);
  const i = +target.dataset.i;
  gesture = { first: i, last: game.path?.at(-1) ?? i, route: "", path: game.path?.slice() };
  if (game.kind === "trails") {
    gesture.trail = [];
    gesture.last = null;
  }
  updateGesture(i);
};
board.onpointermove = (e) => {
  if (!gesture || !e.isPrimary) return;
  const cell = document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-i]");
  if (cell) updateGesture(+cell.dataset.i);
};
board.onpointercancel = () => {
  gesture = null;
  if (game && !game.prompt && game.kind !== "five") renderGrid();
};
board.onpointerup = (e) => {
  if (!gesture || !e.isPrimary) return;
  const { first, last, route, trail } = gesture;
  gesture = null;
  if (trail) {
    if (trail.length) move(trail.map(coordinate).join(" "));
    return;
  }
  if (game.kind === "circuit") {
    if (route) move(route);
    else status("Move one square from the gold ring.");
    return;
  }
  if (first !== last && ["fusion", "patches"].includes(game.kind))
    move(coordinate(first) + ":" + coordinate(last));
  else tap(first);
};
window.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "Escape") {
    if (game?.replay) archiveMenu();
    else home();
    return;
  }
  if (!game || game.prompt || game.outcome || busy || gesture) return;
  if (game.kind === "five") {
    if (/^[a-z]$/i.test(e.key) || ["Enter", "Backspace"].includes(e.key)) {
      e.preventDefault();
      letter(e.key.length === 1 ? e.key.toUpperCase() : e.key);
    }
  } else if (e.key === "u") move("undo");
  else if (game.kind === "circuit") {
    const dir = { ArrowUp: "U", ArrowDown: "D", ArrowLeft: "L", ArrowRight: "R" }[e.key];
    if (dir) {
      e.preventDefault();
      move(dir);
    }
  } else if (game.kind === "sudoku" && /^[0-6]$/.test(e.key)) digit(e.key);
});
async function connect() {
  if (practice) {
    ticket = "local";
    return {};
  }
  const { DiscordSDK } = await import("./sdk.js");
  const client_id = document.documentElement.dataset.app;
  const sdk = new DiscordSDK(client_id, { disableConsoleLogOverride: true });
  await Promise.race([
    sdk.ready(),
    new Promise((_, reject) => setTimeout(() => reject(new Error("Discord did not connect.")), 8000)),
  ]);
  const { code } = await sdk.commands.authorize({
    client_id,
    response_type: "code",
    state: "",
    prompt: "none",
    scope: ["identify"],
  });
  const auth = await api("auth", { code, instance: sdk.instanceId });
  if (!(await sdk.commands.authenticate({ access_token: auth.access_token })))
    throw new Error("Discord didn't authorize this session.");
  ticket = auth.ticket;
  return "game" in auth ? { game: auth.game } : api("launch");
}
const connected = connect();
connected
  .then(({ game: kind }) => {
    if (page !== 0) return;
    if (kind && games[kind]) openGame(kind);
    else home();
  })
  .catch(() => error(new Error("Open boredom inside Discord to sign in."), () => location.reload()));
document.addEventListener("visibilitychange", async () => {
  if (document.hidden || !ticket || practice) return;
  try {
    const launch = await api("launch");
    if ("game" in launch) launch.game ? openGame(launch.game) : home();
  } catch {
    error(new Error("Reconnect to Discord to continue."), () => location.reload());
  }
});
