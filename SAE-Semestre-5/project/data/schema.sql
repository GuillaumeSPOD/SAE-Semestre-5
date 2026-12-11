-- Schema de la base locale (game.db), version 3.
-- Execute par data/db.py lors de la creation de la base.

-- Une musique, identifiee par le hash SHA-256 de son fichier audio.
CREATE TABLE IF NOT EXISTS songs (
    id          INTEGER PRIMARY KEY,
    hash        TEXT    NOT NULL UNIQUE CHECK (length(hash) = 64),
    title       TEXT    NOT NULL,
    artist      TEXT,                -- facultatif (ajoute en version 2)
    filename    TEXT    NOT NULL,
    duration_ms INTEGER NOT NULL CHECK (duration_ms > 0),
    preview_ms  INTEGER NOT NULL DEFAULT 0 CHECK (preview_ms >= 0),
    bpm         REAL    CHECK (bpm IS NULL OR bpm > 0)
);

-- Un niveau = (musique, difficulte, version du generateur).
-- notes_json contient la liste [[time_ms, column, hold_ms], ...] triee.
CREATE TABLE IF NOT EXISTS levels (
    id                INTEGER PRIMARY KEY,
    song_id           INTEGER NOT NULL REFERENCES songs (id) ON DELETE CASCADE,
    difficulty        INTEGER NOT NULL CHECK (difficulty >= 0),
    generator_version INTEGER NOT NULL CHECK (generator_version >= 1),
    format_version    INTEGER NOT NULL CHECK (format_version >= 1),
    notes_json        TEXT    NOT NULL,
    UNIQUE (song_id, difficulty, generator_version)
);

-- Un score obtenu sur un niveau.
-- accuracy est un ratio entre 0 et 1.
-- played_at est une date ISO 8601 en UTC.
CREATE TABLE IF NOT EXISTS scores (
    id        INTEGER PRIMARY KEY,
    level_id  INTEGER NOT NULL REFERENCES levels (id) ON DELETE CASCADE,
    score     INTEGER NOT NULL CHECK (score >= 0),
    accuracy  REAL    NOT NULL CHECK (accuracy BETWEEN 0 AND 1),
    max_combo INTEGER NOT NULL CHECK (max_combo >= 0),
    -- detail de la partie (ajoute en version 3, vide pour les parties plus anciennes)
    hits      INTEGER CHECK (hits IS NULL OR hits >= 0),        -- notes touchees
    perfect   INTEGER CHECK (perfect IS NULL OR perfect >= 0),  -- dont parfaites
    miss      INTEGER CHECK (miss IS NULL OR miss >= 0),        -- notes ratees
    played_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    mode      TEXT    NOT NULL CHECK (mode IN ('solo', 'multi'))
);

-- Acces rapide aux meilleurs scores d'un niveau.
CREATE INDEX IF NOT EXISTS idx_scores_level_score ON scores (level_id, score DESC);
