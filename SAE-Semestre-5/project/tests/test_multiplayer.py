import asyncio
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from network.client import GameClient
from network.host import GameHost


SAMPLE_LEVEL = {
    "version": 1,
    "generator_version": 1,
    "audio_hash": "a" * 64,
    "title": "Test",
    "duration_ms": 10_000,
    "preview_ms": 0,
    "bpm": 120.0,
    "difficulty": 1,
    "notes": [[100, 0, 0], [200, 1, 50]],
}


async def next_event(client: GameClient, event_type: str) -> dict:
    while True:
        message = await asyncio.wait_for(client.events.get(), timeout=2)
        if message["type"] == event_type:
            return message


async def next_host_event(host: GameHost, event_type: str) -> dict:
    while True:
        message = await asyncio.wait_for(host.events.get(), timeout=2)
        if message["type"] == event_type:
            return message


class MultiplayerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.audio_path = self.root / "track.wav"
        self.audio_bytes = bytes(range(256)) * 1200
        self.audio_path.write_bytes(self.audio_bytes)
        self.level = {
            **SAMPLE_LEVEL,
            "audio_hash": hashlib.sha256(self.audio_bytes).hexdigest(),
        }

    async def test_level_score_updates_and_final_ranking(self):
        host = GameHost(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
            min_players=2,
            max_players=2,
        )
        await host.start()
        clients = [
            GameClient(self.root / "alice_songs"),
            GameClient(self.root / "bob_songs"),
        ]
        try:
            await clients[0].connect("127.0.0.1", "Alice", host.port)
            await clients[1].connect("127.0.0.1", "Bob", host.port)
            self.assertEqual(clients[0].level, self.level)
            self.assertEqual(clients[1].level, self.level)
            self.assertEqual(clients[0].audio_path.read_bytes(), self.audio_bytes)
            self.assertEqual(clients[1].audio_path.read_bytes(), self.audio_bytes)

            await clients[0].ready()
            await next_host_event(host, "PLAYER_READY")
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(next_host_event(host, "START"), timeout=0.05)

            await clients[1].ready()
            await next_host_event(host, "PLAYER_READY")
            await next_event(clients[0], "START")
            await next_event(clients[1], "START")

            await clients[0].send_score(150, 0.9, 8)
            received = await next_event(clients[1], "SCORE")
            self.assertEqual(received["name"], "Alice")
            self.assertEqual(
                (received["score"], received["accuracy"], received["max_combo"]),
                (150, 0.9, 8),
            )
            await clients[0].finish(200, 0.95, 10)
            await clients[1].finish(300, 0.99, 12)
            results = await next_event(clients[0], "RESULTS")
            self.assertEqual(
                [result["name"] for result in results["scores"]],
                ["Bob", "Alice"],
            )
            self.assertEqual(len(results["scores"]), 2)
        finally:
            for client in clients:
                await client.close()
            await host.close()

    async def test_cached_audio_is_not_transferred_again(self):
        host = GameHost(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await host.start()
        client = GameClient(self.root / "cached_songs")
        try:
            with patch.object(host, "_send_audio", wraps=host._send_audio) as send_audio:
                await client.connect("127.0.0.1", "Alice", host.port)
                await client.close()
                await client.connect("127.0.0.1", "Alice", host.port)
                self.assertEqual(send_audio.await_count, 1)
        finally:
            await client.close()
            await host.close()

    async def test_rejects_players_over_configured_limit(self):
        host = GameHost(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
            min_players=2,
            max_players=2,
        )
        await host.start()
        clients = [GameClient(self.root / f"player_{index}") for index in range(3)]
        try:
            await clients[0].connect("127.0.0.1", "Alice", host.port)
            await clients[1].connect("127.0.0.1", "Bob", host.port)
            with self.assertRaisesRegex(ConnectionError, "complete"):
                await clients[2].connect("127.0.0.1", "Cara", host.port)
        finally:
            for client in clients:
                await client.close()
            await host.close()

    async def test_disconnected_player_is_in_final_results(self):
        host = GameHost(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await host.start()
        clients = [
            GameClient(self.root / "disconnecting"),
            GameClient(self.root / "remaining"),
        ]
        try:
            await clients[0].connect("127.0.0.1", "Alice", host.port)
            await clients[1].connect("127.0.0.1", "Bob", host.port)
            await clients[0].ready()
            await clients[1].ready()
            await next_event(clients[0], "START")
            await next_event(clients[1], "START")

            await clients[0].close()
            await next_host_event(host, "PLAYER_LEFT")
            await clients[1].finish(150, 0.75, 4)
            results = await next_event(clients[1], "RESULTS")
            self.assertEqual(
                [(player["name"], player["score"]) for player in results["scores"]],
                [("Bob", 150), ("Alice", 0)],
            )
        finally:
            for client in clients:
                await client.close()
            await host.close()

    async def test_host_rejects_audio_with_wrong_hash(self):
        wrong_audio = self.root / "wrong.wav"
        wrong_audio.write_bytes(b"not the song from the level")
        with self.assertRaisesRegex(ValueError, "hash"):
            GameHost(self.level, audio_path=wrong_audio)

    async def test_client_rejects_non_finite_live_accuracy(self):
        client = GameClient()
        with self.assertRaisesRegex(ValueError, "Precision"):
            await client.send_score(100, float("nan"), 2)
