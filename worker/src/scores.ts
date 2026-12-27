export const names = {
  overall: "Overall", binary: "Binairo+", crowns: "Crowns", circuit: "Circuit",
  patches: "Patchwork", sudoku: "Mini Sudoku", fusion: "Fusion", five: "Five",
};
export const activityGames = ["trails", "ladder", "link"] as const;
export type Category = keyof typeof names;
type BoardKey = Category | typeof activityGames[number];
type Game = Exclude<Category, "overall">;
export const hour = 3_600_000;
const dayMs = 24 * hour;

const pacific = new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Los_Angeles" });
export function discordDay(now: number) {
  return pacific.format(now);
}

export type Row = {
  rank: number;
  alias: string;
  solved: number;
  elapsed_ms: number | null;
  guesses: number | null;
};
type Board = { top: Row[]; me: Row | null };
type Attempt = {
  game: Game;
  status: "started" | "won" | "lost" | "abandoned";
  elapsed_ms: number | null;
  guesses: number | null;
};
type HistoryRow = {
  day: string;
  game: Game;
  status: "started" | "won" | "lost" | "abandoned";
  started_at: number;
  elapsed_ms: number | null;
  guesses: number | null;
};
type WinRow = {
  game: Exclude<BoardKey, "overall">;
  player_id: string;
  alias: string;
  elapsed_ms: number | null;
  guesses: number | null;
};
type ScoreEntry = {
  player_id: string;
  alias: string;
  solved: number;
  elapsed_ms: number | null;
  guesses: number | null;
};
type RecapWinRow = {
  player_id: string;
  username: string | null;
  game: string;
  elapsed_ms: number | null;
  guesses: number | null;
};
type Times = { game: Game; best_ms: number; avg_ms: number };
type Totals = {
  played: number; won: number; streak: number; longest_streak: number; sweeps: number;
};

// SQLite TEXT order is UTF-8 / codepoint order with NULLs sorting first in ASC.
function cmpStr(a: string | null, b: string | null) {
  if (a === b) return 0;
  if (a === null) return -1;
  if (b === null) return 1;
  return a < b ? -1 : 1;
}

function cmpNum(a: number | null, b: number | null) {
  if (a === b) return 0;
  if (a === null) return -1;
  if (b === null) return 1;
  return a - b;
}

function rankCategory(entries: ScoreEntry[], category: BoardKey, player: string | null, discord: boolean): Board {
  const useGuesses = discord && category === "five";
  entries.sort((a, b) =>
    (b.solved - a.solved) ||
    (useGuesses ? cmpNum(a.guesses, b.guesses) : 0) ||
    cmpNum(a.elapsed_ms, b.elapsed_ms) ||
    cmpStr(a.player_id, b.player_id),
  );
  const top: Row[] = [];
  let me: Row | null = null;
  let rank = 0;
  let prev: ScoreEntry | null = null;
  for (let i = 0; i < entries.length; i++) {
    const entry = entries[i];
    const tied = prev !== null &&
      prev.solved === entry.solved &&
      (!useGuesses || prev.guesses === entry.guesses) &&
      prev.elapsed_ms === entry.elapsed_ms &&
      (discord || prev.player_id === entry.player_id);
    if (!tied) rank = i + 1;
    prev = entry;
    if (rank <= 10 || entry.player_id === player) {
      const row: Row = {
        rank, alias: entry.alias, solved: entry.solved,
        elapsed_ms: entry.elapsed_ms, guesses: entry.guesses,
      };
      if (rank <= 10) top.push(row);
      if (entry.player_id === player) me = row;
    }
  }
  return { top, me };
}

function buildBoards(wins: WinRow[], player: string | null, discord: boolean) {
  const byCategory = new Map<BoardKey, ScoreEntry[]>();
  const overall = new Map<string, ScoreEntry>();
  const keys = [...Object.keys(names), ...(discord ? activityGames : [])] as BoardKey[];
  for (const key of keys) byCategory.set(key, []);
  for (const w of wins) {
    byCategory.get(w.game)?.push({
      player_id: w.player_id, alias: w.alias, solved: 1,
      elapsed_ms: w.elapsed_ms, guesses: w.guesses,
    });
    const agg = overall.get(w.player_id);
    if (agg) {
      agg.solved += 1;
      if (w.elapsed_ms !== null) agg.elapsed_ms = (agg.elapsed_ms ?? 0) + w.elapsed_ms;
    } else {
      overall.set(w.player_id, {
        player_id: w.player_id, alias: w.alias, solved: 1,
        elapsed_ms: w.elapsed_ms, guesses: null,
      });
    }
  }
  byCategory.set("overall", [...overall.values()]);
  const result = {} as Record<BoardKey, Board>;
  for (const key of keys) result[key] = rankCategory(byCategory.get(key)!, key, player, discord);
  return result;
}

