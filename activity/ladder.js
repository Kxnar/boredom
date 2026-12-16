// Keep hit testing anchored to the slots while the words move between them.
export function bindLadder(board, move, status) {
  const rows = [...board.children];
  const distance = (a, b) => rows[b].offsetTop - rows[a].offsetTop;
  const translate = (y) => `translateY(${y}px)`;
  let picked = null, drag = null, pending = false;

  function select(i) {
    picked = i;
    rows.forEach((row, j) => row.setAttribute("aria-pressed", i === j));
    status(i === null ? "Drag to reorder · Tap two rows to swap" : "Tap another row to swap");
  }

  async function commit(a, b, insert = false) {
    pending = true;
    select(null);
    const first = rows[a], second = rows[b];
    const dy = distance(a, b);
    first.classList.remove("held");
    first.classList.add("moving");
    if (!insert) second.classList.add("drop");
    if (insert) {
      // The intervening words are already in their preview positions.
      first.style.transform = translate(dy);
    } else if (!first.animate || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      first.style.transform = translate(dy);
      second.style.transform = translate(-dy);
    } else {
      // Pass on opposite sides so both words stay legible as they cross.
      for (const [row, direction] of [[first, 1], [second, -1]]) {
        const y = direction * dy;
        const full = "inset(0 0% round 7px)";
        const narrow = "inset(0 26% round 7px)";
        const lane = (dy) => `translate(${direction * 25}%, ${dy}px)`;
        row.animate([
          { transform: translate(0), clipPath: full },
          { transform: lane(0), clipPath: narrow, offset: 0.25 },
          { transform: lane(y), clipPath: narrow, offset: 0.7 },
          { transform: translate(y), clipPath: full },
        ], { duration: 460, easing: "ease-in-out", fill: "forwards" });
      }
    }
    const animations = rows.flatMap(row => row.getAnimations?.() || []);
    try {
      const command = (insert ? "reorder " : "") + `${a + 1} ${b + 1}`;
      await move(command, Promise.allSettled(animations.map(animation => animation.finished)));
    } finally {
      // The server normally replaces these rows. Restore them if the request failed.
      for (const animation of animations) animation.cancel();
      first.classList.remove("moving");
      second.classList.remove("drop");
      for (const row of rows) row.style.transform = "";
      pending = false;
    }
  }

  function tap(i) {
    if (pending || drag) return;
    if (picked === null || picked === i) select(picked === i ? null : i);
    else commit(picked, i);
  }

  function track(e) {
    if (drag?.id !== e.pointerId) return;
    const dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(e.clientX - drag.x, dy) < 7) return;
    if (!drag.moved) select(null);
    drag.moved = true;
    const { i, left, right, top } = drag;
    const y = e.clientY - top;
    const last = rows.length - 2;
    rows[i].style.transform = translate(Math.max(distance(i, 1), Math.min(distance(i, last), dy)));
    // Include the gaps between rows. Outside the middle slots, release cancels.
    let target = null;
    if (e.clientX >= left && e.clientX <= right && y >= rows[1].offsetTop &&
        y < rows[last].offsetTop + rows[last].offsetHeight) {
      target = 1;
      while (target < last && y >= (rows[target].offsetTop + rows[target].offsetHeight +
          rows[target + 1].offsetTop) / 2) target++;
      if (target === i) target = null;
    }
    if (target === drag.target) return;
    drag.target = target;
    const end = target ?? i;
    const step = Math.sign(end - i);
    rows.forEach((row, j) => {
      if (j === i || row.disabled) return;
      const shifted = j >= Math.min(i, end) && j <= Math.max(i, end);
      row.style.transform = shifted ? translate(distance(j, j - step)) : "";
    });
  }

  function cancel() {
    if (!drag) return;
    for (const row of rows) row.style.transform = "";
    rows[drag.i].classList.remove("held");
    drag = null;
  }

  select(null);
  rows.forEach((row, i) => {
    if (row.disabled) return;
    row.onpointerdown = (e) => {
      if (pending || drag || !e.isPrimary || e.button !== 0) return;
      e.preventDefault();
      row.setPointerCapture(e.pointerId);
      const { left, right, top } = board.getBoundingClientRect();
      drag = { id: e.pointerId, i, x: e.clientX, y: e.clientY, left, right, top, target: null };
      row.classList.add("held");
    };
    row.onpointermove = track;
    row.onpointerup = (e) => {
      if (drag?.id !== e.pointerId) return;
      track(e);
      const { moved, target } = drag;
      if (target !== null) {
        drag = null;
        commit(i, target, true);
      } else {
        cancel();
        if (!moved) tap(i);
      }
    };
    row.onpointercancel = row.onlostpointercapture = (e) => {
      if (drag?.id === e.pointerId) cancel();
    };
    // Pointer taps already ran on release. Keep synthetic button activation accessible.
    row.onclick = (e) => { if (e.detail === 0) tap(i); };
    row.oncontextmenu = (e) => e.preventDefault();
  });
  return cancel;
}

// Sessions on an older bot can finish without restarting it and losing their round.
export async function reorderWithSwaps(command, send, prompt) {
  const [, from, to] = command.split(" ").map(Number);
  const step = Math.sign(to - from);
  const words = prompt.map(line => line.trim().split(/\s+/).at(-1)).slice(1, -1);
  const swaps = [];
  for (let i = from; i !== to; i += step) {
    swaps.push([i, i + step]);
    words.splice(i + step - 2, 0, words.splice(i - 2, 1)[0]);
    // Avoid unlocking the ends halfway through a drag past a valid ladder.
    if (i + step !== to && words.every((word, j) => !j ||
        [...word].filter((c, k) => c !== words[j - 1][k]).length === 1)) {
      swaps.length = 0;
      for (let j = to; j !== from; j -= step) swaps.push([from, j]);
      break;
    }
  }
  let state;
  for (const [a, b] of swaps) {
    state = await send(`${a} ${b}`, state?.revision);
    if (state.conflict || state.stage !== "sort") break;
  }
  return state;
}
