import asyncio
import hashlib
import tempfile
import unittest
from pathlib import Path

from network.client import GameClient
from network.host import GameHost
from server import _handle_metrics_connection


async def next_event(client: GameClient, event_type: str) -> dict:
    while True:
        message = await asyncio.wait_for(client.events.get(), timeout=2)
        if message["type"] == event_type:
            return message


async def fetch_metrics(port: int, path: str = "/metrics") -> str:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(
        f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode("ascii")
    )
    await writer.drain()
    response = await reader.read()
    writer.close()
    await writer.wait_closed()
    return response.decode("utf-8")


class PrometheusMetricsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        root = Path(self.temporary_directory.name)
        self.audio_path = root / "track.wav"
        audio_bytes = b"metrics audio fixture"
        self.audio_path.write_bytes(audio_bytes)
        self.level = {
            "version": 1,
            "generator_version": 1,
            "audio_hash": hashlib.sha256(audio_bytes).hexdigest(),
            "title": "Metrics test",
            "duration_ms": 1000,
            "preview_ms": 0,
            "bpm": 120.0,
            "difficulty": 20,
            "notes": [[100, 0, 0]],
        }
        self.host = GameHost(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
            min_players=2,
            max_players=2,
        )
        await self.host.start()
        self.addAsyncCleanup(self.host.close)
        self.metrics_server = await asyncio.start_server(
            lambda reader, writer: _handle_metrics_connection(
                reader, writer, self.host
            ),
            "127.0.0.1",
            0,
        )
        self.addAsyncCleanup(self._close_metrics_server)
        self.metrics_port = self.metrics_server.sockets[0].getsockname()[1]
        self.clients = [
            GameClient(root / "player-one"),
            GameClient(root / "player-two"),
        ]
        for index, client in enumerate(self.clients, start=1):
            await client.connect("127.0.0.1", f"Player{index}", self.host.port)
            self.addAsyncCleanup(client.close)

    async def _close_metrics_server(self):
        self.metrics_server.close()
        await self.metrics_server.wait_closed()

    async def test_metrics_reflect_players_and_live_scores(self):
        for client in self.clients:
            await client.ready()
        for client in self.clients:
            await next_event(client, "START")

        await self.clients[0].send_score(400, 0.8, 4)
        await next_event(self.clients[1], "SCORE")
        await self.clients[1].send_score(600, 1.0, 6)
        await next_event(self.clients[0], "SCORE")

        response = await fetch_metrics(self.metrics_port)
        headers, body = response.split("\r\n\r\n", 1)

        self.assertIn("200 OK", headers)
        self.assertIn("beatforge_players_connected 2", body)
        self.assertIn("beatforge_players_ready 2", body)
        self.assertIn("beatforge_game_started 1", body)
        self.assertIn("beatforge_games_started_total 1", body)
        self.assertIn("beatforge_score_updates_total 2", body)
        self.assertIn("beatforge_score_average 500.0", body)
        self.assertIn("beatforge_score_max 600", body)
        self.assertIn("beatforge_accuracy_average 0.9", body)
        self.assertIn("beatforge_max_combo 6", body)
        self.assertIn(
            'beatforge_room_score_average{room_id="room-1",'
            'room_name="BeatForge"} 500.0',
            body,
        )

    async def test_health_endpoint_and_unknown_path(self):
        self.assertIn("200 OK", await fetch_metrics(self.metrics_port, "/health"))
        self.assertIn("404 Not Found", await fetch_metrics(self.metrics_port, "/missing"))


if __name__ == "__main__":
    unittest.main()
