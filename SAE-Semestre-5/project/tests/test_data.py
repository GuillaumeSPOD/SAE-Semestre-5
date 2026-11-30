"""Tests de la couche donnees (data/db.py et data/repo.py).

Lancement : python -m unittest tests.test_data  (depuis la racine du projet)
"""

import sqlite3
import unittest

from data import db, repo

HASH_A = "a" * 64
HASH_B = "b" * 64


def make_level(difficulty: int = 3, generator_version: int = 1) -> dict:
    return {
        "version": 1,
        "generator_version": generator_version,
        "audio_hash": HASH_A,
        "title": "Test",
        "duration_ms": 215000,
        "preview_ms": 62000,
        "bpm": 128.0,
        "difficulty": difficulty,
        "notes": [[1250, 0, 0], [1500, 2, 400]],
    }


class DataTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = db.connect(":memory:")

    def tearDown(self) -> None:
        self.conn.close()

    def add_song_a(self) -> int:
        return repo.add_song(self.conn, HASH_A, "Test", f"{HASH_A}.mp3", 215000, 62000, 128.0)

    def test_schema_version_and_foreign_keys(self) -> None:
        self.assertEqual(self.conn.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_add_song_twice_returns_same_id(self) -> None:
        first = self.add_song_a()
        second = self.add_song_a()
        self.assertEqual(first, second)
        self.assertEqual(len(repo.list_songs(self.conn)), 1)
        self.assertEqual(repo.get_song_by_hash(self.conn, HASH_A)["title"], "Test")
        self.assertIsNone(repo.get_song_by_hash(self.conn, HASH_B))

    def test_invalid_hash_rejected(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            repo.add_song(self.conn, "abc", "Bad", "bad.mp3", 1000)

    def test_level_round_trip(self) -> None:
        song_id = self.add_song_a()
        level_id = repo.add_level(self.conn, song_id, make_level())
        level = repo.get_level(self.conn, level_id)
        expected = make_level()
        for key, value in expected.items():
            self.assertEqual(level[key], value, key)
        self.assertEqual(repo.find_level(self.conn, song_id, 3, 1)["id"], level_id)
        self.assertIsNone(repo.find_level(self.conn, song_id, 4, 1))

    def test_level_unique_key(self) -> None:
        song_id = self.add_song_a()
        first = repo.add_level(self.conn, song_id, make_level())
        second = repo.add_level(self.conn, song_id, make_level())
        other = repo.add_level(self.conn, song_id, make_level(generator_version=2))
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)
        self.assertEqual(len(repo.list_levels(self.conn, song_id)), 2)

    def test_level_needs_existing_song(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            repo.add_level(self.conn, 999, make_level())

    def test_best_scores_order_and_limit(self) -> None:
        level_id = repo.add_level(self.conn, self.add_song_a(), make_level())
        for score in (500, 900, 700):
            repo.add_score(self.conn, level_id, score, 0.9, 42)
        scores = [row["score"] for row in repo.best_scores(self.conn, level_id, limit=2)]
        self.assertEqual(scores, [900, 700])

    def test_invalid_score_rejected(self) -> None:
        level_id = repo.add_level(self.conn, self.add_song_a(), make_level())
        with self.assertRaises(sqlite3.IntegrityError):
            repo.add_score(self.conn, level_id, 100, 95.0, 10)  # accuracy > 1
        with self.assertRaises(sqlite3.IntegrityError):
            repo.add_score(self.conn, level_id, 100, 0.95, 10, mode="coop")

    def test_delete_song_cascades(self) -> None:
        song_id = self.add_song_a()
        level_id = repo.add_level(self.conn, song_id, make_level())
        repo.add_score(self.conn, level_id, 100, 0.5, 3)
        with self.conn:
            self.conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM levels").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
