import tempfile
import wave
import unittest
from pathlib import Path

from config import FORMAT_VERSION, GENERATOR_VERSION
from data import db, repo
from data.seed_default_content import seed_default_content
from utils.hashing import sha256_file


class PackagedMusicTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.source_project = self.root / "source"
        self.source_songs = self.source_project / "songs"
        self.source_songs.mkdir(parents=True)
        self.source_database = self.source_project / "game.db"
        self.song_filename = "preanalysed.wav"
        self.source_audio = self.source_songs / self.song_filename
        with wave.open(str(self.source_audio), "wb") as audio_file:
            audio_file.setnchannels(1)
            audio_file.setsampwidth(2)
            audio_file.setframerate(8_000)
            audio_file.writeframes(b"\x00\x00" * 8_000)

        self.source_connection = db.connect(self.source_database)
        self.song_hash = sha256_file(self.source_audio)
        song_id = repo.add_song(
            self.source_connection,
            self.song_hash,
            "Preanalysed",
            self.song_filename,
            1_000,
            0,
            120.0,
        )
        self.level = {
            "version": FORMAT_VERSION,
            "generator_version": GENERATOR_VERSION,
            "audio_hash": self.song_hash,
            "title": "Preanalysed",
            "duration_ms": 1_000,
            "preview_ms": 0,
            "bpm": 120.0,
            "difficulty": 60,
            "notes": [[100, 0, 0], [500, 2, 0]],
        }
        repo.add_level(self.source_connection, song_id, self.level)
        self.source_connection.close()
        self.output_project = self.root / "build" / "project"

    def tearDown(self):
        self.temporary_directory.cleanup()

    def _stage(self):
        return seed_default_content(
            self.source_database,
            self.source_songs,
            self.output_project,
            self.song_filename,
        )

    def test_stages_source_audio_and_existing_level_under_project_songs(self):
        audio_path, database_path, level_ids = self._stage()

        self.assertEqual(audio_path, self.output_project / "songs" / self.song_filename)
        self.assertEqual(database_path, self.output_project / "game.db")
        self.assertEqual(sha256_file(audio_path), self.song_hash)
        self.assertEqual(len(level_ids), 1)

        connection = db.connect(database_path)
        try:
            level = repo.get_level(connection, level_ids[0])
            self.assertEqual(level["title"], "Preanalysed")
            self.assertEqual(level["difficulty"], 60)
            self.assertEqual(level["notes"], self.level["notes"])
        finally:
            connection.close()

    def test_rejects_audio_that_differs_from_analysed_source(self):
        self.source_audio.write_bytes(b"not the analysed wav")

        with self.assertRaisesRegex(ValueError, "empreinte"):
            self._stage()


if __name__ == "__main__":
    unittest.main()
