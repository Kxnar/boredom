const paths = {
  archive: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 2v6m10-6v6M3 10h18m-14 4h2m2 0h2m2 0h2M7 17h2m2 0h2"/>',
  hint: '<path d="M9 17C9 14 4.5 14 4.5 8.5a7.5 7.5 0 1 1 15 0C19.5 14 15 14 15 17Z"/><rect x="9" y="17" width="6" height="5" rx="1" fill="currentColor"/>',
  stats: '<path d="M1.5 21V10h7v11m0 0V2h7v19m0 0v-8h7v8Z"/>',
  help: '<circle cx="12" cy="12" r="10.5"/><path d="M8.5 9a3.5 3.5 0 1 1 6.1 2.3Q12 13.4 12 15m0 1.6V19"/>',
  settings: '<path fill="currentColor" stroke="none" fill-rule="evenodd" d="M9.6 0h4.8l.7 3.1 2.4 1.4 3-.9 2.4 4.2-2.3 2.2v4l2.3 2.2-2.4 4.2-3-.9-2.4 1.4-.7 3.1H9.6l-.7-3.1-2.4-1.4-3 .9-2.4-4.2L3.4 14v-4L1.1 7.8l2.4-4.2 3 .9 2.4-1.4ZM12 7.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 1 0 0-9Z"/>',
  delete: '<path d="M8 4h14v16H8l-6-8Z" stroke-linejoin="round"/><path d="m11 8 8 8m0-8-8 8"/>',
  close: '<path d="M4 4l16 16M4 20 20 4"/>',
};
const icon = (name) =>
  `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">${paths[name]}</svg>`;
const dateLabel = (day, format = { day: "numeric", month: "long", year: "numeric" }) =>
  new Date(day + "T00:00Z").toLocaleDateString("en-GB", { ...format, timeZone: "UTC" });
export const puzzleNumber = (day) => (Date.parse(day) - Date.UTC(2021, 5, 19)) / 86400000;

export function reviewUrl(day) {
  // The review is published the day before the puzzle.
  const published = new Date(Date.parse(day) - 86400000).toISOString().slice(0, 10);
  return `https://www.nytimes.com/${published.replaceAll("-", "/")}/crosswords/wordle-review-${puzzleNumber(day)}.html`;
}

const marks = ["absent", "present", "correct"];
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function bestMarks(guesses) {
  const keys = {};
  for (const [guess, values] of guesses)
    [...guess].forEach((letter, i) => (keys[letter] = Math.max(keys[letter] ?? 0, values[i])));
  return keys;
}

export function stats(history) {
  let played = 0, wins = 0, streak = 0, best = 0;
  for (const [, result] of Object.values(history)) {
    if (!result) continue;
    played++;
    if (result === "won") {
      wins++;
      best = Math.max(best, ++streak);
    } else streak = 0;
  }
  return { played, rate: played ? Math.round(100 * wins / played) : 0, streak, best };
}

export function shareText(game, contrast) {
  const colour = contrast ? ["⬛", "🟦", "🟧"] : ["⬛", "🟨", "🟩"];
  const score = game.outcome === "won" ? game.guesses.length : "X";
  const rows = game.guesses.map(([, values]) => values.map((v) => colour[v]).join(""));
  return `boerdom · Wordle #${game.record.number} · ${game.day} · ${score}/6${game.hard ? "*" : ""}${game.practice ? " (retry)" : ""}\n\n` + rows.join("\n");
}

function node(tag, cls = "", text = "") {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}

function button(label, click, cls) {
  const b = node("button", cls, label);
  b.onclick = click;
  return b;
}

function miniGrid(pattern) {
  const grid = node("span", "f-mini");
  grid.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 30; ++i) {
    const square = node("i");
    if (pattern[i]) square.dataset.mark = marks[pattern[i]];
    grid.append(square);
  }
  return grid;
}

