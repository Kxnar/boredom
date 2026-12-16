export const names = {
  overall: "Overall", binary: "Binairo+", crowns: "Crowns", circuit: "Circuit",
  patches: "Patchwork", sudoku: "Mini Sudoku", fusion: "Fusion", five: "Five",
};
export const activityGames = ["trails", "ladder", "link"] as const;
export type Category = keyof typeof names;
type BoardKey = Category | typeof activityGames[number];
type Game = Exclude<Category, "overall">;
export const hour = 3_600_000;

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
type Ranked = Row & { category: BoardKey; mine: number };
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
function rankings(db: D1Database, day: string, player: string | null, scope = "ssh") {
  return db.prepare(`
    WITH wins AS (
      SELECT game, player_id, elapsed_ms, guesses FROM attempts JOIN players ON players.id = player_id
      WHERE day = ?1 AND status = 'won' AND scope = ?3 AND (?3 = 'ssh' OR game != 'five')
    ), scores(category, player_id, solved, elapsed_ms, guesses) AS (
      SELECT game, player_id, 1, elapsed_ms, guesses FROM wins
      UNION ALL
      SELECT 'overall', player_id, COUNT(*), SUM(elapsed_ms), NULL
      FROM wins GROUP BY player_id
    ), ranked AS (
      SELECT *, RANK() OVER (
        PARTITION BY category ORDER BY solved DESC,
          CASE WHEN ?3 != 'ssh' AND category = 'five' THEN guesses END,
          elapsed_ms, CASE WHEN ?3 = 'ssh' THEN player_id END
      ) AS rank FROM scores
    )
    SELECT category, rank, COALESCE(username, alias) AS alias, solved, elapsed_ms, guesses, player_id IS ?2 AS mine
    FROM ranked JOIN players ON players.id = ranked.player_id
    WHERE rank <= 10 OR player_id = ?2
    ORDER BY category, rank, player_id
  `).bind(day, player, scope);
}

function boards(rows: Ranked[], discord = false) {
  const result = {} as Record<BoardKey, Board>;
  for (const category of [...Object.keys(names), ...(discord ? activityGames : [])] as BoardKey[]) {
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
         COUNT(*) FILTER (WHERE wins = ?4) AS sweeps,
         COALESCE((SELECT MAX(length) FROM streaks), 0) AS longest_streak,
         COALESCE((SELECT MAX(length) FROM streaks WHERE last_day >= date(?2, '-1 day')), 0) AS streak
  FROM days
`;

export async function snapshot(db: D1Database, player: string, day: string, now: number, scope = "ssh") {
  const cutoff = scope === "ssh" ? now - hour : Date.parse(day) - 1;
  const [identity, daily, scores, totals, times] = await db.batch([
    db.prepare("SELECT COALESCE(username, alias) AS alias FROM players WHERE id = ?").bind(player),
    db.prepare(`
      SELECT game, elapsed_ms, guesses,
             CASE WHEN status = 'started' AND started_at <= ?3 THEN 'abandoned'
                  ELSE status END AS status
      FROM attempts WHERE player_id = ?1 AND day = ?2 AND (?4 = 'ssh' OR game != 'five')
    `).bind(player, day, cutoff, scope),
    rankings(db, day, player, scope),
    db.prepare(stats).bind(player, day, cutoff, scope === "ssh" ? 7 : 9),
    db.prepare(`
      SELECT game, MIN(elapsed_ms) AS best_ms, ROUND(AVG(elapsed_ms)) AS avg_ms
      FROM attempts WHERE player_id = ? AND day <= ? AND status = 'won' AND elapsed_ms IS NOT NULL GROUP BY game
    `).bind(player, day),
  ]);
  const attempts: Partial<Record<Game, Omit<Attempt, "game">>> = {};
  for (const { game, ...result } of daily.results as Attempt[]) attempts[game] = result;
  const games: Partial<Record<Game, Omit<Times, "game">>> = {};
  for (const { game, ...result } of times.results as Times[]) games[game] = result;
  return {
    alias: (identity.results[0] as { alias: string }).alias,
    day, as_of_ms: now, attempts, boards: boards(scores.results as Ranked[], scope !== "ssh"),
    stats: { ...totals.results[0] as Totals, games },
  };
}

// Bot-only. Select the last completed Pacific day on the server, never from the client.
export async function recap(db: D1Database, scope: string, now: number) {
  const day = new Date(Date.parse(discordDay(now)) - 24 * hour).toISOString().slice(0, 10);
  const [rows, streak] = await db.batch([
    db.prepare(`
      SELECT player_id, username, game, elapsed_ms, guesses,
             RANK() OVER (PARTITION BY game ORDER BY guesses, elapsed_ms) AS rank
      FROM attempts JOIN players ON players.id = player_id
      WHERE scope = ? AND status = 'won' AND day = ?
      ORDER BY game, rank, username
    `).bind(scope, day),
    db.prepare(`
      WITH played AS (
        SELECT DISTINCT day FROM attempts JOIN players ON players.id = player_id
        WHERE scope = ?1 AND status = 'won' AND day <= ?2
      ), numbered AS (
        SELECT day, ROW_NUMBER() OVER (ORDER BY day DESC) AS n FROM played
      )
      SELECT COUNT(*) AS days FROM numbered WHERE julianday(?2) - julianday(day) = n - 1
    `).bind(scope, day),
  ]);
  return { day, wins: rows.results, streak: (streak.results[0] as {days:number}).days };
}
