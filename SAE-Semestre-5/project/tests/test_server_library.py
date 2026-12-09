import hashlib
import tempfile
import unittest
from pathlib import Path

from data import db, repo
from server import load_available_games, load_game_from_library


class ServerLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.songs_directory = Path(self.temporary_directory.name)
        self.connection = db.connect(":memory:")
        self.addCleanup(self.connection.close)

        self.audio_path = self.songs_directory / "test-track.wav"
        audio_bytes = b"test wav content"
        self.audio_path.write_bytes(audio_bytes)
        self.audio_hash = hashlib.sha256(audio_bytes).hexdigest()
        self.song_id = repo.add_song(
            self.connection,
            self.audio_hash,
            "Test track",
            self.audio_path.name,
            1000,
        )
        self.level_ids = {}
        for difficulty in (20, 40):
            self.level_ids[difficulty] = repo.add_level(
                self.connection,
                self.song_id,
                {
                    "version": 1,
                    "generator_version": 1,
                    "audio_hash": self.audio_hash,
                    "title": f"Test track ({difficulty})",
                    "duration_ms": 1000,
                    "preview_ms": 0,
                    "bpm": 120.0,
                    "difficulty": difficulty,
                    "notes": [[100, difficulty // 20 - 1, 0]],
                },
            )

    def test_selects_configured_song_difficulty_and_audio(self):
        level, audio_path = load_game_from_library(
            self.connection,
            self.songs_directory,
            song_id=self.song_id,
            difficulty=40,
        )

        self.assertEqual(level["difficulty"], 40)
        self.assertEqual(level["notes"], [[100, 1, 0]])
        self.assertEqual(audio_path, self.audio_path)

    def test_defaults_to_first_available_level(self):
        level, audio_path = load_game_from_library(
            self.connection,
            self.songs_directory,
        )

        self.assertEqual(level["difficulty"], 20)
        self.assertEqual(audio_path, self.audio_path)

    def test_lists_available_games_and_their_song_titles(self):
        games, catalog = load_available_games(
            self.connection,
            self.songs_directory,
        )

        self.assertIn(self.song_id, games)
        self.assertEqual(catalog, [{
            "song_id": self.song_id,
            "title": "Test track",
            "difficulty": 20,
        }])

    def test_catalog_filters_songs_without_the_requested_difficulty(self):
        games, catalog = load_available_games(
            self.connection,
            self.songs_directory,
            difficulty=40,
        )

        self.assertIn(self.song_id, games)
        self.assertEqual(catalog[0]["difficulty"], 40)
        self.assertEqual(games[self.song_id][0]["difficulty"], 40)

    def test_prefers_current_generator_when_same_difficulty_is_available(self):
        repo.add_level(
            self.connection,
            self.song_id,
            {
                "version": 1,
                "generator_version": 2,
                "audio_hash": self.audio_hash,
                "title": "Current track",
                "duration_ms": 1000,
                "preview_ms": 0,
                "bpm": 120.0,
                "difficulty": 20,
                "notes": [[100, 0, 0]],
            },
        )

        level, _ = load_game_from_library(
            self.connection,
            self.songs_directory,
        )

        self.assertEqual(level["difficulty"], 20)
        self.assertEqual(level["generator_version"], 2)

    def test_legacy_five_lane_level_is_adapted_for_current_four_lane_game(self):
        legacy_level_id = repo.add_level(
            self.connection,
            self.song_id,
            {
                "version": 1,
                "generator_version": 1,
                "audio_hash": self.audio_hash,
                "title": "Legacy five-lane track",
                "duration_ms": 1000,
                "preview_ms": 0,
                "bpm": 120.0,
                "difficulty": 60,
                "notes": [[100, 3, 200], [100, 4, 0]],
            },
        )

        level, _ = load_game_from_library(
            self.connection,
            self.songs_directory,
            level_id=legacy_level_id,
        )

        self.assertEqual(level["notes"], [[100, 3, 200], [100, 0, 0]])
        self.assertEqual(level["generator_version"], 1)

    def test_missing_requested_difficulty_is_reported(self):
        with self.assertRaisesRegex(ValueError, "Aucun niveau genere"):
            load_game_from_library(
                self.connection,
                self.songs_directory,
                song_id=self.song_id,
                difficulty=80,
            )

    def test_missing_audio_is_reported(self):
        self.audio_path.unlink()
        with self.assertRaises(FileNotFoundError):
            load_game_from_library(
                self.connection,
                self.songs_directory,
                level_id=self.level_ids[20],
            )

    def test_level_id_cannot_be_combined_with_other_selectors(self):
        with self.assertRaisesRegex(ValueError, "ne peut pas etre combine"):
            load_game_from_library(
                self.connection,
                self.songs_directory,
                level_id=self.level_ids[20],
                difficulty=20,
            )


if __name__ == "__main__":
    unittest.main()
