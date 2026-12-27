-- Additive covering and expression indexes for leaderboard, recap, compare,
-- and player-history queries. Safe to apply while an older Worker is live.

-- Covering lookup for /v1/compare on (scope, COALESCE(username, alias)).
CREATE INDEX IF NOT EXISTS players_scope_name
    ON players(scope, COALESCE(username, alias), id);

-- Covering lookup for player display names within a scope without heap fetches.
CREATE INDEX IF NOT EXISTS players_scope_id_name
    ON players(scope, id, username, alias);

-- Partial covering index for daily wins by day/game (SSH rankings, public boards, recap streak).
CREATE INDEX IF NOT EXISTS daily_wins
    ON attempts(day, game, player_id, elapsed_ms, guesses)
    WHERE status = 'won';

-- Partial covering index for guild-scoped daily wins (Discord rankings and recap wins).
CREATE INDEX IF NOT EXISTS player_day_wins
    ON attempts(player_id, day, game, elapsed_ms, guesses)
    WHERE status = 'won';

-- Covering index for per-player daily state, stats, and game-time aggregates.
CREATE INDEX IF NOT EXISTS player_history_covering
    ON attempts(player_id, day, status, started_at, game, elapsed_ms, guesses);
