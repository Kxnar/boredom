// Mirror Game.merge for immediate feedback. Only the server can finish a round.
export function mergeError({ cells, size }, from, to) {
  const a = cells[from], b = cells[to];
  if (!a || !b) return "Empty space";
  const distance =
    Math.abs((from % size) - (to % size)) + Math.abs(Math.floor(from / size) - Math.floor(to / size));
  if (distance !== 1) return "Choose a neighbour";
  if (a < 0 && b < 0) return "Choose a number";
  if (a > 0 && b > 0 && a !== b) return "Numbers must match";
}

export function merge(game, from, to, warn) {
  const cells = game.cells.slice();
  const op = Math.min(cells[from], cells[to]);
  const value = Math.max(cells[from], cells[to]);
  cells[to] = op === -3 ? value + 2 : value * (op === -2 ? 4 : 2);
  cells[from] = 0;
  const finishing = cells.filter(Boolean).length === 1;
  const next = { cells, size: game.size };
  const dead = warn && !finishing && !cells.some(
    (v, i) => v && (!mergeError(next, i, i + 1) || !mergeError(next, i, i + game.size)),
  );
  return {
    ...game, cells, finishing, undo: !finishing,
    history: [...(game.history || []), game.cells],
    note: dead ? "No merges left · undo or restart" : "",
  };
}

export function restore(game) {
  const history = game.history.slice(0, -1);
  return { ...game, cells: game.history.at(-1), history, undo: history.length > 0, note: "" };
}

export function matches(prediction, state) {
  return !state.conflict && prediction.cells.length === state.cells.length &&
    prediction.cells.every((v, i) => v === state.cells[i]);
}

const translate = (x, y) => `translate(${x}px, ${y}px)`;
function animate(tile, frames, duration) {
  if (!tile.animate || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  return tile.animate(frames, { duration, easing: "cubic-bezier(.2,.75,.3,1)" });
}

export function press(board, game, first, event) {
  const source = board.children[first];
  for (const effect of source.getAnimations?.() || []) effect.cancel();
  const { clientX, clientY, pointerId, pointerType } = event;
  const threshold = pointerType === "touch" ? 10 : 5;
  // Keep hit areas stationary even while a tile is lifted or bouncing.
  const bounds = board.getBoundingClientRect();
  const gap = parseFloat(getComputedStyle(board).columnGap);
  const step = (bounds.width + gap) / game.size;
  let target = null, offset = null;
  source.classList.add("pressed");
  function track(e) {
    const dx = e.clientX - clientX, dy = e.clientY - clientY;
    if (!offset && Math.hypot(dx, dy) < threshold) return;
    offset = translate(dx, dy);
    source.classList.add("dragging");
    source.style.transform = offset + " scale(1.04)";
    const x = e.clientX - bounds.left, y = e.clientY - bounds.top;
    const next = x >= 0 && x < bounds.width && y >= 0 && y < bounds.height
      ? Math.floor((x + gap / 2) / step) + Math.floor((y + gap / 2) / step) * game.size
      : null;
    if (next === target) return;
    board.children[target]?.classList.remove("drop");
    target = next;
    if (target !== null && !mergeError(game, first, target)) board.children[target].classList.add("drop");
  }
  function cancel() {
    source.classList.remove("pressed", "dragging");
    source.style.transform = "";
    board.children[target]?.classList.remove("drop");
  }
  function release(e) {
    track(e);
    cancel();
    if (!offset) return { tap: true };
    const error = target === null || target === first ? "" : mergeError(game, first, target);
    if (error !== undefined) {
      animate(source, [{ transform: offset }, { transform: "none" }], 120);
      return { error };
    }
    return { target, offset };
  }
  return { pointerId, track, cancel, release };
}

export function selectTile(cell) {
  animate(cell, [{ transform: "scale(.94)" }, { transform: "scale(1.035)" }, { transform: "none" }], 145);
}

// The old tile is purely visual. The grid is already playable under the animation.
export function slide(board, from, to, source, offset) {
  const start = board.children[from], end = board.children[to];
  const finish = translate(end.offsetLeft - start.offsetLeft, end.offsetTop - start.offsetTop);
  const flight = animate(source, [
    { transform: (offset || "translate(0,0)") + " scale(1.04)", opacity: 1 },
    { opacity: 1, offset: .68 },
    { transform: finish + " scale(.84)", opacity: 0 },
  ], offset ? 95 : 150);
  if (!flight) return;
  source.removeAttribute("data-i");
  source.setAttribute("aria-hidden", "true");
  source.className = "cell flying";
  source.style.boxShadow = "";
  start.append(source);
  flight.onfinish = flight.oncancel = () => source.remove();
  animate(end, [
    { transform: "scale(1)" },
    { transform: "scale(.9)", offset: .55 },
    { transform: "scale(1.075)", offset: .88 },
    { transform: "none" },
  ], offset ? 155 : 190);
}

export function split(board, before, after) {
  const from = after.findIndex((v, i) => v && !before[i]);
  const to = after.findIndex((v, i) => before[i] && before[i] !== v);
  if (from < 0 || to < 0) return;
  const tile = board.children[from], origin = board.children[to];
  const start = translate(origin.offsetLeft - tile.offsetLeft, origin.offsetTop - tile.offsetTop);
  animate(tile, [{ transform: start + " scale(.82)" }, { transform: "none" }], 130);
  selectTile(origin);
}
