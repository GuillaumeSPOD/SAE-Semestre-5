"""Fonctions d'acces a la base. Seul module qui ecrit du SQL.

Toutes les fonctions prennent la connexion renvoyee par data.db.connect()
en premier argument et renvoient des dict (ou des listes de dict).
"""

import json
import sqlite3


def _to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


# ---------------------------------------------------------------- songs

def add_song(
    connection: sqlite3.Connection,
    hash: str,
    title: str,
    filename: str,
    duration_ms: int,
    preview_ms: int = 0,
    bpm: float | None = None,
    artist: str | None = None,
) -> int:
    """Ajoute une musique et renvoie son id.

    Si une musique avec le meme hash existe deja, rien n'est modifie
    et l'id existant est renvoye.
    """
    with connection:
        connection.execute(
            """
            INSERT INTO songs (hash, title, artist, filename, duration_ms, preview_ms, bpm)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (hash) DO NOTHING
            """,
            (hash, title, artist, filename, duration_ms, preview_ms, bpm),
        )
    row = connection.execute("SELECT id FROM songs WHERE hash = ?", (hash,)).fetchone()
    return row["id"]


def update_song_info(
    connection: sqlite3.Connection, hash: str, title: str, artist: str | None
) -> None:
    """Change le titre et l'artiste d'une musique (saisis par le joueur)."""
    with connection:
        connection.execute(
            "UPDATE songs SET title = ?, artist = ? WHERE hash = ?",
            (title, artist, hash),
        )


def get_song_by_hash(connection: sqlite3.Connection, hash: str) -> dict | None:
    row = connection.execute("SELECT * FROM songs WHERE hash = ?", (hash,)).fetchone()
    return _to_dict(row)


