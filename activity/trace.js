// A held stroke is editable until release. Only bridge missed samples on a straight line.
export function extendPath(game, path, target, trim, bridge) {
  const { size: n, labels } = game;
  const start = path.at(-1);
  if (start === target) return;
  // Fast reversals can skip a corner. The existing path already defines the way back.
  const revisit = path.indexOf(target);
  if (revisit >= 0) {
    if (trim) path.length = revisit + 1;
    return;
  }
  const dx = (target % n) - (start % n);
  const dy = Math.floor(target / n) - Math.floor(start / n);
  if ((dx && dy) || (!bridge && Math.abs(dx + dy) > 1)) return;
  const step = Math.sign(dx) || Math.sign(dy) * n;
  while (path.at(-1) !== target) {
    const head = path.at(-1);
    const i = head + step;
    const previous = path.indexOf(i);
    if (previous >= 0) {
      if (!trim) return;
      path.length = previous + 1;
      continue;
    }
    if (game.kind === "trails") {
      if (game.cells[i] === "·" || game.found.some((word) => word.includes(i))) return;
    } else {
      if (game.walls.some(([a, b]) => a === Math.min(head, i) && b === Math.max(head, i))) return;
      if (labels[i]) {
        const next = 1 + path.filter((j) => labels[j]).length;
        if (labels[i] !== next || (next === Object.keys(labels).length && path.length !== n * n - 1)) return;
      }
    }
    path.push(i);
  }
}

// Walk back to the shared prefix, then submit just the surviving branch.
export function zipRoute(original, path, n) {
  let common = 1;
  while (common < path.length && original[common] === path[common]) common++;
  const cells = original.slice(common - 1).reverse().concat(path.slice(common));
  const direction = { 1: "R", "-1": "L", [n]: "D", [-n]: "U" };
  return cells.slice(1).map((i, j) => direction[i - cells[j]]).join("");
}
