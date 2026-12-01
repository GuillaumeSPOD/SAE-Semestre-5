import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data import db, repo
from utils.importer import load_generated_level


class GeneratedLevelImportTests(unittest.TestCase):
    def test_load_generated_level_adapts_notes_for_pygame(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            audio_directory = root / "songs"
            audio_directory.mkdir()
            audio_path = audio_directory / "track.wav"
            audio_path.write_bytes(b"test audio")

            connection = db.connect(":memory:")
            self.addCleanup(connection.close)
            audio_hash = "a" * 64
            song_id = repo.add_song(
                connection,
                audio_hash,
                "Test track",
                audio_path.name,
                1000,
            )
            level_id = repo.add_level(connection, song_id, {
                "version": 1,
                "generator_version": 1,
                "difficulty": 40,
                "notes": [[100, 2, 250], [500, 4, 0]],
            })

            with patch("utils.importer.SONGS_DIR", audio_directory):
                level = load_generated_level(connection, level_id)

            self.assertEqual(level["name"], "Test track")
            self.assertEqual(level["audio_path"], audio_path)
            self.assertEqual(level["data"]["average_bpm"], 120.0)
            self.assertEqual(level["data"]["columns"], 5)
            self.assertEqual(level["data"]["notes"], [
                {"id": 0, "time_ms": 100, "column": 2, "duration_ms": 250},
                {"id": 1, "time_ms": 500, "column": 4, "duration_ms": 0},
            ])


if __name__ == "__main__":
    unittest.main()
