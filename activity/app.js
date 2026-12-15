import { options, preferences, change } from "./preferences.js";
const $ = (id) => document.getElementById(id);
const games = {
  binary: [
    "Binairo+",
    "Balance the sun and moon",
    "Use equal numbers of suns and moons in each row and column. No three in a row. = means match and × means opposite. Dots mark locked pieces.",
  ],
  crowns: [
    "Crowns",
    "One crown per region",
    "Place one crown in every colour, row and column. Crowns cannot touch, even diagonally.",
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
  binary: "Equal halves · No triples · = same · × opposite",
  crowns: "One crown per row, column and region",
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
const extras = {
  trails: [
    "Wend",
    "Trace hidden words",
    "Connect adjacent letters horizontally or vertically. Use every letter once. Gaps cannot be crossed.",
  ],
  ladder: [
    "Crossclimb",
    "Unscramble the ladder",
    "Unscramble each row. Neighbours differ by one letter. Type any answer, then press Enter.",
  ],
  link: ["Pinpoint", "Reveal the phrase", "Guess letters or the full category. You can miss eight times."],
};
const allGames = { ...games, ...extras };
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
function button(label, onclick, cls = "") {
  const b = document.createElement("button");
  b.textContent = label;
  b.onclick = onclick;
  b.className = cls;
  return b;
}
function duration(ms) {
  if (ms > 0 && ms < 1000) return "<1s";
  const s = Math.floor(ms / 1000);
  return [Math.floor(s / 60), s % 60].map((x) => String(x).padStart(2, "0")).join(":");
}
function show(view) {
  for (const id of ["home", "detail", "play", "history"]) $(id).hidden = id !== view;
  if (game && !game.outcome) pauseClock();
  game = gesture = held = null;
  $("error").hidden = true;
  $("results").hidden = true;
  $("results").replaceChildren();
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
      keepalive: action === "pause",
      headers: {
        "Content-Type": "application/json",
        ...(ticket ? { Authorization: "Bearer " + ticket } : {}),
      },
    });
    if (res.status === 401 || res.status === 403) throw new Error("Reopen boredom from your Discord server.");
    const data = await res.json();
    if (data.error) throw new Error(data.error);
    if (!res.ok && !data.kind) throw new Error("Could not load this puzzle.");
    return data;
  } finally {
    clearTimeout(timeout);
  }
}
let currentKind, historyData, chosenDay, cursor, held, keyboardFocus, prefs;
const titleOf = (kind) => allGames[kind][0];
const scoreText = (kind, row) => (kind === "five" ? row.guesses + "/6" : duration(row.elapsed_ms));
const back = () => document.querySelector("section:not([hidden]) .back")?.click();
const cog = icon(
  '<path d="M20 3v5m0 24v5M3 20h5m24 0h5M8 8l4 4m16 16 4 4M8 32l4-4m16-16 4-4" stroke="currentColor" stroke-width="6" stroke-linecap="round"/><circle cx="20" cy="20" r="11" fill="none" stroke="currentColor" stroke-width="6"/>',
);
function settings() {
  const kind = currentKind;
  sheet("Settings");
  preferences($("contents"), kind, kind && titleOf(kind), () => {
    if (game) {
      prefs = options(game.kind);
      render();
    } else if (!$("detail").hidden) describe();
  });
}
function sheet(title) {
  pauseClock();
  held = gesture = null;
  $("contents").replaceChildren();
  $("sheetTitle").textContent = title;
  $("sheet").showModal();
  $("sheet").scrollTop = 0;
}
for (const b of document.querySelectorAll(".settings")) {
  b.innerHTML = cog;
  b.title = "Settings (backtick)";
  b.onclick = settings;
}
$("done").onclick = $("close").onclick = () => $("sheet").close();
$("info").onclick = () => {
  if (!game) return;
  sheet(titleOf(game.kind));
  const rules = document.createElement("p");
  rules.textContent = allGames[game.kind][2];
  $("contents").append(rules);
  for (const text of instructions()) {
    const p = document.createElement("p");
    p.textContent = text;
    $("contents").append(p);
  }
  const note = document.createElement("p");
  note.className = "caption";
  note.textContent =
    game.kind === "five"
      ? "Only submitted guesses count. Take your time."
      : "Timing starts on your first move. Leaving the board or opening help or settings pauses it. After a minute without moves it pauses automatically.";
  $("contents").append(note);
  const shortcuts = document.createElement("p");
  shortcuts.textContent = "Esc goes back · Backtick opens settings · ? opens help";
  $("contents").append(shortcuts);
};
function portrait(alias, photos) {
  const holder = document.createElement("span");
  holder.className = "portrait";
  holder.setAttribute("aria-hidden", "true");
  holder.textContent = alias.slice(0, 1).toUpperCase();
  const photo = photos?.[alias];
  if (typeof photo === "string" && photo.startsWith("data:image/png;base64,")) {
    const img = new Image();
    img.alt = "";
    img.src = photo;
    img.onerror = () => img.remove();
    holder.append(img);
  }
  return holder;
}
async function showResults(kind) {
  const view = page;
  const container = $("results");
  try {
    const data = await api("results", { game: kind });
    if (view !== page || !data.rows.length) return;
    const header = document.createElement("h2");
    header.textContent = titleOf(kind) + " · Server results";
    container.replaceChildren(header);
    for (const row of data.rows) {
      const line = document.createElement("div");
      line.className = "rank" + (data.alias === row.alias ? " mine" : "");
      const position = document.createElement("span");
      position.textContent = "#" + row.rank;
      const name = document.createElement("b");
      name.textContent = row.alias;
      const result = document.createElement("span");
      result.textContent = scoreText(kind, row);
      line.append(position, portrait(row.alias, data.photos), name, result);
      container.append(line);
    }
    container.hidden = false;
  } catch {
    if (page === view) {
      container.replaceChildren(button("Retry server results", () => showResults(kind)));
      container.hidden = false;
    }
  }
}
for (const [kind, [name, subtitle]] of Object.entries(allGames)) {
  const b = button("", () => details(kind), "game");
  b.innerHTML =
    (icons[kind] ? icon(icons[kind]) : "") +
    "<span><strong>" +
    name +
    "</strong><small>" +
    subtitle +
    '</small></span><span class="status" id="mark-' +
    kind +
    '"></span>';
  $(games[kind] ? "games" : "extras").append(b);
}
function progress(snap) {
  snapshot = snap;
  $("count").textContent =
    Object.values(snap.attempts).filter((x) => x.status === "won").length + "/7 solved";
  $("player").textContent = practice ? "Practice" : "@" + snap.alias;
  for (const kind in games) {
    const a = snap.attempts[kind];
    $("mark-" + kind).textContent =
      a?.status === "won"
        ? "✓ " + scoreText(kind, a)
        : { lost: "6/6", started: a?.resumable || practice ? "Resume" : "Closed", abandoned: "Closed" }[
            a?.status
          ] || "Play";
  }
}
async function home() {
  currentKind = null;
  const view = show("home");
  try {
    await connected;
    const snap = await api("scores");
    if (page === view) progress(snap);
  } catch (e) {
    if (view === page) error(e, home);
  }
}
function describe() {
  const kind = currentKind;
  const a = snapshot?.attempts[kind];
  $("name").textContent = titleOf(kind);
  $("emblem").innerHTML = icons[kind] ? icon(icons[kind]) : "";
  $("emblem").hidden = !icons[kind];
  $("goal").textContent = allGames[kind][1];
  $("description").textContent = allGames[kind][2];
  $("daily").hidden = !games[kind];
  $("daily").textContent =
    a?.status === "won" || a?.status === "lost"
      ? a.status === "lost"
        ? "Out of guesses"
        : "Solved · " + scoreText(kind, a)
      : a?.status === "started"
        ? "Resume puzzle"
        : practice
          ? "Play practice puzzle"
          : "Play today’s puzzle";
  $("daily").disabled = !!a && !a.resumable && !practice;
  if ($("daily").disabled && a.status === "started") $("daily").textContent = "Attempt closed";
  $("dailyInfo").textContent = $("daily").disabled
    ? "Today’s attempt is closed. Play a past puzzle in the archive."
    : !games[kind]
      ? "Choose a date for an unranked remix."
      : (practice ? "Practice · " : "One daily attempt · ") +
        (kind === "five" ? "Six guesses, no clock" : "Timing starts on your first move");
}
function details(kind) {
  const view = show("detail");
  currentKind = kind;
  describe();
  connected
    .then(() => api("scores"))
    .then((snap) => {
      if (page === view) {
        progress(snap);
        describe();
      }
    })
    .catch((e) => {
      if (page === view) error(e, () => details(kind));
    });
}
$("daily").onclick = () => openGame(currentKind);
$("archive").onclick = $("past").onclick = () => archiveMenu(currentKind);
document.querySelector("#detail .back").onclick = home;
document.querySelector("#history .back").onclick = () => details(currentKind);
const formatDay = (stamp, options) =>
  new Date(stamp + "T12:00Z").toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });

async function archiveMenu(kind) {
  currentKind = kind;
  $("historyTitle").textContent = titleOf(kind) + " archive";
  $("archiveHint").textContent =
    kind === "five"
      ? "Historical Wordle answers · Select a date to play unranked"
      : "Choose a date · Unranked remixes · Pacific time";
  const view = show("history");
  game = gesture = null;
  $("chosen").textContent = "Loading…";
  $("calendar").replaceChildren();

  $("months").hidden = true;
  try {
    await connected;
    const data = await api("calendar");
    if (view !== page) return;
    historyData = data;
    const dates = Object.keys(data.dates).filter((day) => data.dates[day].includes(kind));
    if (!dates.length) {
      $("chosen").textContent = "No past puzzles stored yet.";
      return;
    }
    if (!dates.includes(chosenDay)) chosenDay = dates.at(-1);
    const months = [...new Set(dates.map((day) => day.slice(0, 7)))];
    $("month").replaceChildren();
    for (const m of months) {
      $("month").add(new Option(formatDay(m + "-01", { month: "long", year: "numeric" }), m));
    }
    $("month").value = chosenDay.slice(0, 7);
    $("months").hidden = false;
    drawMonth();
  } catch (e) {
    if (page === view) error(e, () => archiveMenu(kind));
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
    const day = button(d, () => {
      chosenDay = stamp;
      openGame(currentKind, stamp);
    });
    if (d === 1) day.style.gridColumnStart = String(offset + 1);
    day.dataset.day = stamp;
    day.setAttribute("aria-label", stamp);
    day.disabled = !historyData.dates[stamp]?.includes(currentKind);
    if (stamp === chosenDay) day.setAttribute("aria-current", "date");
    grid.append(day);
  }
  $("chosen").textContent = matchMedia("(pointer: coarse)").matches
    ? "Tap a highlighted date to play."
    : "Pick a date to play · [ and ] change month";
}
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
  game.prompt.forEach((text, i) => {
    const row = document.createElement("div");
    row.textContent = text;
    if (game.kind === "ladder") {
      if (prefs.initial && !game.solved[i]) row.textContent += "  ·  " + game.initials[i] + "…";
      if (game.solved[i]) row.classList.add("found");
      if (prefs.edges && game.solved[i] && game.solved[i - 1]) row.classList.add("linked");
    }
    board.append(row);
  });
  if (game.outcome) return;
  const form = document.createElement("form");
  const input = document.createElement("input");
  input.placeholder = game.kind === "link" ? "Letter or category" : "Enter a word";
  input.setAttribute("aria-label", input.placeholder);
  input.maxLength = game.kind === "link" ? 120 : 18;
  input.autocomplete = "off";
  input.value = word;
  input.oninput = () => {
    word = input.value;
  };
  const submit = button("Guess", null, "action");
  form.onsubmit = (e) => {
    e.preventDefault();
    if (input.value && !busy) move(input.value);
  };
  form.append(input, submit);
  $("controls").append(form);
  if (prefs.keyboard) keyboard();
  if (!$("sheet").open && !matchMedia("(pointer: coarse)").matches) input.focus({ preventScroll: true });
}
function tick() {
  if (!game) return;
  const el = $("metric");
  if (game.kind === "five") {
    el.textContent = game.guesses.length + "/6 guesses";
    return;
  }
  const delta = game.running ? Math.max(0, performance.now() - startTime) : 0;
  el.textContent = !prefs.timer
    ? ""
    : duration(game.elapsed + Math.min(60000, delta)) +
      (!game.outcome && game.elapsed + delta > 0 && (!game.running || delta >= 60000) ? " Ⅱ" : "");
}
setInterval(tick, 250);
const identity = (g) => ({ game: g.kind, revision: g.revision, day: g.day, replay: g.replay });
function beginGesture() {
  if (game.kind === "five" || busy || (game.running && performance.now() - startTime < 60000)) return;
  if (game.running) game.elapsed += 60000;
  game.running = true;
  startTime = performance.now();
  api("begin", identity(game)).catch(() => {});
}
async function hint() {
  const view = page;
  if (!game?.replay || !games[game.kind] || busy || game.outcome) return;
  try {
    const data = await api("hint", identity(game));
    if (page === view && data.hint) status(data.hint);
  } catch (e) {
    if (page === view) status("No hint available for this position.");
  }
}
function pauseClock() {
  if (!game || game.outcome || game.kind === "five") return;
  if (game.running) {
    game.elapsed += Math.min(60000, performance.now() - startTime);
    game.running = false;
    tick();
  }
  api("pause", identity(game)).catch(() => {});
}
async function openGame(kind, day = null) {
  const view = show("play");
  currentKind = kind;
  prefs = options(kind);
  selected = null;
  word = "";
  board.classList.remove("counting", "pastel");
  busy = keyboardFocus = false;
  brush = null;
  queued = [];
  board.replaceChildren();
  board.className = kind;
  $("title").textContent = titleOf(kind);
  $("remix").hidden = !day;
  $("remix").textContent = day
    ? formatDay(day, { day: "numeric", month: "short", year: "numeric" }) + " · Unranked"
    : "";
  $("past").hidden = !!day;
  document.querySelector("#play .back").onclick = () => (day ? archiveMenu(kind) : details(kind));
  $("controls").replaceChildren();
  $("shortcuts").replaceChildren();
  $("metric").textContent = "";
  status("Opening puzzle…");
  try {
    await connected;
    if (page !== view) return;
    const state = await api(day ? "replay" : "open", { game: kind, day });
    if (view !== page) return;
    game = state;
    startTime = performance.now();
    cursor =
      game.path?.at(-1) ??
      game.cells?.findIndex((v, i) => v !== "·" && !game.fixed?.includes(i) && (kind !== "fusion" || v)) ??
      0;
    if (cursor < 0) cursor = 0;
    render();
  } catch (e) {
    if (page === view) error(e, () => details(kind));
  }
}
async function move(text) {
  if (!game || game.outcome) return;
  if (busy) {
    if (game.guesses || game.prompt) return;
    queued.push({ text, prefs });
    return;
  }
  const view = page;
  busy = true;
  let config = prefs;
  try {
    while (text) {
      const state = await api("move", { ...identity(game), move: text, options: config });
      if (view !== page) {
        if (state.running) api("pause", identity(state)).catch(() => {});
        return;
      }
      if (!state.outcome && queued.length) {
        game.revision = state.revision;
        const next = queued.shift();
        text = next.text;
        config = next.prefs;
        // Combine strokes but never concatenate a command with another move.
        if (/^[A-P]\d+=\d$/.test(text)) {
          while (queued[0]?.prefs === config && text.length < 150 && /^[A-P]\d+=\d$/.test(queued[0].text))
            text += " " + queued.shift().text;
        }
        continue;
      }
      if (state.guesses?.length > game.guesses?.length || game.prompt) word = "";
      if (state.outcome) held = gesture = null;
      game = state;
      if (state.kind === "circuit") cursor = state.path.at(-1);
      startTime = performance.now();
      busy = false;
      if (document.hidden || $("sheet").open) pauseClock();
      render();
      break;
    }
  } catch (e) {
    if (view === page) {
      busy = false;
      queued = [];
      error(e, game.replay ? () => archiveMenu(game.kind) : () => openGame(game.kind));
    }
  }
}
function status(text, style = "") {
  $("message").className = style;
  $("message").textContent = text;
}
function instructions() {
  const kind = game.kind;
  const grid = !game.guesses && !game.prompt;
  const pair = kind === "binary" ? ["sun", "moon"] : ["exclude", "crown"];
  if (prefs.reverse) pair.reverse();
  const actions = {
    binary: "1 Sun · 2 Moon · 0 Erase · C Check",
    crowns: "1 Exclude · 2 Crown · 0 Erase · C Check",
    circuit: "Move to trace · Backspace trims the path",
    sudoku: "1–6 Enter digit · M Pencil · C Check · 0 Erase",
    fusion: "Space selects a tile and then a destination",
    patches: "Space selects opposite corners or removes a box",
    trails: "Space selects letters · Backspace trims the path",
    five: "Type your guess · Enter submits · Backspace erases",
    ladder: "Type an unscrambled word · Enter submits",
    link: "Type a letter or a phrase · Enter submits",
  };
  const rows = [];
  if (paintable())
    rows.push(
      matchMedia("(pointer: coarse)").matches
        ? "Tap to cycle or choose a tool below."
        : "Left: " + pair[0] + " · Right: " + pair[1] + " · Repeat to erase",
    );
  if (grid) rows.push("Arrow keys or H J K L to move · U Undo");
  rows.push(actions[kind]);
  if (prefs.counts) rows.push("Gold numbers show suns left. Blue numbers show moons left.");
  if (prefs.hold)
    rows.push(
      kind === "trails" ? "Hold Space and move to trace." : "Hold a number or Space while moving to paint.",
    );
  return rows;
}
function render() {
  const { kind, outcome } = game;
  if (game.record) {
    $("remix").hidden = false;
    $("remix").textContent =
      "Wordle #" +
      game.record.number +
      " · " +
      formatDay(game.record.day, { day: "numeric", month: "short", year: "numeric" }) +
      (game.replay ? " · Unranked" : "");
  }
  board.style.setProperty("--n", game.size);
  board.style.setProperty(
    "--scale",
    { Compact: "292px", Medium: "380px", Large: "580px" }[prefs.scale] || "470px",
  );
  $("controls").replaceChildren();
  $("shortcuts").replaceChildren();
  board.classList.toggle("textStyle", prefs.style === "Text");
  tick();
  if (game.prompt) renderWords();
  else if (kind === "five") renderFive();
  else renderGrid();
  if (outcome) {
    if (!game.replay && !practice && game.saved && !$("results").hasChildNodes()) showResults(kind);
    const score = kind === "five" ? game.guesses.length + "/6 guesses" : duration(game.elapsed);
    status(
      game.result + " · " + score + (!game.replay && !practice && !game.saved ? " · Save pending" : ""),
      outcome === "won" ? "good" : "warn",
    );
    controls(
      game.replay
        ? [
            ["Play again", () => openGame(kind, game.day)],
            ["Calendar", () => archiveMenu(kind), "action"],
          ]
        : [
            ["All games", home, "action"],
            ...(!game.saved && !practice ? [["Retry save", () => openGame(kind)]] : []),
          ],
    );
    return;
  }
  if (kind === "trails") {
    const summary = document.createElement("div");
    summary.className = "trail-words";
    summary.textContent = game.words
      .map((w, i) => (prefs.starts && w.startsWith("·") ? game.starts[i] + w.slice(1) : w))
      .join("  ");
    if (prefs.trace && game.path.length)
      summary.textContent += "  → " + game.path.map((i) => game.cells[i]).join("");
    $("controls").append(summary);
  }
  const rows = instructions();
  const line = paintable() ? rows.shift() : tips[kind] || allGames[kind][1];
  status(game.note || line, game.note ? "warn" : "");
  if (prefs.keys && prefs.controls && !matchMedia("(pointer: coarse)").matches)
    $("shortcuts").textContent = rows.slice(0, 2).join("\n");
  if (game.prompt) return;
  if (kind === "five") {
    if (prefs.keyboard) keyboard();
    else if (matchMedia("(pointer: coarse)").matches) {
      const input = document.createElement("input");
      input.type = "text";
      input.maxLength = 5;
      input.autocomplete = "off";
      input.placeholder = "Type guess";
      input.setAttribute("aria-label", "Five-letter guess");
      input.value = word;
      input.oninput = () => {
        word = input.value
          .toUpperCase()
          .replace(/[^A-Z]/g, "")
          .slice(0, 5);
        input.value = word;
        renderFive();
      };
      const form = document.createElement("form");
      form.onsubmit = (e) => {
        e.preventDefault();
        letter("Enter");
      };
      form.append(input, button("Guess", null, "action"));
      $("controls").append(form);
    }
    if (game.replay && prefs.controls) controls([["Hint", hint]]);
    return;
  }
  if (!prefs.controls && !matchMedia("(pointer: coarse)").matches) return;
  const tools = [];
  if (game.replay && games[kind]) tools.push(["Hint", hint]);
  if (kind === "sudoku") {
    controls([...Array(6)].map((_, i) => [String(i + 1), () => digit(i + 1)]));
    tools.push(
      [prefs.notes ? "Pencil ✓" : "Pencil", pencil, prefs.notes ? "action" : ""],
      ["Erase", () => digit(0)],
    );
  }
  if (paintable()) {
    const set = pieces[prefs.pieces] || pieces.Sky;
    const labels =
      kind === "binary"
        ? ["Erase", set[0] + " Sun", set[1] + " Moon"]
        : ["Erase", "× Exclude", set[2] + " Crown"];
    controls(
      [1, 2, 0].map((v) => [
        labels[v],
        () => {
          brush = brush === v ? null : v;
          render();
        },
        brush === v ? "action" : "",
      ]),
    );
    if (brush !== null) status("Painting · Select the same tool to release");
  }
  if (kind === "sudoku" || paintable()) tools.push(["Check", () => move("check")]);
  tools.push(["↶ Undo", () => move("undo")]);
  controls(tools);
  const undo = $("controls").lastElementChild.lastElementChild;
  undo.disabled = !game.undo && !busy;
  undo.setAttribute("aria-label", "Undo");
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
      cell.textContent = value && prefs.brackets && row?.[1][i] === 1 ? "[" + value + "]" : value || "";
      board.append(cell);
    }
}
function letter(key) {
  if (!game || game.outcome || busy) return;
  if (game.prompt) {
    const input = $("controls").querySelector("input");
    if (key === "Enter") input.form.requestSubmit();
    else {
      input.value = (key === "Backspace" ? input.value.slice(0, -1) : input.value + key).slice(
        0,
        input.maxLength,
      );
      word = input.value;
    }
    return;
  }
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
  for (const [guess, feedback] of game.guesses || [])
    [...guess].forEach((v, i) => (marks[v] = Math.max(marks[v] ?? 0, feedback[i])));
  for (const keys of ["QWERTYUIOP", "ASDFGHJKL", "!ZXCVBNM<"]) {
    const row = document.createElement("div");
    row.className = keys[0] === "A" ? "keys middle" : "keys";
    for (const key of keys) {
      const name = key === "!" ? "Enter" : key === "<" ? "Backspace" : key;
      const b = button(
        key === "<" ? "⌫" : name,
        () => letter(name),
        name.length > 1 ? "wide" : prefs.keymarks && key in marks ? "mark" + marks[key] : "",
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
  if (selected === null && !keyboardFocus) {
    status("Pick a square first");
    return;
  }
  write(selected ?? cursor, value);
}
function paintable() {
  return game.kind === "binary" || game.kind === "crowns";
}
function line(path) {
  const points = path.map((i) => `${(i % game.size) + 0.5},${Math.floor(i / game.size) + 0.5}`).join(" ");
  return `<polyline points="${points}" stroke="#90dfae" stroke-width=".15" fill="none" stroke-linejoin="round" stroke-linecap="round"/>`;
}
function pencil() {
  change("sudoku", "notes", !prefs.notes);
  prefs = options("sudoku");
  render();
}
function binaryErrors(g) {
  const bad = new Set(g.checked);
  const n = g.size;
  if (prefs.relations)
    for (const [a, b, same] of g.links) {
      if (g.cells[a] && g.cells[b] && (g.cells[a] === g.cells[b]) !== same) {
        bad.add(a);
        bad.add(b);
      }
    }
  for (let j = 0; j < n; j++) {
    for (const vertical of [false, true]) {
      const ids = Array.from({ length: n }, (_, k) => (vertical ? k * n + j : j * n + k));
      for (const v of [1, 2]) {
        const filled = ids.filter((k) => g.cells[k] === v);
        if (prefs.balance && filled.length > n / 2) filled.forEach((i) => bad.add(i));
        if (prefs.triples)
          for (let i = 2; i < n; i++) {
            const three = ids.slice(i - 2, i + 1);
            if (three.every((k) => g.cells[k] === v)) three.forEach((k) => bad.add(k));
          }
      }
    }
  }
  return bad;
}
const pieces = {
  Sky: ["☀", "☾", "♛"],
  Tiles: ["■", "□", "◆"],
  Digits: ["1", "2", "Q"],
  Ink: ["●", "○", "★"],
  "X / O": ["X", "O", "♕"],
};
function decorate(cell, i) {
  const g = game,
    n = g.size,
    v = g.cells[i],
    x = i % n,
    y = Math.floor(i / n);
  const cur = selected ?? cursor;
  if (keyboardFocus && cursor === i && !g.outcome) cell.classList.add("cursor");
  if (prefs.coords) {
    const tag = document.createElement("span");
    tag.className = "coord";
    tag.textContent = coordinate(i);
    cell.append(tag);
  }
  if (g.kind === "binary" && prefs.counts && (x === n - 1 || y === n - 1)) {
    for (const col of [false, true]) {
      if (col ? y !== n - 1 : x !== n - 1) continue;
      const values = Array.from({ length: n }, (_, j) => g.cells[col ? j * n + x : y * n + j]);
      const badge = document.createElement("span");
      badge.className = "counter " + (col ? "below" : "beside");
      const counts = [1, 2].map((symbol) => n / 2 - values.filter((u) => u === symbol).length);
      badge.innerHTML = "<span>" + counts[0] + "</span><span>" + counts[1] + "</span>";
      badge.title = counts[0] + " suns and " + counts[1] + " moons left";
      cell.append(badge);
    }
  }
  if (g.kind === "sudoku") {
    if (!v && g.pencil?.[i]?.length) {
      const notes = document.createElement("span");
      notes.className = "notes";
      for (let k = 1; k <= 6; k++)
        notes.append(
          Object.assign(document.createElement("span"), { textContent: g.pencil[i].includes(k) ? k : "" }),
        );
      cell.append(notes);
    }
    if (prefs.peers && (x === cur % n || y === Math.floor(cur / n))) cell.classList.add("peer");
    if (prefs.matches && v && v === g.cells[cur]) cell.classList.add("matching");
  }
  if (g.kind === "crowns") {
    if (prefs.regions) {
      const tag = document.createElement("span");
      tag.className = "region";
      tag.textContent = String.fromCharCode(65 + g.regions[i]);
      cell.append(tag);
    }
    if (
      prefs.exclude &&
      !v &&
      g.cells.some(
        (u, k) =>
          u === 2 &&
          (g.regions[k] === g.regions[i] ||
            k % n === x ||
            Math.floor(k / n) === y ||
            Math.max(Math.abs((k % n) - x), Math.abs(Math.floor(k / n) - y)) <= 1),
      )
    ) {
      cell.classList.add("excluded");
    }
  }
  if (
    g.kind === "fusion" &&
    prefs.targets &&
    selected !== null &&
    v &&
    (v === g.cells[selected] || v === -1 || g.cells[selected] === -1) &&
    Math.abs((selected % n) - x) + Math.abs(Math.floor(selected / n) - y) === 1
  )
    cell.classList.add("target");
  if (g.kind === "circuit" && prefs.next && g.labels[i] === 1 + g.path.filter((k) => g.labels[k]).length)
    cell.classList.add("target");
}
function renderGrid() {
  const g = game,
    n = g.size;
  board.replaceChildren();
  const errors = g.kind === "binary" ? binaryErrors(g) : new Set(prefs.conflicts ? g.errors : g.checked);
  board.classList.toggle("counting", !!prefs.counts);
  board.classList.toggle("pastel", prefs.contrast === "Pastel");
  const symbols = pieces[prefs.pieces] || pieces.Sky;
  const useSvg = prefs.style !== "Text" && prefs.pieces === "Sky";
  for (let i = 0; i < n * n; i++) {
    const cell = document.createElement("div");
    const v = g.cells[i];
    cell.className = "cell";
    cell.dataset.i = i;
    cell.dataset.v = v;
    if (g.fixed?.includes(i)) cell.classList.add("fixed");
    if (errors.has(i)) cell.classList.add("bad");
    if (i === selected) cell.classList.add("selected");
    if (g.kind === "binary" && v) cell.innerHTML = useSvg ? icon(v === 1 ? sun : moon) : symbols[v - 1];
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
      if (v === 2) cell.innerHTML = useSvg ? icon(crown) : symbols[2];
      else cell.textContent = v ? "×" : "";
    }
    if (g.kind === "patches") {
      const k = boxAt(i);
      if (k >= 0) {
        const color = colors[k % colors.length];
        if (prefs.fill) cell.style.background = color + "36";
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
        cell.style.background = !prefs.colours
          ? "#d6dce2"
          : v < 0
            ? "#ffc45c"
            : colors[Math.log2(v) % colors.length];
        cell.style.color = "#17181a";
        if (i === selected) cell.style.boxShadow = "inset 0 0 0 4px #fff";
      }
    }
    if (g.kind === "circuit") {
      cell.textContent = g.labels[i] || (prefs.dots ? "·" : "");
      if (g.labels[i]) cell.classList.add("marked");
      if (i === g.path.at(-1)) cell.classList.add("head");
    }
    if (!cell.hasAttribute("aria-label"))
      cell.setAttribute("aria-label", coordinate(i) + " " + (cell.textContent || v || "empty"));
    if (paintable())
      cell.setAttribute(
        "aria-label",
        coordinate(i) +
          " " +
          (g.kind === "binary" ? ["empty", "sun", "moon"] : ["empty", "excluded", "crown"])[v],
      );
    if (g.fixed?.includes(i)) cell.setAttribute("aria-label", cell.getAttribute("aria-label") + " fixed");
    decorate(cell, i);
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
function write(i, v) {
  if (game.fixed?.includes(i)) return;
  if (!prefs.notes && !game.pencil?.[i]?.length && game.cells[i] === v) return;
  if (!prefs.notes || !v) game.cells[i] = v;
  renderGrid();
  move(coordinate(i) + "=" + v);
}
function tap(i) {
  const g = game;
  if (g.fixed?.includes(i)) return;
  if (paintable()) {
    const value = brush ?? (g.cells[i] + (prefs.reverse ? 2 : 1)) % 3;
    write(i, value);
    return;
  }
  if (g.kind === "trails") {
    move(coordinate(i));
    return;
  }
  if (g.kind === "patches" && boxAt(i) >= 0) {
    selected = null;
    move(coordinate(i));
    return;
  }
  if (selected !== null && g.kind !== "sudoku") {
    const first = selected;
    selected = null;
    if (first !== i || g.kind !== "fusion") move(coordinate(first) + ":" + coordinate(i));
    renderGrid();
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
  if ("paint" in gesture) {
    if (!prefs.paint || g.fixed.includes(i) || gesture.visited.has(i)) return;
    gesture.visited.add(i);
    if (gesture.paint && prefs.empty && g.cells[i]) return;
    write(i, gesture.paint);
  } else if (g.kind === "trails") {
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
    if (path.includes(i)) {
      if (!prefs.trim) {
        gesture.route = gesture.route.slice(0, -1);
        return;
      }
      path.length = path.indexOf(i) + 1;
    } else path.push(i);
    board
      .querySelector("polyline")
      .setAttribute("points", path.map((j) => [(j % n) + 0.5, Math.floor(j / n) + 0.5].join(",")).join(" "));
  } else if (g.kind === "patches") {
    const a = gesture.first;
    if (prefs.area) {
      const w = 1 + Math.abs((a % n) - (i % n)),
        h = 1 + Math.abs(Math.floor(a / n) - Math.floor(i / n));
      status(w + " × " + h + " · Area " + w * h);
    }
    if (!prefs.preview) {
      gesture.last = i;
      return;
    }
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
board.oncontextmenu = (e) => {
  if (game && !game.prompt) e.preventDefault();
};
board.onpointerdown = (e) => {
  if (!game || game.outcome || game.kind === "five" || !e.isPrimary || ![0, 2].includes(e.button)) return;
  const cell = e.target.closest("[data-i]");
  if (!cell) return;
  e.preventDefault();
  const i = +cell.dataset.i;
  keyboardFocus = false;
  cursor = i;
  if (game.fixed?.includes(i)) {
    status("Fixed clue · choose an empty square");
    return;
  }
  if (e.button === 2 && !paintable()) {
    if (game.kind === "sudoku") {
      selected = i;
      write(i, 0);
    } else if (selected !== null) {
      selected = null;
      renderGrid();
    } else if (game.kind === "patches" && boxAt(i) >= 0) tap(i);
    else if (game.undo) move("undo");
    return;
  }
  if (["circuit", "trails", "patches", "fusion"].includes(game.kind)) beginGesture();
  board.setPointerCapture(e.pointerId);
  gesture = { first: i, last: game.path?.at(-1) ?? i, route: "", path: game.path?.slice() };
  if (paintable()) {
    const direct = e.pointerType === "mouse" || e.button === 2;
    const v = (e.button === 2) !== prefs.reverse ? 2 : 1;
    const paint =
      brush !== null && e.button !== 2
        ? brush
        : direct
          ? game.cells[i] === v
            ? 0
            : v
          : (game.cells[i] + (prefs.reverse ? 2 : 1)) % 3;
    Object.assign(gesture, { paint, visited: new Set([i]) });
    write(i, paint);
    return;
  }
  if (game.kind === "sudoku") {
    if (selected === i && !prefs.notes) {
      const paint = (game.cells[i] + (prefs.reverse ? 6 : 1)) % 7;
      Object.assign(gesture, { paint, visited: new Set([i]) });
      write(i, paint);
    } else {
      selected = i;
      if (game.cells[i] && !prefs.notes)
        Object.assign(gesture, { paint: game.cells[i], visited: new Set([i]) });
      renderGrid();
    }
    return;
  }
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
  if (paintable() || game.kind === "sudoku") return;
  if (trail) {
    if (trail.length) move(trail.map(coordinate).join(" "));
    return;
  }
  if (game.kind === "circuit") {
    if (route) move(route);
    else {
      status("Start at the gold ring and move one square.");
      renderGrid();
    }
    return;
  }
  if (first !== last && ["fusion", "patches"].includes(game.kind)) {
    selected = null;
    move(coordinate(first) + ":" + coordinate(last));
  } else tap(first);
};
const directions = {
  ArrowUp: "U",
  ArrowDown: "D",
  ArrowLeft: "L",
  ArrowRight: "R",
  h: "L",
  j: "D",
  k: "U",
  l: "R",
};
// Move between menu items and dates without interfering with native selects or text inputs.
function navigate(event) {
  const key = event.key;
  if (event.target.matches("input,select")) return;
  const view = document.querySelector("section:not([hidden])").id;
  const shortcuts = {
    detail: { a: "archive" },
    history: { "[": "prev", "]": "next" },
  };
  if (view === "home" && /^[1-7]$/.test(key)) {
    event.preventDefault();
    $("games").children[Number(key) - 1].click();
    return;
  }
  const action = shortcuts[view]?.[key];
  if (action && !$(action).hidden) {
    event.preventDefault();
    $(action).click();
    return;
  }
  const list = {
    home: "#games button,#extras button",
    detail: "#daily,.choices button",
    history: "#calendar button",
  }[view];
  if (!list) return;
  const items = [...document.querySelectorAll(list)].filter((el) => !el.disabled && !el.hidden);
  if (!items.length) return;
  const direction = directions[key];
  if (!direction) {
    if (key === "Enter" && event.target === document.body && view === "detail") items[0].click();
    return;
  }
  event.preventDefault();
  const i = items.indexOf(event.target);
  if (i === -1) {
    (items.find((b) => b.hasAttribute("aria-current")) || items[0]).focus();
    return;
  }
  if (view === "history") {
    const target = new Date(event.target.dataset.day + "T00:00Z");
    target.setUTCDate(target.getUTCDate() + { L: -1, R: 1, U: -7, D: 7 }[direction]);
    const date = target.toISOString().slice(0, 10);
    const day = items.find((b) => b.dataset.day === date);
    if (day) day.focus();
    return;
  }
  const cols =
    view === "home" ? getComputedStyle(items[i].parentElement).gridTemplateColumns.split(" ").length : 1;
  items[Math.max(0, Math.min(items.length - 1, i + { L: -1, R: 1, U: -cols, D: cols }[direction]))].focus();
}
function step(dir) {
  const n = game.size;
  if (game.kind === "circuit") {
    move(dir);
    return;
  }
  const next = cursor + { L: -1, R: 1, U: -n, D: n }[dir];
  if (next < 0 || next >= n * n || Math.abs((next % n) - (cursor % n)) > 1) return;
  cursor = next;
  if (game.kind === "sudoku") selected = cursor;
  if (held) {
    if (game.kind === "trails") tap(cursor);
    else if ((!prefs.empty || !game.cells[cursor] || !held.value) && !held.used.has(cursor)) {
      held.used.add(cursor);
      write(cursor, held.value);
    }
  }
  renderGrid();
}
window.addEventListener("keyup", (e) => {
  if (held?.key === e.key) held = null;
});
window.addEventListener("blur", () => {
  held = gesture = null;
  pauseClock();
});
window.addEventListener("pagehide", pauseClock);
window.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey || $("sheet").open) return;
  const key = e.key;
  if (key === "Escape") {
    if (game && brush !== null) {
      brush = null;
      render();
      return;
    }
    if (selected !== null && game && ["patches", "fusion"].includes(game.kind)) {
      selected = null;
      renderGrid();
    } else back();
    return;
  }
  if (key === "`") {
    e.preventDefault();
    settings();
    return;
  }
  if (key === "?" && game) {
    e.preventDefault();
    $("info").click();
    return;
  }
  if (!game) return navigate(e);
  if (game.prompt || game.outcome || gesture || e.target.matches("input,select")) return;
  if (game.replay && (key === "I" || (key === "i" && game.kind !== "five"))) {
    hint();
    return;
  }
  if (key === "Tab") {
    keyboardFocus = false;
    return;
  }
  if (["Enter", " "].includes(key) && e.target.matches("button:focus-visible") && !keyboardFocus) return;
  if (game.kind === "five") {
    if (/^[a-z]$/i.test(key) || ["Enter", "Backspace"].includes(key)) {
      e.preventDefault();
      letter(key.length === 1 ? key.toUpperCase() : key);
    }
    return;
  }
  const dir = directions[key];
  if (
    !dir &&
    !["u", "c", "m", " ", "Enter", "Backspace", "Delete", "q", "a", "p"].includes(key) &&
    !/^[0-6]$/.test(key)
  )
    return;
  e.preventDefault();
  keyboardFocus = true;
  if (dir) {
    step(dir);
    return;
  }
  if (key === "q") {
    home();
    return;
  }
  if (key === "a") {
    archiveMenu(game.kind);
    return;
  }
  if (key === "p") {
    change(game.kind, "style", prefs.style === "Text" ? "Pixel art" : "Text");
    prefs = options(game.kind);
    render();
    return;
  }
  if (key === "u") {
    selected = null;
    move("undo");
    return;
  }
  if (key === "m" && game.kind === "sudoku") {
    pencil();
    return;
  }
  if (key === "c" && (paintable() || game.kind === "sudoku")) {
    move("check");
    return;
  }
  if (e.repeat && held) return;
  const erase = key === "Backspace" || key === "Delete";
  const select = key === " " || key === "Enter";
  if (paintable() || game.kind === "sudoku") {
    const max = paintable() ? 2 : 6;
    const value = erase
      ? 0
      : select
        ? (game.cells[cursor] + (prefs.reverse ? max : 1)) % (max + 1)
        : Number(key);
    if (!Number.isInteger(value) || value > max) return;
    if (prefs.hold) held = { key, value, used: new Set([cursor]) };
    if (game.kind === "sudoku") selected = cursor;
    write(cursor, value);
  } else if (erase) {
    if (selected !== null) {
      selected = null;
      renderGrid();
    } else move("undo");
  } else if (select && game.kind !== "circuit") {
    if (prefs.hold && game.kind === "trails") held = { key };
    tap(cursor);
  }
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
  if (document.hidden) {
    pauseClock();
    return;
  }
  if (!ticket || practice) return;
  try {
    const launch = await api("launch");
    if ("game" in launch) launch.game ? openGame(launch.game) : home();
  } catch {
    error(new Error("Reconnect to Discord to continue."), () => location.reload());
  }
});