def list_songs(connection: sqlite3.Connection) -> list[dict]:
    """Toutes les musiques, triees par titre."""
    rows = connection.execute(
        "SELECT * FROM songs ORDER BY title COLLATE NOCASE, id"
    ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------- levels

def add_level(connection: sqlite3.Connection, song_id: int, level: dict) -> int:
    """Enregistre un niveau (dict au format de DOCS.md) et renvoie son id.

    Le niveau doit avoir ete valide avant (utils/validation.py).
    Si le meme (song_id, difficulty, generator_version) existe deja,
    il n'est pas reecrit et l'id existant est renvoye.
    """
    notes_json = json.dumps(level["notes"], separators=(",", ":"))
    key = (song_id, level["difficulty"], level["generator_version"])
    with connection:
        connection.execute(
            """
            INSERT INTO levels
                (song_id, difficulty, generator_version, format_version, notes_json)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (song_id, difficulty, generator_version) DO NOTHING
            """,
            (*key, level["version"], notes_json),
        )
    row = connection.execute(
        """
        SELECT id FROM levels
        WHERE song_id = ? AND difficulty = ? AND generator_version = ?
        """,
        key,
    ).fetchone()
    return row["id"]


def get_level(connection: sqlite3.Connection, level_id: int) -> dict | None:
    """Renvoie le niveau complet au format JSON de DOCS.md, ou None.

    Le dict contient aussi "id" et "song_id" pour l'usage interne.
    """
    row = connection.execute(
        """
        SELECT l.id, l.song_id, l.difficulty, l.generator_version,
               l.format_version, l.notes_json,
               s.hash, s.title, s.artist, s.duration_ms, s.preview_ms, s.bpm
        FROM levels AS l
        JOIN songs AS s ON s.id = l.song_id
        WHERE l.id = ?
        """,
        (level_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "song_id": row["song_id"],
        "version": row["format_version"],
        "generator_version": row["generator_version"],
        "audio_hash": row["hash"],
        "title": row["title"],
        "artist": row["artist"],
        "duration_ms": row["duration_ms"],
        "preview_ms": row["preview_ms"],
        "bpm": row["bpm"],
        "difficulty": row["difficulty"],
        "notes": json.loads(row["notes_json"]),
    }


def find_level(
    connection: sqlite3.Connection,
    song_id: int,
    difficulty: int,
    generator_version: int,
) -> dict | None:
    """Cherche un niveau par sa cle (musique, difficulte, version du generateur)."""
    row = connection.execute(
        """
        SELECT id FROM levels
        WHERE song_id = ? AND difficulty = ? AND generator_version = ?
        """,
        (song_id, difficulty, generator_version),
    ).fetchone()
    return get_level(connection, row["id"]) if row else None


def list_levels(connection: sqlite3.Connection, song_id: int) -> list[dict]:
    """Niveaux d'une musique, sans les notes (pour les listes de l'UI)."""
    rows = connection.execute(
        """
        SELECT id, song_id, difficulty, generator_version, format_version
        FROM levels
        WHERE song_id = ?
        ORDER BY difficulty, generator_version
        """,
        (song_id,),
    ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------- scores

def add_score(
    connection: sqlite3.Connection,
    level_id: int,
    score: int,
    accuracy: float,
    max_combo: int,
    mode: str = "solo",
    hits: int | None = None,
    perfect: int | None = None,
    miss: int | None = None,
) -> int:
    """Enregistre un score. accuracy entre 0 et 1, mode "solo" ou "multi".

    hits / perfect / miss : detail de la partie (notes touchees, dont parfaites,
    et notes ratees). Facultatifs.
    """
    with connection:
        cursor = connection.execute(
            """
            INSERT INTO scores (level_id, score, accuracy, max_combo, mode, hits, perfect, miss)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (level_id, score, accuracy, max_combo, mode, hits, perfect, miss),
        )
    return cursor.lastrowid


def best_scores(
    connection: sqlite3.Connection, level_id: int, limit: int = 10
) -> list[dict]:
    """Meilleurs scores d'un niveau, du plus haut au plus bas."""
    rows = connection.execute(
        """
        SELECT * FROM scores
        WHERE level_id = ?
        ORDER BY score DESC, played_at ASC
        LIMIT ?
        """,
        (level_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------- statistiques

def player_stats(connection: sqlite3.Connection) -> dict:
    """Statistiques globales du joueur, calculees sur tous ses scores.

    Renvoie un dict (les valeurs sont None quand il n'y a aucune partie) :
      - games, total_ms (temps de jeu), last_played (date de la derniere partie) ;
      - average_accuracy, best_combo ;
      - best_score, best_score_title, best_score_difficulty (le meilleur score
        tous niveaux confondus, et sur quel niveau il a ete fait) ;
      - average_difficulty, favorite_difficulty, favorite_difficulty_games ;
      - favorite_song, favorite_song_games (musique la plus jouee) ;
      - detailed_games, total_hits, total_perfect, total_miss, full_combos
        (calcules sur les parties enregistrees avec leur detail) ;
      - artists, favorite_artist, favorite_artist_games.
    """
    row = connection.execute(
        """
        SELECT COUNT(*)                       AS games,
               COALESCE(SUM(s.duration_ms), 0) AS total_ms,
               MAX(sc.played_at)              AS last_played,
               AVG(sc.accuracy)               AS average_accuracy,
               MAX(sc.max_combo)              AS best_combo,
               AVG(l.difficulty)              AS average_difficulty
        FROM scores AS sc
        JOIN levels AS l ON l.id = sc.level_id
        JOIN songs  AS s ON s.id = l.song_id
        """
    ).fetchone()
    stats = dict(row)

    best = connection.execute(
        """
        SELECT sc.score, s.title, l.difficulty
        FROM scores AS sc
        JOIN levels AS l ON l.id = sc.level_id
        JOIN songs  AS s ON s.id = l.song_id
        ORDER BY sc.score DESC, sc.played_at ASC
        LIMIT 1
        """
    ).fetchone()
    stats["best_score"] = best["score"] if best else None
    stats["best_score_title"] = best["title"] if best else None
    stats["best_score_difficulty"] = best["difficulty"] if best else None

    difficulty = connection.execute(
        """
        SELECT l.difficulty, COUNT(*) AS games
        FROM scores AS sc
        JOIN levels AS l ON l.id = sc.level_id
        GROUP BY l.difficulty
        ORDER BY games DESC, l.difficulty
        LIMIT 1
        """
    ).fetchone()
    stats["favorite_difficulty"] = difficulty["difficulty"] if difficulty else None
    stats["favorite_difficulty_games"] = difficulty["games"] if difficulty else 0

    favorite = connection.execute(
        """
        SELECT s.title, COUNT(*) AS games
        FROM scores AS sc
        JOIN levels AS l ON l.id = sc.level_id
        JOIN songs  AS s ON s.id = l.song_id
        GROUP BY s.id
        ORDER BY games DESC, s.title COLLATE NOCASE
        LIMIT 1
        """
    ).fetchone()
    stats["favorite_song"] = favorite["title"] if favorite else None
    stats["favorite_song_games"] = favorite["games"] if favorite else 0

    # Detail des parties (seulement celles jouees depuis la version 3 de la base)
    notes = connection.execute(
        """
        SELECT COUNT(*)                                  AS detailed_games,
               COALESCE(SUM(hits), 0)                    AS total_hits,
               COALESCE(SUM(perfect), 0)                 AS total_perfect,
               COALESCE(SUM(miss), 0)                    AS total_miss,
               COALESCE(SUM(miss = 0 AND hits > 0), 0)   AS full_combos
        FROM scores
        WHERE hits IS NOT NULL
        """
    ).fetchone()
    stats.update(dict(notes))

    # Artistes : combien, et celui dont les musiques sont les plus jouees
    stats["artists"] = connection.execute(
        "SELECT COUNT(DISTINCT artist) FROM songs WHERE artist IS NOT NULL"
    ).fetchone()[0]
    artist = connection.execute(
        """
        SELECT s.artist, COUNT(*) AS games
        FROM scores AS sc
        JOIN levels AS l ON l.id = sc.level_id
        JOIN songs  AS s ON s.id = l.song_id
        WHERE s.artist IS NOT NULL
        GROUP BY s.artist
        ORDER BY games DESC, s.artist COLLATE NOCASE
        LIMIT 1
        """
    ).fetchone()
    stats["favorite_artist"] = artist["artist"] if artist else None
    stats["favorite_artist_games"] = artist["games"] if artist else 0
    return stats


def score_history(connection: sqlite3.Connection, level_id: int | None = None) -> list[dict]:
    """Toutes les parties, dans l'ordre ou elles ont ete jouees.

    Avec level_id : seulement les parties de ce niveau (pour la courbe de progression).
    """
    query = ("SELECT id, level_id, score, accuracy, max_combo, played_at, hits, perfect, miss"
             " FROM scores")
    params: tuple = ()
    if level_id is not None:
        query += " WHERE level_id = ?"
        params = (level_id,)
    rows = connection.execute(query + " ORDER BY id", params).fetchall()
    return [dict(row) for row in rows]


def level_summaries(connection: sqlite3.Connection) -> list[dict]:
    """Tous les niveaux generes, avec un resume de leurs scores.

    Un niveau jamais joue a games = 0 et best_score = None.
    Tri : par titre de musique, puis par difficulte.
    """
    rows = connection.execute(
        """
        SELECT l.id                AS level_id,
               l.song_id,
               s.title,
               s.artist,
               l.difficulty,
               l.generator_version,
               COUNT(sc.id)        AS games,
               MAX(sc.score)       AS best_score,
               MAX(sc.accuracy)    AS best_accuracy,
               MAX(sc.played_at)   AS last_played
        FROM levels AS l
        JOIN songs  AS s ON s.id = l.song_id
        LEFT JOIN scores AS sc ON sc.level_id = l.id
        GROUP BY l.id
        ORDER BY s.title COLLATE NOCASE, l.difficulty, l.generator_version
        """
    ).fetchall()
    return [dict(row) for row in rows]