export function startFive({ root, home, api, calendar, day, direct = false, sdk, portrait }) {
  const $ = (selector) => root.querySelector(selector);
  const welcome = $(".f-welcome"), play = $(".f-play"), tools = $("nav");
  const dialog = $("dialog"), content = $(".f-content"), toast = $(".f-toast");
  const start = $(".f-start"), load = $(".f-load"), intro = $(".f-intro");
  const grid = $(".f-grid"), keyboard = $(".f-keys"), friends = $(".f-friends");
  const settings = { dark: matchMedia("(prefers-color-scheme: dark)").matches, contrast: false, hard: false, touch: false };
  try { Object.assign(settings, JSON.parse(localStorage.getItem("boerdom-five"))); } catch {}
  let dates, history, game, entry = "", busy = false, disposed = false;
  let toastTimer, resultsTimer, watch, players = [], photos = {}, version;
  const id = () => ({ game: "five", day, revision: game.revision, replay: game.replay });
  const tiles = Array.from({ length: 6 }, () => {
    const row = node("div", "f-row");
    for (let i = 0; i < 5; i++) row.append(node("div", "f-tile"));
    return row;
  });
  grid.replaceChildren(...tiles);
  keyboard.replaceChildren();
  friends.replaceChildren();
  for (const letters of ["QWERTYUIOP", "ASDFGHJKL", "!ZXCVBNM<"]) {
    const row = node("div", "f-line");
    for (const letter of letters) {
      const key = letter === "!" ? "Enter" : letter === "<" ? "Backspace" : letter;
      const b = button(key, () => input(key), key.length > 1 ? "f-wide" : "");
      b.dataset.key = key;
      b.setAttribute("aria-label", key);
      if (letter === "<") b.innerHTML = icon("delete");
      row.append(b);
    }
    keyboard.append(row);
  }

  function theme() {
    root.classList.toggle("dark", settings.dark);
    root.classList.toggle("contrast", settings.contrast);
  }
  function message(text, time = 1100) {
    clearTimeout(toastTimer);
    toast.hidden = false;
    toast.textContent = text;
    if (!reduced()) {
      toast.getAnimations().forEach((animation) => animation.cancel());
      toast.animate([{ opacity: 1 }, { opacity: 0 }], { delay: time - 180, duration: 180 });
    }
    toastTimer = setTimeout(() => { toast.hidden = true; }, time);
  }
  function modal(type, title) {
    clearTimeout(resultsTimer);
    dialog.dataset.view = type;
    $("#f-title").textContent = title;
    $(".f-close").innerHTML = (type === "stats" ? "Back to puzzle" : "") + icon("close");
    content.replaceChildren();
    if (!dialog.open) dialog.showModal();
    dialog.focus({ preventScroll: true });
    dialog.scrollTop = 0;
  }
  $(".f-close").onclick = () => dialog.close();
  dialog.onclick = (event) => { if (event.target === dialog) dialog.close(); };
  $(".f-brand").onclick = home;
  $(".f-dates").onclick = archive;
  $(".f-invite").onclick = invite;
  const actions = { archive, hint, stats: results, help, settings: options };
  for (const b of tools.children) {
    b.innerHTML = icon(b.dataset.tool);
    b.title = b.getAttribute("aria-label");
    b.onclick = actions[b.dataset.tool];
  }

  async function init() {
    root.hidden = false;
    $(".f-dates").hidden = false;
    theme();
    landing("Opening the archive…");
    try {
      const data = await calendar();
      if (disposed) return;
      dates = Object.keys(data.dates).filter((stamp) => data.dates[stamp].includes("five"));
      if (!dates.length) throw new Error("No past puzzles stored yet.");
      const dataForMe = await api("history", { game: "five" });
      if (disposed) return;
      history = dataForMe.history;
      const last = Object.keys(history).at(-1);
      day = [day, dataForMe.invite, last].find((d) => dates.includes(d)) || dates.at(-1);
      if (direct) return open(day);
      landing();
    } catch (e) {
      if (!disposed) failure(e, init);
    }
  }

  function landing(loading) {
    root.classList.add("landing");
    welcome.hidden = false;
    play.hidden = tools.hidden = true;
    load.hidden = !loading;
    start.hidden = !!loading;
    $(".f-date").replaceChildren();
    $(".f-headline").textContent = "Wordle";
    if (loading) {
      intro.textContent = loading;
      return;
    }
    const [count, outcome] = history[day] || [];
    intro.textContent = outcome ? (outcome === "won" ? `Solved in ${count} of 6 guesses.` : "You used all 6 guesses.")
      : count ? `You’ve made ${count} of 6 guesses.\nKeep it up!` : "Get 6 chances to guess a\n5-letter word.";
    if (count) $(".f-headline").textContent = outcome ? "Puzzle complete" : "Welcome back";
    $(".f-primary").textContent = outcome ? "Channel stats" : count ? "Continue" : "Play";
    $(".f-primary").onclick = () => open(day, false, !!outcome);
    $(".f-date").append(node("strong", "", dateLabel(day)), node("span", "", "No. " + puzzleNumber(day)));
  }
  function failure(error, retry) {
    load.hidden = true;
    intro.textContent = error.message || "Couldn’t open this puzzle.";
    start.hidden = false;
    $(".f-primary").textContent = "Try again";
    $(".f-primary").onclick = retry;
    $(".f-dates").hidden = !history;
  }

  async function open(stamp, retry = false, showStats = false) {
    if (busy || disposed) return;
    clearTimeout(resultsTimer);
    busy = true;
    watch?.abort();
    dialog.close();
    toast.hidden = true;
    const timer = setTimeout(() => {
      if (!disposed) landing("Loading puzzle…");
    }, 240);
    try {
      const state = await api("replay", { game: "five", day: stamp, retry });
      if (disposed) return;
      game = state;
      day = stamp;
      entry = "";
      version = undefined;
      players = [];
      friends.replaceChildren();
      root.classList.remove("landing");
      welcome.hidden = true;
      tools.hidden = play.hidden = false;
      const label = `#${game.record.number} · ${dateLabel(day)}`;
      const pick = $('[data-tool="archive"]');
      pick.title = "Archive · " + label;
      pick.innerHTML = icon("archive") + `<span>Archive · #${game.record.number}</span>`;
      grid.setAttribute("aria-label", "Wordle " + label);
      paint(true);
      if (game.practice) message("Retry · First result saved", 1700);
      follow();
      clearTimeout(timer);
      if (game.guesses.length) await reveal(0);
      if (!disposed && showStats && !dialog.open) results();
    } catch (error) {
      if (disposed) return;
      landing();
      failure(error, () => open(stamp, retry, showStats));
    } finally {
      clearTimeout(timer);
      busy = false;
    }
  }

  function paint(restoring = false) {
    const keys = bestMarks(restoring ? [] : game.guesses);
    for (const key of keyboard.querySelectorAll("button")) {
      const mark = marks[keys[key.dataset.key]];
      if (mark) key.dataset.mark = mark;
      else delete key.dataset.mark;
      key.disabled = !!game.outcome;
    }
    for (const [index, row] of tiles.entries()) {
      const guess = game.guesses[index];
      for (const [i, tile] of [...row.children].entries()) {
        tile.textContent = guess?.[0][i] || (index === game.guesses.length && entry[i]) || "";
        if (guess) tile.dataset.mark = marks[guess[1][i]];
        else delete tile.dataset.mark;
        tile.setAttribute("aria-label", guess ? tile.textContent + " " + tile.dataset.mark : tile.textContent || "Blank");
      }
    }
  }

  // All restored rows turn together, column by column. Change colour edge-on.
  async function reveal(first) {
    if (!reduced()) {
      const flips = [];
      for (const row of tiles.slice(first, game.guesses.length)) {
        for (const [i, tile] of [...row.children].entries()) {
          const mark = tile.dataset.mark;
          delete tile.dataset.mark;
          const flip = tile.animate(
            [{ transform: "rotateX(0)" }, { transform: "rotateX(90deg)" }],
            { duration: 250, delay: i * 265, easing: "ease-in", fill: "forwards" },
          );
          flips.push(flip.finished.then(() => {
            tile.dataset.mark = mark;
            flip.cancel();
            return tile.animate([{ transform: "rotateX(-90deg)" }, { transform: "rotateX(0)" }],
              { duration: 250, easing: "ease-out" }).finished;
          }));
        }
      }
      await Promise.all(flips);
    }
    if (disposed) return;
    paint();
  }

  function reject(reason) {
    message(reason);
    if (!reduced()) {
      const row = tiles[game.guesses.length];
      row.getAnimations().forEach((a) => a.cancel());
      row.animate([0, -1, 2, -4, 4, -4, 4, -4, 2, -1, 0].map((x) => ({
        transform: `translateX(${x * 1.7}px)`,
      })), { duration: 600 });
    }
  }

  async function submit() {
    if (entry.length !== 5) return reject("Not enough letters");
    busy = true;
    const index = game.guesses.length;
    try {
      const state = await api("move", { ...id(), move: entry, options: { hard: settings.hard } });
      if (disposed) return;
      game = state;
      if (game.guesses.length === index && !game.conflict)
        return reject(game.note === "Unknown word" ? "Not in word list" : game.note);
      entry = "";
      if (!game.practice) {
        delete history[day];
        history[day] = [game.guesses.length, game.outcome];
      }
      if (game.conflict) {
        paint();
        return message("Puzzle updated");
      }
      const row = tiles[index];
      for (let i = 0; i < 5; ++i) row.children[i].dataset.mark = marks[game.guesses[index][1][i]];
      await reveal(index);
      if (disposed || !game.outcome) return;
      const won = game.outcome === "won";
      message(won ? ["Genius", "Magnificent", "Impressive", "Splendid", "Great", "Phew"][index] : game.result, 1500);
      if (won && !reduced()) {
        [...row.children].forEach((tile, i) => {
          tile.animate([0, -52, 9, -18, 2, 0].map((y) => ({ transform: `translateY(${y}%)` })),
            { duration: 640, delay: i * 100, easing: "ease-in-out" });
        });
      }
      resultsTimer = setTimeout(() => {
        if (!disposed && !dialog.open) results();
      }, reduced() ? 600 : 2000);
    } catch (e) {
      if (!disposed) message(e.message, 2800);
    } finally {
      busy = false;
    }
  }

  function input(key) {
    if (!game || game.outcome || busy || dialog.open) return;
    if (key === "Enter") return submit();
    const row = tiles[game.guesses.length];
    const erase = key === "Backspace";
    if (erase ? !entry.length : entry.length === 5 || !/^[A-Z]$/.test(key)) return;
    const tile = row.children[entry.length - Number(erase)];
    entry = erase ? entry.slice(0, -1) : entry + key;
    tile.textContent = erase ? "" : key;
    tile.setAttribute("aria-label", erase ? "Blank" : key);
    if (!erase && !reduced()) tile.animate(
      [{ transform: "scale(.84)" }, { transform: "scale(1.11)" }, { transform: "scale(1)" }],
      { duration: 110 },
    );
  }

  function archive() {
    if (busy || !dates?.length) return;
    modal("archive", "Wordle archive");
    const months = [...new Set(dates.map((stamp) => stamp.slice(0, 7)))];
    let month = day.slice(0, 7);
    const nav = node("div", "f-month");
    const select = node("select");
    select.setAttribute("aria-label", "Month and year");
    for (const m of months)
      select.add(new Option(dateLabel(m + "-01", { month: "long", year: "numeric" }), m));
    const prev = button("‹", () => draw(select.selectedIndex - 1));
    const next = button("›", () => draw(select.selectedIndex + 1));
    prev.setAttribute("aria-label", "Previous month");
    next.setAttribute("aria-label", "Next month");
    nav.append(prev, select, next);
    const days = node("div", "f-days");
    const legend = node("div", "f-legend");
    for (const [type, label] of [["won", "Solved"], ["pending", "Started"], ["lost", "Missed"]])
      legend.append(node("span", type, label));
    const unplayed = dates.filter((d) => !history[d] && d !== day);
    const random = button("Random unplayed puzzle", () => open(unplayed[Math.floor(Math.random() * unplayed.length)]), "f-primary");
    random.disabled = !unplayed.length;
    content.append(nav, days, legend, random);
    select.onchange = () => draw(select.selectedIndex);
    draw(months.indexOf(month));
    function draw(index) {
      month = months[index];
      select.value = month;
      prev.disabled = index === 0;
      next.disabled = index === months.length - 1;
      days.replaceChildren();
      for (const weekday of ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"])
        days.append(node("small", "", weekday));
      const date = new Date(month + "-01T00:00Z");
      while (date.toISOString().startsWith(month)) {
        const stamp = date.toISOString().slice(0, 10);
        const d = date.getUTCDate();
        const b = button(d, () => open(stamp));
        if (d === 1) b.style.gridColumnStart = 1 + (date.getUTCDay() + 6) % 7;
        b.disabled = !dates.includes(stamp);
        b.dataset.day = stamp;
        const [count, outcome] = history[stamp] || [];
        if (count) b.className = outcome || "pending";
        if (stamp === day) b.setAttribute("aria-current", "date");
        b.title = dateLabel(stamp) + (b.disabled ? "" : " · #" + puzzleNumber(stamp)) +
          (count ? " · " + (outcome || "in progress") + " · " + count + "/6" : "");
        b.setAttribute("aria-label", b.title);
        days.append(b);
        date.setUTCDate(d + 1);
      }
    }
  }

  function options() {
    modal("options", "Settings");
    const rows = [
      ["hard", "Hard Mode", "Use all revealed letters in your next guesses."],
      ["dark", "Dark Theme"],
      ["contrast", "High Contrast Mode", "Use orange and blue for clearer feedback."],
      ["touch", "Onscreen Keyboard Input Only", "Ignore letter keys on a physical keyboard."],
    ];
    for (const [key, label, hint] of rows) {
      const row = node("label");
      const text = node("span", "", label);
      const toggle = node("input");
      toggle.type = "checkbox";
      toggle.setAttribute("role", "switch");
      toggle.disabled = key === "hard" && (!!game.guesses.length || busy);
      toggle.checked = key === "hard" && game.guesses.length ? game.hard : settings[key];
      if (hint) text.append(node("small", "", toggle.disabled ? "Set before your first guess." : hint));
      toggle.onchange = () => {
        settings[key] = toggle.checked;
        theme();
        try { localStorage.setItem("boerdom-five", JSON.stringify(settings)); } catch {}
      };
      row.append(text, toggle);
      content.append(row);
    }
    content.append(node("small", "f-edition", `#${game.record.number} · ${dateLabel(day)}`));
  }

  function help() {
    modal("help", "How to play");
    content.append(node("p", "", "Guess a five-letter word in six tries. Press Enter after each guess."));
    for (const [word, i, mark, hint] of [
      ["CLOUD", 0, "correct", "C is in the right spot."],
      ["PAPER", 1, "present", "A belongs in a different spot."],
      ["FLINT", 3, "absent", "N is missing or already counted."],
    ]) {
      const row = node("div", "f-example");
      for (const c of word) row.append(node("b", "f-tile", c));
      row.children[i].dataset.mark = mark;
      content.append(row, node("p", "", hint));
    }
    content.append(node("p", "", "Pick a past date with the calendar. Friends in this channel can see your colours, never your letters. Only your first result counts."));
  }

  async function hint() {
    if (busy) return;
    const url = reviewUrl(day);
    if (!sdk) return window.open(url, "_blank", "noopener,noreferrer");
    try {
      await sdk.commands.openExternalLink({ url });
    } catch {
      message("Couldn’t open the Wordle review.");
    }
  }

  async function copy(text, b, confirmation) {
    try {
      await navigator.clipboard.writeText(text);
      b.textContent = confirmation;
    } catch {
      const area = node("textarea");
      area.value = text;
      area.readOnly = true;
      area.setAttribute("aria-label", "Copy this text");
      b.after(area);
      area.select();
      b.textContent = "Select text";
      b.onclick = () => area.select();
    }
  }

  async function invite() {
    if (busy) return;
    if (sdk) {
      try {
        await api("invite", id());
        await sdk.commands.openInviteDialog();
      } catch {
        if (!disposed) message("Use Invite to Activity in Discord, then pick " + dateLabel(day) + ".", 3500);
      }
    } else {
      modal("invite", "Invite friends");
      const url = new URL(location.pathname, location.origin);
      url.searchParams.set("wordle", day);
      const share = button("Copy local invite", () => copy(url.href, share, "Link copied"), "f-primary");
      content.append(node("p", "", "Open the link in another tab on this computer to join as a guest. In Discord this opens the invite dialog."), share);
    }
  }

  function renderFriends() {
    friends.replaceChildren();
    for (const p of players.filter((p) => !p.me)) {
      const b = button("", results, "f-friend");
      b.title = `${p.name} · ${p.outcome === "lost" ? "X" : p.marks.length / 5}/6`;
      b.setAttribute("aria-label", b.title);
      b.append(portrait(p.name, photos), miniGrid(p.marks));
      friends.append(b);
    }
    if (dialog.open && dialog.dataset.view === "stats") renderCards();
  }

  function renderCards() {
    const cards = $(".f-cards");
    cards.replaceChildren();
    const others = players.filter((p) => !p.me);
    const me = players.find((p) => p.me);
    const own = {
      me: true, name: me?.name || "You", outcome: game.outcome, hard: game.hard,
      marks: game.guesses.map(([, m]) => m.join("")).join(""),
    };
    const score = (p) => p.outcome === "won" ? p.marks.length / 5 : p.outcome ? 7 : 8;
    for (const p of [own, ...others].sort((a, b) => score(a) - score(b))) {
      const card = node("div", "f-card");
      if (p.me) card.classList.add("mine");
      const name = p.me ? (game.practice ? "You · retry" : "You") : p.name;
      const result = (p.outcome === "lost" ? "X" : p.marks.length / 5) + "/6" + (p.hard ? "*" : "");
      card.append(portrait(p.name, photos), node("b", "", name), miniGrid(p.marks),
        node("small", "", result + (p.outcome ? "" : " …")));
      cards.append(card);
    }
  }

  function results() {
    if (busy && !game.outcome) return;
    modal("stats", "Channel stats");
    content.append(node("div", "f-when", `${dateLabel(day)} · #${game.record.number}`));
    if (game.outcome === "lost") content.append(node("strong", "", game.result));
    content.append(node("div", "f-cards"));
    renderCards();
    if (game.outcome) {
      const share = button("Share", () => copy(shareText(game, settings.contrast), share, "Copied!"), "f-share");
      content.append(share);
    }
    const totals = stats(history);
    const summary = node("div", "f-numbers");
    for (const [label, value] of [["Played", totals.played], ["Win rate", totals.rate + "%"],
      ["Current streak", totals.streak], ["Best streak", totals.best]]) {
      const stat = node("div");
      stat.append(node("strong", "", value), node("small", "", label));
      summary.append(stat);
    }
    content.append(node("h3", "", "Your archive stats"), summary);
    const choices = node("div", "f-actions");
    if (game.outcome) choices.append(button("Retry", () => open(day, true)));
    choices.append(button("Archive", archive, "f-primary"));
    content.append(choices);
  }

  async function follow() {
    watch?.abort();
    if (disposed || document.hidden || !game || play.hidden) return;
    watch = new AbortController();
    const { signal } = watch;
    while (!signal.aborted) {
      try {
        const data = await api("players", { game: "five", day, since: version }, signal);
        if (signal.aborted) return;
        version = data.version;
        if (data.players) {
          players = data.players;
          photos = data.photos;
          renderFriends();
        }
      } catch (error) {
        if (signal.aborted || error.status === 401 || error.status === 403) return;
        await delay(5000);
      }
    }
  }

  function keydown(event) {
    const key = event.key;
    if (dialog.open) {
      if (dialog.dataset.view === "archive") {
        if (key === "[" || key === "]") {
          event.preventDefault();
          $(".f-month " + (key === "[" ? "button:first-child" : "button:last-child")).click();
        }
        const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[key];
        if (step && !event.target.matches("select")) {
          event.preventDefault();
          const days = [...content.querySelectorAll("[data-day]:enabled")];
          const index = days.indexOf(event.target);
          (index < 0 ? $(".f-days [aria-current]") || days[0] : days[index + step])?.focus();
        }
      }
      return;
    }
    if (key === "Escape") return home();
    if (key === "Enter" && !entry && event.target.matches("button:focus-visible")) return;
    if (key === "[" || key === "]") return archive();
    if (play.hidden) {
      if (key === "Enter" && !start.hidden) $(".f-primary").click();
      if (key === "a" && !start.hidden) archive();
      return;
    }
    if (key === "?") return help();
    if (key === "`") return options();
    if (settings.touch || event.isComposing) return;
    if (/^[a-z]$/i.test(key) || ["Enter", "Backspace", "Delete"].includes(key)) {
      event.preventDefault();
      input(key.length === 1 ? key.toUpperCase() : key === "Delete" ? "Backspace" : key);
    }
  }

  document.addEventListener("visibilitychange", follow);
  init();
  return {
    keydown,
    dispose() {
      disposed = true;
      document.removeEventListener("visibilitychange", follow);
      watch?.abort();
      dialog.close();
      clearTimeout(toastTimer);
      clearTimeout(resultsTimer);
      root.hidden = toast.hidden = true;
    },
  };
}
