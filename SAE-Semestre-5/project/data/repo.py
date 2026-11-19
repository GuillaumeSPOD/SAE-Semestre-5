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
) -> int:
    """Ajoute une musique et renvoie son id.

    Si une musique avec le meme hash existe deja, rien n'est modifie
    et l'id existant est renvoye.
    """
    with connection:
        connection.execute(
            """
            INSERT INTO songs (hash, title, filename, duration_ms, preview_ms, bpm)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (hash) DO NOTHING
            """,
            (hash, title, filename, duration_ms, preview_ms, bpm),
        )
    row = connection.execute("SELECT id FROM songs WHERE hash = ?", (hash,)).fetchone()
    return row["id"]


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
               s.hash, s.title, s.duration_ms, s.preview_ms, s.bpm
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
) -> int:
    """Enregistre un score. accuracy entre 0 et 1, mode "solo" ou "multi"."""
    with connection:
        cursor = connection.execute(
            """
            INSERT INTO scores (level_id, score, accuracy, max_combo, mode)
            VALUES (?, ?, ?, ?, ?)
            """,
            (level_id, score, accuracy, max_combo, mode),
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
