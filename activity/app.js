import { bindLadder, reorderWithSwaps } from "./ladder.js";
import * as fusion from "./fusion.js";
import { extendPath, zipRoute } from "./trace.js";
import { options, preferences, change } from "./preferences.js";
import { DiscordSDK } from "./sdk.js";
const appId = document.documentElement.dataset.app;
const practice = appId === "practice";
let earlySdk = null,
  earlySdkError = null;
if (!practice) {
  try {
    earlySdk = new DiscordSDK(appId);
  } catch (e) {
    earlySdkError = e;
  }
}
const touch = matchMedia("(pointer: coarse)");
const $ = (id) => document.getElementById(id);
const games = {
  binary: [
    "Tango",
    "Balance the sun and moon",
    "Use equal numbers of suns and moons in each row and column. No three in a row. = means match and × means opposite. Dots mark locked pieces.",
  ],
  crowns: [
    "Queens",
    "One crown per region",
    "Place one crown in every colour, row and column. Queens cannot touch, even diagonally.",
  ],
  circuit: [
    "Zip",
    "Trace a single path",
    "Drag from 1 or tap neighbouring cells. Visit the numbers in order, cover every cell and finish at the last number. White lines are walls.",
  ],
  patches: [
    "Patches",
    "Divide the grid into boxes",
    "Drag or tap two corners. Each box needs one clue. The number gives its area, the outline shows whether it’s wide, tall or square. Tap a finished box to remove it.",
  ],
  sudoku: [
    "Mini Sudoku",
    "Complete every box",
    "Select a cell and a digit. Use 1 through 6 once per row, column and 2×3 box. Dots mark fixed clues.",
  ],
  fusion: [
    "Sumbreak",
    "Merge down to one",
    "Tap two equal neighbours or drag one onto the other. They merge on the second tile. ×2 doubles a neighbour. Leave one tile.",
  ],
  trails: [
    "Wend",
    "Trace hidden words",
    "Connect adjacent letters horizontally or vertically. Use every letter once. Gaps cannot be crossed.",
  ],
  ladder: [
    "Crossclimb",
    "Build a word ladder",
    "Solve the middle clues. Drag a word into position to reorder the ladder. Tap two words to swap them. When neighbours differ by one letter, solve the ends. Some archive clues are anagrams.",
  ],
  link: ["Pinpoint", "Reveal the phrase", "Guess letters or the full category. You can miss eight times."],
};
const tips = {
  binary: "Equal halves · No triples · = same · × opposite",
  crowns: "One crown per row, column and region",
  circuit: "Drag from 1 or tap the next square",
  patches: "Drag a box or tap opposite corners",
  sudoku: "Pick a square, then a number",
  fusion: "Tap two neighbours or drag to merge",
  five: "Guess a five-letter word",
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
  trails:
    '<path d="M4 7l8 25 8-17 8 17 8-25" stroke="#65d0d2" stroke-width="6" stroke-linecap="round" stroke-linejoin="round" fill="none"/>',
  ladder:
    '<path d="M9 4v32M31 4v32M9 9h22M9 20h22M9 31h22" stroke="#ff97b2" stroke-width="5" stroke-linecap="round"/>',
  link: '<g fill="none" stroke="#ffc45c" stroke-width="4"><circle cx="20" cy="20" r="16"/><circle cx="20" cy="20" r="7"/></g>',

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
  new Date().toLocaleDateString("en-US", { timeZone: "America/Los_Angeles", day: "numeric", month: "short" });
const extras = {
  five: [
    "Wordle",
    "Choose a historical puzzle",
    "Guess in six tries. Mint means the letter is in place, gold means it belongs elsewhere and grey means absent or already counted.",
  ],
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
let brush, queued, fromArchive, cancelDrag;
let confirmedFusion;
const SNAP_KEY = "boredom-snap:" + appId;
const CAL_KEY = "boredom-cal:" + appId;
const AUTH_KEY = "boredom-auth:" + appId;
const boardCache = new Map();
let synced = false,
  lastSync = 0,
  calendarSynced = false,
  calendarPromise = null,
  scoresPromise = null;
let todayInfo = null;
try {
  const rawToday = $("today")?.textContent?.trim();
  if (rawToday && rawToday.startsWith("{")) todayInfo = JSON.parse(rawToday);
} catch {}
const formatDay = (stamp, options, locale = "en-GB") =>
  new Date(stamp + "T12:00Z").toLocaleDateString(locale, { ...options, timeZone: "UTC" });
const shortDay = (stamp) => formatDay(stamp, { day: "numeric", month: "short" }, "en-US");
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
  cancelDrag?.();
  cancelDrag = null;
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
    if (res.status === 401 || res.status === 403) {
      const err = new Error("Reopen boredom from your Discord server.");
      err.status = res.status;
      throw err;
    }
    const data = await res.json();
    if (data.error) throw new Error(data.error);
    if (!res.ok && !data.kind) throw new Error("Could not load this puzzle.");
    if (res.status === 409 && data.kind) data.conflict = true;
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
  gesture?.tile?.cancel();
  cancelDrag?.();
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
  if (touch.matches) return;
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
function renderResults(kind, data) {
  const container = $("results");
  if (!data?.rows?.length) return;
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
}
async function showResults(kind) {
  const view = page;
  const container = $("results");
  try {
    const data = await api("results", { game: kind });
    if (view !== page) return;
    renderResults(kind, data);
  } catch {
    if (page === view) {
      container.replaceChildren(button("Retry server results", () => showResults(kind)));
      container.hidden = false;
    }
  }
}
for (const [kind, [name, subtitle]] of Object.entries(allGames)) {
  const b = button("", () => (kind === "five" ? archiveMenu(kind) : details(kind)), "game");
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
function persistSnapshot(snap) {
  if (practice || !snap?.day) return;
  try {
    localStorage.setItem(SNAP_KEY, JSON.stringify(snap));
  } catch {}
}
function progress(snap, persist = true) {
  snapshot = snap;
  if (snap.day) $("date").textContent = shortDay(snap.day);
  $("count").textContent =
    Object.values(snap.attempts || {}).filter((x) => x.status === "won").length + "/9 solved";
  $("player").textContent = practice ? "Practice" : snap.alias ? "@" + snap.alias : "";
  for (const kind in games) {
    const a = snap.attempts?.[kind];
    $("mark-" + kind).textContent =
      a?.status === "won"
        ? "✓ " + scoreText(kind, a)
        : { lost: "Out", started: a?.resumable || practice ? "Resume" : "Closed", abandoned: "Closed" }[
            a?.status
          ] || (pacificPuzzle(snap, kind) ? "Play" : "Pending");
  }
  if (persist) persistSnapshot(snap);
}
function recordLocalAttempt(state) {
  if (!state || state.replay || !games[state.kind]) return;
  if (!snapshot) {
    snapshot = {
      day: state.day,
      pacific: state.day,
      alias: state.alias || "",
      attempts: {},
      supplied: todayInfo?.supplied || [],
      confirmed: todayInfo?.confirmed || [],
    };
  }
  snapshot.attempts ||= {};
  snapshot.attempts[state.kind] = state.outcome
    ? {
        status: state.outcome,
        elapsed_ms: state.elapsed ?? null,
        guesses: state.guesses?.length ?? null,
        resumable: false,
      }
    : {
        status: "started",
        elapsed_ms: null,
        guesses: null,
        resumable: true,
      };
  progress(snapshot);
}
function hydrate() {
  let cached = null;
  if (!practice) {
    try {
      cached = JSON.parse(localStorage.getItem(SNAP_KEY));
    } catch {}
    try {
      const cal = JSON.parse(localStorage.getItem(CAL_KEY));
      if (cal?.data?.dates && (!todayInfo || cal.day === todayInfo.day)) historyData = cal.data;
    } catch {}
  }
  if (todayInfo?.day) {
    const sameDay = cached?.day === todayInfo.day;
    progress(
      {
        day: todayInfo.day,
        pacific: todayInfo.day,
        alias: cached?.alias || "",
        attempts: sameDay ? cached.attempts || {} : {},
        supplied: todayInfo.supplied || [],
        confirmed: todayInfo.confirmed || [],
      },
      false,
    );
  } else if (cached?.day) {
    progress(cached, false);
  }
}
hydrate();
function refreshScores() {
  if (scoresPromise) return scoresPromise;
  scoresPromise = api("scores")
    .then((snap) => {
      synced = true;
      lastSync = Date.now();
      progress(snap);
      if (!$("detail").hidden && currentKind) describe();
      return snap;
    })
    .finally(() => {
      scoresPromise = null;
    });
  return scoresPromise;
}
async function home() {
  currentKind = null;
  const view = show("home");
  if (snapshot) progress(snapshot, false);
  if (synced && !practice && Date.now() - lastSync < 60000) return;
  try {
    await connected;
    if (view !== page) return;
    if (!synced || practice || Date.now() - lastSync >= 60000) await refreshScores();
  } catch (e) {
    if (view === page && !snapshot) error(e, home);
  }
}
function pacificPuzzle(snap, kind) {
  return snap?.supplied?.includes(kind) || snap?.confirmed?.includes(kind);
}
function describe() {
  const kind = currentKind;
  const a = snapshot?.attempts?.[kind];
  $("name").textContent = titleOf(kind);
  $("emblem").innerHTML = icons[kind] ? icon(icons[kind]) : "";
  $("emblem").hidden = !icons[kind];
  $("goal").textContent = allGames[kind][1];
  $("description").textContent = allGames[kind][2];
  const pending = !a && !pacificPuzzle(snapshot, kind);
  $("daily").hidden = !games[kind];
  const retry = a && (a.status !== "started" || !a.resumable);
  $("daily").disabled = pending;
  $("daily").textContent = pending ? "Puzzle pending" : retry ? "Retry" : a ? "Resume puzzle"
    : practice ? "Play practice puzzle" : "Play today’s puzzle";
  $("daily").onclick = () => openGame(kind, retry ? snapshot.day : null);
  $("dailyInfo").textContent = pending ? "Waiting for today’s puzzle. No attempt used."
    : retry ? "Retrying won’t change your daily result."
    : (practice ? "Practice · " : "One daily attempt · ") + "Timing starts on your first move";
}
function details(kind) {
  const view = show("detail");
  currentKind = kind;
  describe();
  if (synced && !practice) return;
  connected
    .then(() => {
      if (page === view && (!synced || practice)) return refreshScores();
    })
    .catch((e) => {
      if (page === view && !snapshot) error(e, () => (kind === "five" ? archiveMenu(kind) : details(kind)));
    });
}
$("archive").onclick = $("past").onclick = () => archiveMenu(currentKind);
document.querySelector("#detail .back").onclick = home;
document.querySelector("#history .back").onclick = () =>
  currentKind === "five" ? home() : details(currentKind);

function loadCalendar() {
  if (calendarPromise) return calendarPromise;
  calendarPromise = api("calendar")
    .then((data) => {
      historyData = data;
      calendarSynced = true;
      if (!practice) {
        try {
          localStorage.setItem(
            CAL_KEY,
            JSON.stringify({ day: todayInfo?.day || snapshot?.day || "", data }),
          );
        } catch {}
      }
      return data;
    })
    .finally(() => {
      calendarPromise = null;
    });
  return calendarPromise;
}
function prefetchCalendar() {
  if (!calendarSynced && !calendarPromise) loadCalendar().catch(() => {});
}
function renderCalendar(data, kind) {
  const dates = Object.keys(data.dates).filter((day) => data.dates[day].includes(kind));
  if (!dates.length) {
    $("months").hidden = true;
    $("calendar").replaceChildren();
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
}
async function archiveMenu(kind) {
  currentKind = kind;
  $("historyTitle").textContent = titleOf(kind) + " archive";
  $("archiveHint").textContent =
    kind === "five"
      ? "Historical Wordle answers · Select a date to play unranked"
      : "Select a date to play unranked";
  const view = show("history");
  game = gesture = null;
  if (historyData) {
    renderCalendar(historyData, kind);
    if (!calendarSynced) {
      const before = Object.keys(historyData.dates).length;
      connected
        .then(() => loadCalendar())
        .then((data) => {
          if (view === page && Object.keys(data.dates).length !== before) renderCalendar(data, kind);
        })
        .catch(() => {});
    }
    return;
  }
  $("chosen").textContent = "";
  $("calendar").replaceChildren();
  $("months").hidden = true;
  const slow = setTimeout(() => {
    if (view === page && !historyData) $("chosen").textContent = "Loading…";
  }, 450);
  try {
    await connected;
    if (view !== page) return;
    const data = await loadCalendar();
    if (view !== page) return;
    renderCalendar(data, kind);
  } catch (e) {
    if (page === view) error(e, () => archiveMenu(kind));
  } finally {
    clearTimeout(slow);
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
      openGame(currentKind, stamp, true);
    });
    if (d === 1) day.style.gridColumnStart = String(offset + 1);
    day.dataset.day = stamp;
    day.setAttribute("aria-label", stamp);
    day.disabled = !historyData.dates[stamp]?.includes(currentKind);
    if (stamp === chosenDay) day.setAttribute("aria-current", "date");
    grid.append(day);
  }
  $("chosen").textContent = touch.matches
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
  const sort = game.stage === "sort";
  board.className = sort ? "jumble sorting" : "jumble";
  board.replaceChildren();
  game.prompt.forEach((text, i) => {
    if (game.kind === "link") {
      const row = document.createElement("div");
      row.textContent = text;
      board.append(row);
      return;
    }
    const locked = game.stage !== "ends" && (i === 0 || i === game.size - 1);
    const row = button(text.slice(2).trim(), () => {
      if (!busy && i !== game.selected) move(String(i + 1));
    }, "rung");
    row.disabled = locked || !!game.outcome || (!sort && game.solved[i]);
    row.classList.toggle("locked", locked);
    row.classList.toggle("found", game.solved[i]);
    row.setAttribute("aria-pressed", !sort && game.selected === i && !game.outcome);
    if (sort) row.textContent = text.trim().split(/\s+/).at(-1);
    if (!locked && prefs.initial && !game.solved[i])
      row.textContent = row.textContent.replace("_", game.initials[i]);
    if (prefs.edges && game.solved[i] && game.solved[i - 1]) {
      const letters = (j) => game.prompt[j].trim().split(/\s+/).at(-1);
      if ([...letters(i)].filter((c, j) => c !== letters(i - 1)[j]).length === 1)
        row.classList.add("linked");
    }
    board.append(row);
  });
  if (game.outcome) return;
  if (sort) {
    cancelDrag = bindLadder(board, move, status);
    return;
  }
  if (game.kind === "link") {
    const guess = document.createElement("output");
    guess.id = "guess";
    guess.setAttribute("aria-label", "Letter or category");
    $("controls").append(guess);
  }
  showGuess();
  keyboard();
  if (game.replay && touch.matches) controls([["Hint", hint]]);
  else if (game.stage && game.replay)
    controls([["Reveal row", () => move("!reveal")], ["Hint", hint]]);
}

function showGuess() {
  if (game.kind === "five") return renderFive();
  if (game.kind === "link") {
    $("guess").textContent = word || "Letter or category";
    $("guess").classList.toggle("empty", !word);
    return;
  }
  const i = game.selected;
  let j = 0;
  board.children[i].textContent = game.prompt[i].slice(2).trim().replace(/_/g, () => {
    const index = j++;
    return word[index] || (prefs.initial && index === 0 ? game.initials[i] : "_");
  });
}
const hintDeadlines = new Map();
const hintKey = () => game.kind + "/" + game.day;
function updateHint() {
  const button = $("hint");
  if (!button || !touch.matches) return;
  const seconds = Math.ceil(((hintDeadlines.get(hintKey()) || 0) - Date.now()) / 1000);
  const label = seconds > 0 ? "Hint (" + seconds + "s)" : "Hint";
  if (button.textContent !== label) button.textContent = label;
  button.disabled = seconds > 0;
}
function tick() {
  if (!game) return;
  updateHint();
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
  if (!game?.replay || busy || game.outcome || (!$("hint") && game.kind === "trails")) return;
  const key = hintKey();
  if (touch.matches) {
    if (hintDeadlines.get(key) > Date.now()) return;
    hintDeadlines.set(key, Date.now() + 30000);
    updateHint();
  }
  if (game.kind === "ladder") return move("!hint");
  try {
    const data = await api("hint", identity(game));
    if (!data.hint) throw new Error();
    if (page === view) status(data.hint);
  } catch (e) {
    hintDeadlines.delete(key);
    if (page === view) {
      updateHint();
      status("No hint available for this position.");
    }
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
function preparePlay(kind, day = null, archived = false) {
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
  fromArchive = archived;
  $("remix").hidden = !day;
  $("remix").textContent = day ? shortDay(day) : "";
  $("past").hidden = !!day;
  const backButton = document.querySelector("#play .back");
  backButton.onclick = archived ? () => archiveMenu(kind) : home;
  backButton.setAttribute("aria-label", archived ? "Back to archive" : "Back to daily puzzles");
  $("controls").replaceChildren();
  $("shortcuts").replaceChildren();
  $("metric").textContent = "";
  status("");
  return view;
}
function applyGameState(state, kind) {
  game = state;
  confirmedFusion = kind === "fusion" ? state : null;
  startTime = performance.now();
  cursor =
    game.path?.at(-1) ??
    game.cells?.findIndex((v, i) => v !== "·" && !game.fixed?.includes(i) && (kind !== "fusion" || v)) ??
    0;
  if (cursor < 0) cursor = 0;
  if (!state.replay) boardCache.set(kind, state);
  recordLocalAttempt(state);
  render();
}
function mountGame(state, kind, day = null, archived = false) {
  preparePlay(kind, day, archived);
  applyGameState(state, kind);
}
async function openGame(kind, day = null, archived = false) {
  const view = preparePlay(kind, day, archived);
  const cached = !day && boardCache.get(kind);
  if (cached && snapshot?.attempts?.[kind]?.resumable) {
    game = cached;
    confirmedFusion = kind === "fusion" ? cached : null;
    startTime = performance.now();
    cursor =
      game.path?.at(-1) ??
      game.cells?.findIndex((v, i) => v !== "·" && !game.fixed?.includes(i) && (kind !== "fusion" || v)) ??
      0;
    if (cursor < 0) cursor = 0;
    busy = true;
    render();
  }
  const slow = setTimeout(() => {
    if (page === view && !game) status("Opening puzzle…");
  }, 450);
  try {
    await connected;
    if (page !== view) return;
    const state = await api(day ? "replay" : "open", { game: kind, day });
    if (view !== page) return;
    busy = false;
    applyGameState(state, kind);
  } catch (e) {
    if (page === view) {
      busy = false;
      game = null;
      error(e, () => (kind === "five" ? archiveMenu(kind) : details(kind)));
    }
  } finally {
    clearTimeout(slow);
  }
}
async function move(text, animation) {
  if (!game || game.outcome) return;
  if (game.kind === "fusion" && text === "undo") {
    if (!game.undo) return;
    selected = null;
    gesture?.tile?.cancel();
    gesture = null;
    if (game.history?.length) {
      const before = game.cells;
      game = fusion.restore(game);
      drawFusion();
      fusion.split(board, before, game.cells);
    }
  }
  let prediction = game.kind === "fusion" ? game : null;
  if (busy) {
    if (game.guesses || game.prompt) return;
    // Undoing an unsent merge needs no round trip in either direction.
    if (prediction && text === "undo" && queued.at(-1)?.text.includes(":")) {
      queued.pop();
      return;
    }
    queued.push({ text, prefs, prediction });
    return;
  }
  const view = page, pending = queued;
  busy = true;
  let config = prefs, round = identity(game);
  try {
    while (text) {
      const send = (command, revision = round.revision) =>
        api("move", { ...round, revision, move: command, options: config });
      const state = round.game === "ladder" && !game.reorder && text.startsWith("reorder ")
        ? await reorderWithSwaps(text, send, game.prompt)
        : await send(text);
      if (animation) await animation;
      // Commit already displayed Sumbreak moves even if the player goes back to the menu.
      const matched = prediction && fusion.matches(prediction, state);
      const more = !state.outcome && pending.length && (!prediction || matched);
      if (view !== page && !(matched && more)) {
        if (state.running) api("pause", identity(state)).catch(() => {});
        return;
      }
      // A matching acknowledgement must not redraw over a newer move or a held tile.
      if (prediction && view === page) {
        if (matched) state.history = prediction.history;
        else {
          queued = [];
          selected = gesture = null;
        }
        confirmedFusion = state;
      }
      if (more) {
        round = identity(state);
        if (view === page) game.revision = state.revision;
        const next = pending.shift();
        text = next.text;
        config = next.prefs;
        prediction = next.prediction;
        // The server records a separate undo step for each coordinate pair.
        while (
          prediction && text !== "undo" && text.length < 150 &&
          pending[0]?.prefs === config && pending[0].text !== "undo"
        ) {
          const merge = pending.shift();
          text += " " + merge.text;
          prediction = merge.prediction;
        }
        // Combine strokes but never concatenate a command with another move.
        if (/^[A-P]\d+=\d$/.test(text)) {
          while (pending[0]?.prefs === config && text.length < 150 && /^[A-P]\d+=\d$/.test(pending[0].text))
            text += " " + pending.shift().text;
        }
        continue;
      }
      if (state.guesses?.length > game.guesses?.length || game.prompt) word = "";
      if (state.outcome) held = gesture = null;
      game = state;
      if (!state.replay) boardCache.set(state.kind, state);
      if (state.outcome) recordLocalAttempt(state);
      if (state.kind === "circuit") cursor = state.path.at(-1);
      startTime = performance.now();
      busy = false;
      if (document.hidden || $("sheet").open) pauseClock();
      if (matched && !state.outcome) updateUndo();
      else render(matched);
      if (gesture?.path) previewPath(gesture.path);
      break;
    }
  } catch (e) {
    if (view === page) {
      busy = false;
      queued = [];
      if (prediction) {
        game = confirmedFusion;
        selected = gesture = null;
        render();
      }
      error(e, fromArchive ? () => archiveMenu(game.kind) : game.replay ? home : () => openGame(game.kind));
    }
  }
}
function status(text, style = "") {
  $("message").className = style;
  $("message").textContent = text;
}
function instructions() {
  const kind = game.kind;
  if (touch.matches) return paintable() ? ["Tap to cycle."] : [];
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
  };
  const rows = [];
  if (paintable()) rows.push("Left cycles from " + pair[0] + " · Right cycles from " + pair[1]);
  if (grid) rows.push("Arrow keys or H J K L to move · U Undo");
  if (actions[kind]) rows.push(actions[kind]);
  if (prefs.counts) rows.push("Gold numbers show suns left. Blue numbers show moons left.");
  if (prefs.hold)
    rows.push(
      kind === "trails" ? "Hold Space and move to trace." : "Hold a number or Space while moving to paint.",
    );
  return rows;
}
function render(keepGrid = false) {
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
  cancelDrag?.();
  cancelDrag = null;
  if (game.prompt) renderWords();
  else if (kind === "five") renderFive();
  else if (!keepGrid) renderGrid();
  if (outcome) {
    if (!game.replay && !practice && game.saved && !$("results").hasChildNodes()) {
      if (game.results) renderResults(kind, game.results);
      else showResults(kind);
    }
    const score = kind === "five" ? game.guesses.length + "/6 guesses" : duration(game.elapsed);
    status(
      game.result + " · " + score + (!game.replay && !practice && !game.saved ? " · Save pending" : ""),
      outcome === "won" ? "good" : "warn",
    );
    controls(
      game.replay
        ? [
            ["Retry", () => openGame(kind, game.day, fromArchive)],
            !fromArchive
              ? ["All games", home, "action"]
              : ["Calendar", () => archiveMenu(kind), "action"],
          ]
        : [
            ["All games", home, "action"],
            ...(game.saved ? [["Retry", () => openGame(kind, game.day, fromArchive)]]
              : !practice ? [["Retry save", () => openGame(kind)]] : []),
          ],
    );
    return;
  }
  if (game.stage === "sort") return;
  if (kind === "trails") {
    const summary = document.createElement("div");
    summary.className = "trail-words";
    for (const [i, w] of game.words.entries()) {
      const row = document.createElement("span");
      const hidden = w.startsWith("·");
      row.setAttribute("aria-label", hidden ? w.length + " letters" : w);
      for (const [j, letter] of [...w].entries()) {
        const tile = document.createElement("b");
        tile.textContent = hidden ? (prefs.starts && !j ? game.starts[i] : "") : letter;
        row.append(tile);
      }
      summary.append(row);
    }
    if (prefs.trace) {
      const current = document.createElement("output");
      current.textContent = game.path.map((i) => game.cells[i]).join("") || "\u00a0";
      summary.append(current);
    }
    $("controls").append(summary);
  }
  const rows = instructions();
  const line = paintable() ? rows.shift() : tips[kind] || allGames[kind][1];
  const note = touch.matches ? game.note?.replace("Backspace to trim", "Undo to trim") : game.note;
  status(note || game.clue || line, note ? "warn" : "");
  if (prefs.keys && prefs.controls && !touch.matches)
    $("shortcuts").textContent = rows.slice(0, 2).join("\n");
  if (game.prompt) return;
  if (kind === "five") {
    keyboard();
    if (game.replay && (prefs.controls || touch.matches)) controls([["Hint", hint]]);
    return;
  }
  if (!prefs.controls && !touch.matches) return;
  const tools = [];
  if (game.replay && (touch.matches || kind !== "trails")) tools.push(["Hint", hint]);
  if (kind === "sudoku") {
    controls([...Array(6)].map((_, i) => [String(i + 1), () => digit(i + 1)]));
    tools.push(
      [prefs.notes ? "Pencil ✓" : "Pencil", pencil, prefs.notes ? "action" : ""],
      ...(!touch.matches ? [["Erase", () => digit(0)]] : []),
    );
  }
  if (paintable() && !touch.matches) {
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
  if (!touch.matches && (kind === "sudoku" || paintable())) tools.push(["Check", () => move("check")]);
  tools.push(["↶ Undo", () => move("undo")]);
  controls(tools);
  $("controls").lastElementChild.lastElementChild.setAttribute("aria-label", "Undo");
  updateUndo();
}
function updateUndo() {
  const undo = $("controls").querySelector('[aria-label="Undo"]');
  if (undo) undo.disabled = !game.undo && (game.kind === "fusion" || !busy);
}
function controls(items) {
  const box = document.createElement("div");
  box.className = "tools";
  for (const args of items) {
    const b = button(...args);
    if (args[1] === hint) b.id = "hint";
    box.append(b);
  }
  $("controls").append(box);
  updateHint();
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
  const limit = game.kind === "five" ? 5 : game.kind === "link" ? 120
    : game.prompt[game.selected].match(/_/g).length;
  if (key === "Enter") {
    if (game.kind === "five" && word.length !== limit) status("Enter five letters", "warn");
    else if (word.trim()) move(word.trim());
    return;
  }
  if (key === "Backspace") word = word.slice(0, -1);
  else if (word.length < limit) word += key;
  if (game.kind === "five") status(tips.five);
  else if (game.stage) status(game.clue);
  showGuess();
}
function keyboard(numbers = game.kind === "ladder" && /^\d$/.test(game.initials[game.selected])) {
  for (const row of $("controls").querySelectorAll(".keys")) row.remove();
  const layout = numbers ? ["12345", "67890", "!<"] : ["QWERTYUIOP", "ASDFGHJKL", "!ZXCVBNM<"];
  const marks = {};
  for (const [guess, feedback] of game.guesses || [])
    [...guess].forEach((v, i) => (marks[v] = Math.max(marks[v] ?? 0, feedback[i])));
  for (const keys of layout) {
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
    $("controls").insertBefore(row, $("controls").querySelector(".tools"));
  }
  if (game.kind === "link") {
    const space = document.createElement("div");
    space.className = "keys middle";
    space.append(
      button(numbers ? "ABC" : "123", () => keyboard(!numbers)),
      button("Space", () => letter(" "), "wide"),
    );
    $("controls").insertBefore(space, $("controls").querySelector(".tools"));
  }
}
const coordinate = (i) => String.fromCharCode(65 + (i % game.size)) + (Math.floor(i / game.size) + 1);
const boxAt = (i) => game.pieces?.findIndex((p) => p.includes(i));
function digit(value) {
  if (selected === null && !keyboardFocus) {
    status("Pick a square first");
    return;
  }
  const i = selected ?? cursor;
  write(i, touch.matches && !prefs.notes && game.cells[i] === value ? 0 : value);
}
function paintable() {
  return game.kind === "binary" || game.kind === "crowns";
}
function pathPoints(path) {
  return path.map((i) => `${(i % game.size) + 0.5},${Math.floor(i / game.size) + 0.5}`).join(" ");
}
function line(path) {
  const points = pathPoints(path);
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
    !fusion.mergeError(g, selected, i)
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
      if (v === "·") {
        cell.classList.add("gap");
        cell.setAttribute("aria-label", coordinate(i) + " blocked");
      } else cell.textContent = v;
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
function drawFusion() {
  renderGrid();
  updateUndo();
  status(game.finishing ? "Finishing…" : game.note || tips.fusion, game.note ? "warn" : "");
}
function mergeTiles(from, to, offset) {
  const source = board.children[from];
  selected = null;
  const error = fusion.mergeError(game, from, to);
  if (error) {
    renderGrid();
    status(error, "warn");
    return;
  }
  game = fusion.merge(game, from, to, prefs.dead);
  drawFusion();
  fusion.slide(board, from, to, source, offset);
  move(coordinate(from) + ":" + coordinate(to));
}
function tap(i) {
  const g = game;
  if (g.kind === "fusion") {
    if (g.finishing) return;
    if (selected !== null && selected !== i) return mergeTiles(selected, i);
    selected = selected === i || !g.cells[i] ? null : i;
    drawFusion();
    if (selected !== null) fusion.selectTile(board.children[i]);
    return;
  }
  if (g.fixed?.includes(i)) return;
  if (paintable()) {
    const value = brush ?? (g.cells[i] + (prefs.reverse ? 2 : 1)) % 3;
    write(i, value);
    return;
  }
  if (g.kind === "trails") {
    if (g.cells[i] !== "·") move(coordinate(i));
    return;
  }
  if (g.kind === "patches" && boxAt(i) >= 0) {
    selected = null;
    move(coordinate(i));
    return;
  }
  if (g.kind === "patches" && selected === null && g.labels[i]?.[0] === 1) {
    move(coordinate(i) + ":" + coordinate(i));
    return;
  }
  if (selected !== null && g.kind !== "sudoku") {
    const first = selected;
    selected = null;
    move(coordinate(first) + ":" + coordinate(i));
    renderGrid();
    return;
  }
  selected = i;
  renderGrid();
}
function previewPath(path) {
  if (game.kind === "trails") {
    for (const cell of board.children) cell.classList.toggle("selected", path.includes(+cell.dataset.i));
    const current = document.querySelector(".trail-words output");
    if (current) current.textContent = path.map((i) => game.cells[i]).join("") || "\u00a0";
  } else {
    board.querySelector(".head")?.classList.remove("head");
    board.children[path.at(-1)].classList.add("head");
    board.querySelector("polyline").setAttribute("points", pathPoints(path));
  }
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
  } else if (gesture.path) {
    gesture.dragged = true;
    extendPath(g, gesture.path, i, prefs.trim, true);
    previewPath(gesture.path);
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
  if (game.finishing || gesture?.tile) return;
  const cell = e.target.closest("[data-i]");
  if (!cell) return;
  e.preventDefault();
  const i = +cell.dataset.i;
  keyboardFocus = false;
  cursor = i;
  if (game.kind === "trails" && (game.cells[i] === "·" || game.found.some((word) => word.includes(i)))) return;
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
  if (game.kind === "fusion" && !game.cells[i]) {
    if (selected !== null) tap(i);
    return;
  }
  if (["circuit", "trails", "patches", "fusion"].includes(game.kind)) beginGesture();
  board.setPointerCapture(e.pointerId);
  gesture = { first: i, last: i };
  if (game.kind === "fusion") {
    gesture.tile = fusion.press(board, game, i, e);
    return;
  }
  if (game.kind === "trails" || game.kind === "circuit") {
    const path = game.path.slice();
    const index = path.indexOf(i);
    if (game.kind === "trails" && index < 0) path.splice(0, path.length, i);
    else extendPath(game, path, i, prefs.trim, false);
    gesture.path = path;
    previewPath(path);
    return;
  }
  if (paintable()) {
    const step = (e.button === 2) !== prefs.reverse ? 2 : 1;
    const paint =
      brush !== null && e.button !== 2 ? brush : (game.cells[i] + step) % 3;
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
};
function samplePointer(e) {
  const cell = document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-i]");
  if (cell) updateGesture(+cell.dataset.i);
}
board.onpointermove = (e) => {
  if (!gesture || !e.isPrimary) return;
  if (gesture.tile) {
    if (gesture.tile.pointerId === e.pointerId) gesture.tile.track(e);
    return;
  }
  if (gesture.path) for (const sample of e.getCoalescedEvents?.() || []) samplePointer(sample);
  samplePointer(e);
};
board.onlostpointercapture = (e) => {
  if (gesture?.tile?.pointerId === e.pointerId) board.onpointercancel(e);
};
board.onpointercancel = (e) => {
  if (gesture?.tile && gesture.tile.pointerId !== e.pointerId) return;
  if (gesture?.path) previewPath(game.path);
  gesture = null;
  if (game && !game.prompt && game.kind !== "five") renderGrid();
};
board.onpointerup = (e) => {
  if (!gesture || !e.isPrimary) return;
  if (gesture.tile) {
    if (gesture.tile.pointerId !== e.pointerId) return;
    const { tile, first } = gesture;
    gesture = null;
    const drop = tile.release(e);
    if (drop.tap) tap(first);
    else if (drop.target != null) mergeTiles(first, drop.target, drop.offset);
    else if (drop.error) status(drop.error, "warn");
    return;
  }
  if (gesture.path) samplePointer(e);
  const { first, last, path, dragged } = gesture;
  gesture = null;
  if (paintable() || game.kind === "sudoku") return;
  if (game.kind === "trails") {
    if (dragged) {
      game.path = [];
      previewPath(game.path);
      move("trace " + path.map(coordinate).join(" "));
    } else tap(first);
    return;
  }
  if (game.kind === "circuit") {
    const route = zipRoute(game.path, path, game.size);
    if (route) {
      game.path = path;
      move(route);
    } else if (!dragged && first !== game.path.at(-1)) status("Start at the gold ring and move one square.");
    return;
  }
  if (first !== last && game.kind === "patches") {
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
  if (view === "home" && /^[1-9]$/.test(key)) {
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
  cancelDrag?.();
  gesture?.tile?.cancel();
  if (gesture?.path) previewPath(game.path);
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
  if (game.prompt || game.guesses || game.outcome || gesture || e.target.matches("input,select")) return;
  if (game.replay && key.toLowerCase() === "i") {
    hint();
    return;
  }
  if (key === "Tab") {
    keyboardFocus = false;
    return;
  }
  if (["Enter", " "].includes(key) && e.target.matches("button:focus-visible") && !keyboardFocus) return;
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
function applyScores(scores) {
  if (!scores) return false;
  synced = true;
  lastSync = Date.now();
  progress(scores);
  if (!$("detail").hidden && currentKind) describe();
  return true;
}
async function connect() {
  if (practice) {
    ticket = "local";
    return {};
  }
  if (earlySdkError) throw earlySdkError;
  const sdk = earlySdk || new DiscordSDK(appId);
  await Promise.race([
    sdk.ready(),
    new Promise((_, reject) => setTimeout(() => reject(new Error("Discord did not connect.")), 8000)),
  ]);
  try {
    const saved = JSON.parse(sessionStorage.getItem(AUTH_KEY) || "null");
    if (saved?.instance === sdk.instanceId && saved.ticket && saved.access_token) {
      ticket = saved.ticket;
      const [ok, launched] = await Promise.all([
        sdk.commands.authenticate({ access_token: saved.access_token }),
        api("launch", { scores: true, open: true }),
      ]);
      if (ok) {
        const hasScores = applyScores(launched.scores);
        prefetchCalendar();
        return { game: launched.game, ranked: launched.ranked, state: launched.state, hasScores };
      }
    }
  } catch {
    ticket = null;
    try {
      sessionStorage.removeItem(AUTH_KEY);
    } catch {}
  }
  const { code } = await sdk.commands.authorize({
    client_id: appId,
    response_type: "code",
    state: "",
    prompt: "none",
    scope: ["identify"],
  });
  const auth = await api("auth", { code, instance: sdk.instanceId, open: true });
  ticket = auth.ticket;
  try {
    sessionStorage.setItem(
      AUTH_KEY,
      JSON.stringify({ instance: sdk.instanceId, ticket: auth.ticket, access_token: auth.access_token }),
    );
  } catch {}
  const authCheck = sdk.commands.authenticate({ access_token: auth.access_token }).then((ok) => {
    if (!ok) throw new Error("Discord didn't authorize this session.");
  });
  if ("game" in auth) {
    authCheck.catch(() => error(new Error("Reconnect to Discord to continue."), () => location.reload()));
    const hasScores = applyScores(auth.scores);
    prefetchCalendar();
    return { game: auth.game, ranked: auth.ranked, state: auth.state, hasScores };
  }
  await authCheck;
  const launched = await api("launch", { scores: true, open: true });
  const hasScores = applyScores(launched.scores);
  prefetchCalendar();
  return { game: launched.game, ranked: launched.ranked, state: launched.state, hasScores };
}
async function launchGame(kind, ranked, state = null, hasScores = false) {
  if (state && kind && games[kind]) return mountGame(state, kind, null, false);
  if (kind === "five") return archiveMenu(kind);
  if (!kind || !games[kind]) {
    if (hasScores) {
      prefetchCalendar();
      return;
    }
    return home();
  }
  if (ranked) {
    const a = snapshot?.attempts?.[kind];
    if (hasScores && a && (a.status !== "started" || !a.resumable)) return details(kind);
    return openGame(kind);
  }
  const view = page;
  if (!hasScores) {
    const snap = await refreshScores();
    if (page !== view) return;
    if (pacificPuzzle(snap, kind) && (!snap.attempts[kind] || snap.attempts[kind].resumable))
      return openGame(kind);
    return details(kind);
  }
  if (pacificPuzzle(snapshot, kind) && (!snapshot.attempts[kind] || snapshot.attempts[kind].resumable))
    return openGame(kind);
  return details(kind);
}
const connected = connect();
connected
  .then(({ game: kind, ranked, state, hasScores }) => {
    if (practice) prefetchCalendar();
    if (page !== 0) return;
    return launchGame(kind, ranked, state, hasScores);
  })
  .catch(() => error(new Error("Open boredom inside Discord to sign in."), () => location.reload()));
document.addEventListener("visibilitychange", async () => {
  if (document.hidden) {
    pauseClock();
    return;
  }
  if (!ticket || practice) return;
  try {
    const launch = await api("launch", { scores: true, open: true });
    const hasScores = applyScores(launch.scores);
    if ("game" in launch) await launchGame(launch.game, launch.ranked, launch.state, hasScores);
  } catch {
    error(new Error("Reconnect to Discord to continue."), () => location.reload());
  }
});
