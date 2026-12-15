CREATE TABLE players (
    id TEXT PRIMARY KEY NOT NULL,
    alias TEXT NOT NULL UNIQUE,
    created_at INTEGER NOT NULL
);

CREATE TABLE attempts (
    id TEXT PRIMARY KEY NOT NULL,
    player_id TEXT NOT NULL REFERENCES players(id),
    day TEXT NOT NULL,
    game TEXT NOT NULL CHECK (game IN (
        'binary', 'crowns', 'circuit', 'patches', 'sudoku', 'fusion', 'five'
    )),
    puzzle_version INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('started', 'won', 'lost', 'abandoned')),
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    elapsed_ms INTEGER,
    guesses INTEGER,
    UNIQUE (player_id, day, game),
    CHECK ((status = 'started') = (finished_at IS NULL)),
    CHECK (CASE WHEN status IN ('won', 'lost')
        THEN elapsed_ms IS NOT NULL AND elapsed_ms BETWEEN 1 AND 3600000
        ELSE elapsed_ms IS NULL END),
    CHECK (CASE WHEN game = 'five' AND status IN ('won', 'lost')
        THEN guesses IS NOT NULL AND guesses BETWEEN 1 AND 6
        ELSE guesses IS NULL END)
) STRICT;

CREATE INDEX daily_rankings ON attempts(day, game, status, elapsed_ms);
CREATE INDEX player_history ON attempts(player_id, day, status);
