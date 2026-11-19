import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from data import repo
from data.db import connect
from network.host import GameHost
from tools.create_level import create_level


class ServerConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.database_path = self.root / "game.db"
        self.audio_path = self.root / "track.wav"
        self.audio_bytes = b"sample audio"
        self.audio_path.write_bytes(self.audio_bytes)
        self.audio_hash = hashlib.sha256(self.audio_bytes).hexdigest()
        self.level = {
            "version": 1,
            "generator_version": 1,
            "audio_hash": self.audio_hash,
            "title": "Test level",
            "duration_ms": 10_000,
            "preview_ms": 0,
            "bpm": 120.0,
            "difficulty": 1,
            "notes": [],
        }

        connection = connect(self.database_path)
        song_id = repo.add_song(
            connection,
            self.audio_hash,
            "Test track",
            self.audio_path.name,
            10_000,
        )
        self.level_id = repo.add_level(
            connection,
            song_id,
            self.level,
        )
        connection.close()

    def test_loads_configured_level_and_audio(self):
        with (
            patch.dict(
                os.environ,
                {
                    "GAME_LEVEL_FILE": "",
                    "GAME_LEVEL_ID": str(self.level_id),
                    "GAME_AUDIO_FILE": str(self.audio_path),
                },
                clear=False,
            ),
            patch("server.connect", side_effect=lambda: connect(self.database_path)),
        ):
            level, audio_path = server._load_game()

        self.assertEqual(level["title"], "Test track")
        self.assertEqual(audio_path, self.audio_path)

    def test_loads_level_json_without_sqlite(self):
        level_path = self.root / "level.json"
        level_path.write_text(json.dumps(self.level), encoding="utf-8")
        with (
            patch.dict(
                os.environ,
                {
                    "GAME_LEVEL_FILE": str(level_path),
                    "GAME_AUDIO_FILE": str(self.audio_path),
                },
                clear=False,
            ),
            patch("server.connect", side_effect=AssertionError("SQLite should not be used")),
        ):
            level, audio_path = server._load_game()

        self.assertEqual(level["title"], "Test level")
        self.assertEqual(audio_path, self.audio_path)

    def test_creates_a_valid_level_chart_from_audio(self):
        level = create_level(
            self.audio_path,
            "Generated track",
            duration_ms=2_100,
            bpm=120,
            difficulty=1,
        )

        self.assertEqual(level["audio_hash"], self.audio_hash)
        self.assertEqual(level["notes"], [[500, 0, 0], [1000, 1, 0], [1500, 2, 0], [2000, 3, 0]])

    def test_rejects_non_finite_bpm(self):
        with self.assertRaisesRegex(ValueError, "BPM"):
            create_level(self.audio_path, "Invalid", 1000, float("inf"), 1)

    def test_prometheus_metrics_include_room_state_and_counters(self):
        host = GameHost(
            self.level,
            audio_path=self.audio_path,
            host_player=False,
            min_players=2,
            max_players=8,
            auto_start=True,
        )

        payload = server._metrics_payload(
            host,
            {"score_updates": 3, "games_completed": 1},
        ).decode("utf-8")

        self.assertIn("beatforge_connected_players 0", payload)
        self.assertIn("beatforge_game_started 0", payload)
        self.assertIn("beatforge_score_updates_total 3", payload)
        self.assertIn("beatforge_games_completed_total 1", payload)

    def test_fails_when_level_id_does_not_exist(self):
        with (
            patch.dict(
                os.environ,
                {"GAME_LEVEL_FILE": "", "GAME_LEVEL_ID": str(self.level_id + 1)},
                clear=False,
            ),
            patch("server.connect", side_effect=lambda: connect(self.database_path)),
        ):
            with self.assertRaisesRegex(ValueError, "Aucun niveau"):
                server._load_game()
