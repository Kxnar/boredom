export const names = {
  overall: "Overall", binary: "Binairo+", crowns: "Crowns", circuit: "Circuit",
  patches: "Patchwork", sudoku: "Mini Sudoku", fusion: "Fusion", five: "Five",
};
export type Category = keyof typeof names;
type Game = Exclude<Category, "overall">;
export const hour = 3_600_000;

export type Row = {
  rank: number;
  alias: string;
  solved: number;
  elapsed_ms: number;
  guesses: number | null;
};
type Board = { top: Row[]; me: Row | null };
type Ranked = Row & { category: Category; mine: number };
type Attempt = {
  game: Game;
  status: "started" | "won" | "lost" | "abandoned";
  elapsed_ms: number | null;
  guesses: number | null;
};
type Times = { game: Game; best_ms: number; avg_ms: number };
type Totals = {
  played: number; won: number; streak: number; longest_streak: number; sweeps: number;
};

// Each player can win each game at most once per day. Rank before limiting
// so the requesting player can see their position even outside the top ten.
function rankings(db: D1Database, day: string, player: string | null) {
  return db.prepare(`
    WITH wins AS (
      SELECT game, player_id, elapsed_ms, guesses FROM attempts
      WHERE day = ?1 AND status = 'won'
    ), scores(category, player_id, solved, elapsed_ms, guesses) AS (
      SELECT game, player_id, 1, elapsed_ms, guesses FROM wins
      UNION ALL
      SELECT 'overall', player_id, COUNT(*), SUM(elapsed_ms), NULL
      FROM wins GROUP BY player_id
    ), ranked AS (
      SELECT *, ROW_NUMBER() OVER (
        PARTITION BY category ORDER BY solved DESC, elapsed_ms, player_id
      ) AS rank FROM scores
    )
    SELECT category, rank, alias, solved, elapsed_ms, guesses, player_id IS ?2 AS mine
    FROM ranked JOIN players ON players.id = ranked.player_id
    WHERE rank <= 10 OR player_id = ?2
    ORDER BY category, rank
  `).bind(day, player);
}

function boards(rows: Ranked[]) {
  const result = {} as Record<Category, Board>;
  for (const category of Object.keys(names) as Category[]) {
    result[category] = { top: [], me: null };
  }
  for (const { category, mine, ...row } of rows) {
    if (row.rank <= 10) result[category].top.push(row);
    if (mine) result[category].me = row;
  }
  return result;
}

export async function publicBoards(db: D1Database, day: string) {
  return boards((await rankings(db, day, null).all<Ranked>()).results);
}

// Subtracting the sequence number gives consecutive winning dates the same
// group. A streak ending yesterday stays alive while today's games are open.
const stats = `
  WITH days AS (
    SELECT day, SUM(status = 'won') AS wins, COUNT(*) AS played
    FROM attempts
    WHERE player_id = ?1 AND day <= ?2 AND (status != 'started' OR started_at <= ?3)
    GROUP BY day
  ), winning_days AS (
    SELECT day, julianday(day) - ROW_NUMBER() OVER (ORDER BY day) AS run
    FROM days WHERE wins > 0
  ), streaks AS (
    SELECT MAX(day) AS last_day, COUNT(*) AS length FROM winning_days GROUP BY run
  )
  SELECT COALESCE(SUM(played), 0) AS played, COALESCE(SUM(wins), 0) AS won,
         COUNT(*) FILTER (WHERE wins = 7) AS sweeps,
         COALESCE((SELECT MAX(length) FROM streaks), 0) AS longest_streak,
         COALESCE((SELECT MAX(length) FROM streaks WHERE last_day >= date(?2, '-1 day')), 0) AS streak
  FROM days
`;

export async function snapshot(db: D1Database, player: string, day: string, now: number) {
  const cutoff = now - hour;
  const [identity, daily, scores, totals, times] = await db.batch([
    db.prepare("SELECT alias FROM players WHERE id = ?").bind(player),
    db.prepare(`
      SELECT game, elapsed_ms, guesses,
             CASE WHEN status = 'started' AND started_at <= ?3 THEN 'abandoned'
                  ELSE status END AS status
      FROM attempts WHERE player_id = ?1 AND day = ?2
    `).bind(player, day, cutoff),
    rankings(db, day, player),
    db.prepare(stats).bind(player, day, cutoff),
    db.prepare(`
      SELECT game, MIN(elapsed_ms) AS best_ms, ROUND(AVG(elapsed_ms)) AS avg_ms
      FROM attempts WHERE player_id = ? AND day <= ? AND status = 'won' GROUP BY game
    `).bind(player, day),
  ]);
  const attempts: Partial<Record<Game, Omit<Attempt, "game">>> = {};
  for (const { game, ...result } of daily.results as Attempt[]) attempts[game] = result;
  const games: Partial<Record<Game, Omit<Times, "game">>> = {};
  for (const { game, ...result } of times.results as Times[]) games[game] = result;
  return {
    alias: (identity.results[0] as { alias: string }).alias,
    day, as_of_ms: now, attempts, boards: boards(scores.results as Ranked[]),
    stats: { ...totals.results[0] as Totals, games },
  };
}