// SSH scales with today's wins (daily_wins -> players_scope_id_name); Discord
// guilds are scoped small so driving from players avoids scanning other guilds.
function winsQuery(db: D1Database, day: string, scope: string) {
  if (scope === "ssh") {
    return db.prepare(`
      SELECT game, player_id, COALESCE(players.username, players.alias) AS alias, elapsed_ms, guesses
      FROM attempts CROSS JOIN players ON players.id = player_id
      WHERE day = ?1 AND status = 'won' AND scope = 'ssh'
    `).bind(day);
  }
  return db.prepare(`
    SELECT game, player_id, COALESCE(players.username, players.alias) AS alias, elapsed_ms, guesses
    FROM players CROSS JOIN attempts ON player_id = players.id
    WHERE scope = ?2 AND day = ?1 AND status = 'won' AND game != 'five'
  `).bind(day, scope);
}

export async function publicBoard(db: D1Database, day: string, category: Category) {
  if (category === "overall") {
    const { results } = await winsQuery(db, day, "ssh").all<WinRow>();
    const overall = new Map<string, ScoreEntry>();
    for (const w of results) {
      const agg = overall.get(w.player_id);
      if (agg) {
        agg.solved += 1;
        if (w.elapsed_ms !== null) agg.elapsed_ms = (agg.elapsed_ms ?? 0) + w.elapsed_ms;
      } else {
        overall.set(w.player_id, {
          player_id: w.player_id, alias: w.alias, solved: 1,
          elapsed_ms: w.elapsed_ms, guesses: null,
        });
      }
    }
    return rankCategory([...overall.values()], "overall", null, false).top;
  }
  const { results } = await db.prepare(`
    SELECT game, player_id, COALESCE(players.username, players.alias) AS alias, elapsed_ms, guesses
    FROM attempts CROSS JOIN players ON players.id = player_id
    WHERE day = ?1 AND game = ?2 AND status = 'won' AND scope = 'ssh'
  `).bind(day, category).all<WinRow>();
  const entries = results.map(w => ({
    player_id: w.player_id, alias: w.alias, solved: 1,
    elapsed_ms: w.elapsed_ms, guesses: w.guesses,
  }));
  return rankCategory(entries, category, null, false).top;
}

export async function publicBoards(db: D1Database, day: string) {
  return buildBoards((await winsQuery(db, day, "ssh").all<WinRow>()).results, null, false);
}

function summarizeHistory(rows: HistoryRow[], day: string, cutoff: number, scope: string) {
  const attempts: Partial<Record<Game, Omit<Attempt, "game">>> = {};
  const dayCounts = new Map<string, { played: number; wins: number }>();
  const timeAgg = new Map<Game, { best: number; sum: number; count: number }>();

  for (const r of rows) {
    if (r.day === day && (scope === "ssh" || r.game !== "five")) {
      attempts[r.game] = {
        elapsed_ms: r.elapsed_ms,
        guesses: r.guesses,
        status: r.status === "started" && r.started_at <= cutoff ? "abandoned" : r.status,
      };
    }
    if (r.status !== "started" || r.started_at <= cutoff) {
      const bucket = dayCounts.get(r.day);
      const won = r.status === "won" ? 1 : 0;
      if (bucket) {
        bucket.played += 1;
        bucket.wins += won;
      } else {
        dayCounts.set(r.day, { played: 1, wins: won });
      }
    }
    if (r.status === "won" && r.elapsed_ms !== null) {
      const agg = timeAgg.get(r.game);
      if (agg) {
        if (r.elapsed_ms < agg.best) agg.best = r.elapsed_ms;
        agg.sum += r.elapsed_ms;
        agg.count += 1;
      } else {
        timeAgg.set(r.game, { best: r.elapsed_ms, sum: r.elapsed_ms, count: 1 });
      }
    }
  }

  const sweepGoal = scope === "ssh" ? 7 : 9;
  let played = 0;
  let won = 0;
  let sweeps = 0;
  const winDays: number[] = [];
  for (const [d, c] of dayCounts) {
    played += c.played;
    won += c.wins;
    if (c.wins === sweepGoal) sweeps += 1;
    if (c.wins > 0) winDays.push(Math.floor(Date.parse(d) / dayMs));
  }
  winDays.sort((a, b) => a - b);

  const targetDay = Math.floor(Date.parse(day) / dayMs);
  let longest = 0;
  let current = 0;
  let run = 0;
  for (let i = 0; i < winDays.length; i++) {
    run = i > 0 && winDays[i] === winDays[i - 1] + 1 ? run + 1 : 1;
    if (run > longest) longest = run;
    if (winDays[i] >= targetDay - 1 && run > current) current = run;
  }

  const games: Partial<Record<Game, Omit<Times, "game">>> = {};
  for (const [game, agg] of timeAgg) {
    games[game] = { best_ms: agg.best, avg_ms: Math.round(agg.sum / agg.count) };
  }
  const totals: Totals = { played, won, streak: current, longest_streak: longest, sweeps };
  return { attempts, stats: { ...totals, games } };
}

