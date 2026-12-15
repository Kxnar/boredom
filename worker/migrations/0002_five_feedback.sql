ALTER TABLE attempts ADD COLUMN feedback TEXT
    CHECK (feedback IS NULL OR (game = 'five' AND status = 'won'
        AND length(feedback) = guesses * 5 AND feedback NOT GLOB '*[^012]*'));
