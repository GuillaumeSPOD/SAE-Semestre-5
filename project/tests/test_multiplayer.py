import asyncio
import unittest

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
    async def test_level_score_updates_and_final_ranking(self):
        host = GameHost(SAMPLE_LEVEL, host="127.0.0.1", port=0)
        await host.start()
        clients = [GameClient(), GameClient()]
        try:
            await clients[0].connect("127.0.0.1", "Alice", host.port)
            await clients[1].connect("127.0.0.1", "Bob", host.port)
            self.assertEqual(clients[0].level, SAMPLE_LEVEL)
            self.assertEqual(clients[1].level, SAMPLE_LEVEL)

            await clients[0].ready()
            await clients[1].ready()
            await next_host_event(host, "PLAYER_READY")
            await next_host_event(host, "PLAYER_READY")
            await host.start_game()
            await next_event(clients[0], "START")
            await next_event(clients[1], "START")

            await clients[0].send_score(150, 0.9, 8)
            received = await next_event(clients[1], "SCORE")
            self.assertEqual(received["name"], "Alice")
            self.assertEqual(received["score"], 150)

            await clients[0].finish(200, 0.95, 10)
            await clients[1].finish(300, 0.99, 12)
            await host.finish_host(250, 0.97, 11)
            results = await next_event(clients[0], "RESULTS")
            self.assertEqual(
                [result["name"] for result in results["scores"]],
                ["Bob", "Hote", "Alice"],
            )
            self.assertEqual(len(results["scores"]), 3)
        finally:
            for client in clients:
                await client.close()
            await host.close()
