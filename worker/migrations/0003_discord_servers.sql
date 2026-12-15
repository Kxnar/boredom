-- Historical IDs cannot establish server membership. Keep their records
-- private until an SSH player authenticates again with the same key.
ALTER TABLE players ADD COLUMN scope TEXT NOT NULL DEFAULT 'ssh';
ALTER TABLE players ADD COLUMN username TEXT;
UPDATE players SET scope = 'legacy';
CREATE INDEX server_players ON players(scope, id);

-- Discord Five has no elapsed time. Preserve the existing history unchanged.
CREATE TABLE scoped_attempts (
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
    feedback TEXT,
    UNIQUE (player_id, day, game),
    CHECK ((status = 'started') = (finished_at IS NULL)),
    CHECK (CASE WHEN status IN ('won', 'lost')
        THEN (game = 'five' AND elapsed_ms IS NULL)
             OR (elapsed_ms IS NOT NULL AND elapsed_ms BETWEEN 1 AND 86400000)
        ELSE elapsed_ms IS NULL END),
    CHECK (CASE WHEN game = 'five' AND status IN ('won', 'lost')
        THEN guesses IS NOT NULL AND guesses BETWEEN 1 AND 6
        ELSE guesses IS NULL END),
    CHECK (feedback IS NULL OR (game = 'five' AND status = 'won'
        AND length(feedback) = guesses * 5 AND feedback NOT GLOB '*[^012]*'))
) STRICT;
INSERT INTO scoped_attempts SELECT id, player_id, day, game, puzzle_version, status,
    started_at, finished_at, elapsed_ms, guesses, feedback FROM attempts;
DROP TABLE attempts;
ALTER TABLE scoped_attempts RENAME TO attempts;
CREATE INDEX daily_rankings ON attempts(day, game, status, elapsed_ms);
CREATE INDEX player_history ON attempts(player_id, day, status);