export async function snapshot(db: D1Database, player: string, day: string, now: number, scope = "ssh") {
  const cutoff = scope === "ssh" ? now - hour : Date.parse(day) - 1;
  const [identity, history, wins] = await db.batch([
    db.prepare("SELECT COALESCE(username, alias) AS alias FROM players WHERE id = ?").bind(player),
    db.prepare(`
      SELECT day, game, status, started_at, elapsed_ms, guesses
      FROM attempts WHERE player_id = ?1 AND day <= ?2
    `).bind(player, day),
    winsQuery(db, day, scope),
  ]);
  const { attempts, stats } = summarizeHistory(history.results as HistoryRow[], day, cutoff, scope);
  return {
    alias: (identity.results[0] as { alias: string }).alias,
    day, as_of_ms: now, attempts,
    boards: buildBoards(wins.results as WinRow[], player, scope !== "ssh"),
    stats,
  };
}

// Bot-only. Select the last completed Pacific day on the server, never from the client.
export async function recap(db: D1Database, scope: string, now: number) {
  const day = new Date(Date.parse(discordDay(now)) - dayMs).toISOString().slice(0, 10);
  const [rows, streak] = await db.batch([
    db.prepare(`
      SELECT player_id, username, game, elapsed_ms, guesses
      FROM players CROSS JOIN attempts ON player_id = players.id
      WHERE scope = ? AND status = 'won' AND day = ?
    `).bind(scope, day),
    db.prepare(`
      WITH RECURSIVE numbered(day, n) AS (
        SELECT ?2, 1
        WHERE EXISTS (
          SELECT 1 FROM attempts CROSS JOIN players ON players.id = player_id
          WHERE day = ?2 AND status = 'won' AND scope = ?1
        )
        UNION ALL
        SELECT date(day, '-1 day'), n + 1
        FROM numbered
        WHERE EXISTS (
          SELECT 1 FROM attempts CROSS JOIN players ON players.id = player_id
          WHERE day = date(numbered.day, '-1 day') AND status = 'won' AND scope = ?1
        )
      )
      SELECT COALESCE(MAX(n), 0) AS days FROM numbered
    `).bind(scope, day),
  ]);

  const raw = rows.results as RecapWinRow[];
  raw.sort((a, b) =>
    cmpStr(a.game, b.game) ||
    cmpNum(a.guesses, b.guesses) ||
    cmpNum(a.elapsed_ms, b.elapsed_ms) ||
    cmpStr(a.username, b.username),
  );
  const wins = [];
  let rank = 0;
  let prev: RecapWinRow | null = null;
  let gameIdx = 0;
  for (const w of raw) {
    if (prev === null || prev.game !== w.game) {
      gameIdx = 0;
      rank = 1;
    } else if (prev.guesses !== w.guesses || prev.elapsed_ms !== w.elapsed_ms) {
      rank = gameIdx + 1;
    }
    gameIdx += 1;
    prev = w;
    wins.push({ ...w, rank });
  }
  return { day, wins, streak: (streak.results[0] as { days: number }).days };
}
