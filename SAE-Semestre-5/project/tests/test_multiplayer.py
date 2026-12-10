import asyncio
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.multiplayer import MultiplayerClient
from network.client import GameClient
from network.host import GameHost, GameRoomManager
from network.session import (
    GameSession,
    adapt_level_for_main,
    connection_error_message,
    score_dodge_run,
)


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

    def test_wire_level_is_adapted_to_main_game_schema(self):
        adapted = adapt_level_for_main(self.level, self.audio_path)
        self.assertEqual(adapted["name"], "Test")
        self.assertEqual(adapted["audio_path"], self.audio_path)
        self.assertEqual(adapted["data"]["average_bpm"], 120.0)
        self.assertEqual(adapted["data"]["duration_ms"], 10_000)
        self.assertEqual(adapted["data"]["columns"], 5)
        self.assertEqual(
            adapted["data"]["notes"],
            [
                {
                    "id": 0,
                    "time_ms": 100,
                    "column": 0,
                    "duration_ms": 0,
                },
                {
                    "id": 1,
                    "time_ms": 200,
                    "column": 1,
                    "duration_ms": 50,
                },
            ],
        )

    def test_dodge_game_score_rewards_avoiding_notes(self):
        self.assertEqual(score_dodge_run(10, 2), (8000, 0.8))
        self.assertEqual(score_dodge_run(0, 0), (0, 1.0))

    def test_connection_refusal_explains_server_and_docker_port_checks(self):
        error = ConnectionRefusedError(1225, "connection refused")
        error.winerror = 1225
        message = connection_error_message(error, "10.1.136.50", 50000)
        self.assertIn("10.1.136.50:50000", message)
        self.assertIn("port TCP 50000", message)
        self.assertIn("Docker", message)

    def test_server_address_can_be_omitted_or_a_hostname(self):
        with patch("app.multiplayer.os.environ", {"GAME_SERVER_HOST": ""}):
            self.assertEqual(
                MultiplayerClient._resolve_host(""),
                "10.1.136.50",
            )
            self.assertEqual(
                MultiplayerClient._resolve_host("beatforge.example.org"),
                "beatforge.example.org",
            )

    def test_server_address_uses_configured_default_when_field_is_empty(self):
        with patch("app.multiplayer.os.environ", {
            "GAME_SERVER_HOST": "beatforge.example.org"
        }):
            self.assertEqual(
                MultiplayerClient._resolve_host(""),
                "beatforge.example.org",
            )

    def test_session_can_stop_after_connection_is_refused(self):
        session = GameSession("127.0.0.1", "Alice", port=1)
        session.start(create_room=True)
        message = session.messages.get(timeout=3)
        self.assertEqual(message["type"], "NETWORK_ERROR")
        self.assertIn("127.0.0.1:1", message["message"])
        session.stop()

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

    async def test_host_accepts_new_match_after_all_players_leave(self):
        host = GameHost(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await host.start()
        clients = [
            GameClient(self.root / "alice_songs"),
            GameClient(self.root / "bob_songs"),
        ]
        try:
            for client, name in zip(clients, ("Alice", "Bob")):
                await client.connect("127.0.0.1", name, host.port)
            for client in clients:
                await client.ready()
            for client in clients:
                await next_event(client, "START")
            for client in clients:
                await client.finish(100, 0.9, 2)
            for client in clients:
                await next_event(client, "RESULTS")
                await client.close()

            async def wait_for_room_reset():
                while host.metrics_snapshot()["game_started"]:
                    await asyncio.sleep(0.01)

            await asyncio.wait_for(wait_for_room_reset(), timeout=2)

            for client, name in zip(clients, ("Cara", "Dan")):
                await client.connect("127.0.0.1", name, host.port)
            for client in clients:
                await client.ready()
            for client in clients:
                await next_event(client, "START")
        finally:
            for client in clients:
                await client.close()
            await host.close()

    async def test_room_manager_accepts_match_while_another_is_running(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
            min_players=2,
            max_players=4,
        )
        await manager.start()
        clients = [
            GameClient(self.root / f"room_player_{index}")
            for index in range(4)
        ]
        try:
            await clients[0].connect("127.0.0.1", "Alice", manager.port)
            await clients[1].connect("127.0.0.1", "Bob", manager.port)
            await clients[0].ready()
            await clients[1].ready()
            await next_event(clients[0], "START")
            await next_event(clients[1], "START")

            rooms = await GameClient.list_rooms("127.0.0.1", manager.port)
            self.assertEqual(rooms, [])

            new_room = await clients[2].connect(
                "127.0.0.1",
                "Cara",
                manager.port,
                create_room=True,
            )
            await clients[3].connect(
                "127.0.0.1",
                "Dan",
                manager.port,
                room_id=new_room["room_code"],
            )
            await clients[2].ready()
            await clients[3].ready()
            await next_event(clients[2], "START")
            await next_event(clients[3], "START")

            self.assertEqual(len(manager._rooms), 2)
            self.assertEqual(manager.metrics_snapshot()["game_started"], 2)
            self.assertEqual(manager.metrics_snapshot()["players_connected"], 4)
        finally:
            for client in clients:
                await client.close()
            await manager.close()

    async def test_room_list_shows_players_in_waiting_room(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await manager.start()
        client = GameClient(self.root / "listed_player")
        try:
            welcome = await client.connect(
                "127.0.0.1", "Bob", manager.port, create_room=True
            )
            updated_rooms = await GameClient.list_rooms(
                "127.0.0.1", manager.port
            )
            self.assertEqual(updated_rooms[0]["players"], ["Bob"])
            self.assertEqual(updated_rooms[0]["player_count"], 1)
            self.assertNotIn("room_code", updated_rooms[0])
            self.assertNotIn("room_id", updated_rooms[0])
            guest = GameClient(self.root / "listed_guest")
            await guest.connect(
                "127.0.0.1",
                "Alice",
                manager.port,
                room_id=welcome["room_code"],
            )
            await guest.close()
        finally:
            await client.close()
            await manager.close()

    async def test_room_list_is_empty_until_a_player_creates_a_room(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await manager.start()
        try:
            self.assertEqual(
                await GameClient.list_rooms("127.0.0.1", manager.port),
                [],
            )
        finally:
            await manager.close()

    async def test_music_catalog_can_be_read_from_the_game_server(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await manager.start()
        try:
            songs = await GameClient.list_music("127.0.0.1", manager.port)
            self.assertEqual(len(songs), 1)
            self.assertEqual(songs[0]["title"], self.level["title"])
            self.assertEqual(songs[0]["difficulty"], self.level["difficulty"])
        finally:
            await manager.close()

    async def test_room_creator_can_select_a_server_available_song(self):
        other_audio_path = self.root / "other-track.wav"
        other_audio_bytes = b"a different song on the server"
        other_audio_path.write_bytes(other_audio_bytes)
        other_level = {
            **self.level,
            "title": "Other track",
            "audio_hash": hashlib.sha256(other_audio_bytes).hexdigest(),
        }
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
            available_games={42: (other_level, other_audio_path)},
            music_catalog=[{
                "song_id": 42,
                "title": "Other track",
                "difficulty": other_level["difficulty"],
            }],
        )
        await manager.start()
        creator = GameClient(self.root / "selected_track_songs")
        try:
            welcome = await creator.connect(
                "127.0.0.1",
                "Alice",
                manager.port,
                create_room=True,
                song_id=42,
            )
            self.assertEqual(creator.level, other_level)
            self.assertEqual(creator.audio_path.read_bytes(), other_audio_bytes)
            self.assertEqual(welcome["room_code"], manager._rooms[0].room_id)
        finally:
            await creator.close()
            await manager.close()

    async def test_room_creator_cannot_select_an_unavailable_song(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
            available_games={42: (self.level, self.audio_path)},
            music_catalog=[{
                "song_id": 42,
                "title": "Test",
                "difficulty": 1,
            }],
        )
        await manager.start()
        session = GameSession("127.0.0.1", "Alice", manager.port)
        try:
            session.start(create_room=True, song_id=999)
            message = await asyncio.wait_for(
                asyncio.to_thread(session.messages.get, True, 3),
                timeout=4,
            )
            self.assertEqual(message["type"], "NETWORK_ERROR")
            self.assertIn("n'est plus disponible", message["message"])
        finally:
            session.stop()
            await manager.close()

    async def test_game_session_lists_rooms_without_exposing_join_codes(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await manager.start()
        creator = GameClient(self.root / "browser_creator")
        session = GameSession("127.0.0.1", "Viewer", manager.port)
        try:
            await creator.connect(
                "127.0.0.1",
                "Alice",
                manager.port,
                create_room=True,
            )
            session.start(list_rooms=True)
            message = await asyncio.wait_for(
                asyncio.to_thread(session.messages.get, True, 3),
                timeout=4,
            )
            self.assertEqual(message["type"], "ROOMS")
            self.assertEqual(message["rooms"][0]["players"], ["Alice"])
            self.assertNotIn("room_code", message["rooms"][0])
            self.assertNotIn("room_id", message["rooms"][0])
        finally:
            session.stop()
            await creator.close()
            await manager.close()

    async def test_game_session_creates_a_room_and_connects_directly(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await manager.start()
        session = GameSession("127.0.0.1", "Alice", manager.port)
        try:
            session.start(create_room=True)
            connected_message = await asyncio.wait_for(
                asyncio.to_thread(session.messages.get, True, 3),
                timeout=4,
            )
            self.assertEqual(connected_message["type"], "CONNECTED")
            self.assertEqual(connected_message["level"], self.level)
            self.assertRegex(
                connected_message["welcome"]["room_code"],
                r"^[A-HJ-NP-Z2-9]{6}$",
            )
            self.assertEqual(
                Path(connected_message["audio_path"]).read_bytes(),
                self.audio_bytes,
            )
        finally:
            session.stop()
            await manager.close()

    async def test_custom_wav_level_creates_a_room_and_is_shared_with_players(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await manager.start()
        creator = GameClient(self.root / "custom_creator_songs")
        guest = GameClient(self.root / "custom_guest_songs")
        custom_bytes = b"custom generated wav audio"
        custom_path = self.root / "custom.wav"
        custom_path.write_bytes(custom_bytes)
        custom_level = {
            **self.level,
            "title": "Custom generated level",
            "audio_hash": hashlib.sha256(custom_bytes).hexdigest(),
        }
        try:
            welcome = await creator.connect(
                "127.0.0.1",
                "Alice",
                manager.port,
                create_room=True,
                custom_level=custom_level,
                custom_audio_path=custom_path,
            )
            self.assertEqual(creator.level, custom_level)
            self.assertEqual(creator.audio_path.read_bytes(), custom_bytes)

            await guest.connect(
                "127.0.0.1",
                "Bob",
                manager.port,
                room_id=welcome["room_code"],
            )
            self.assertEqual(guest.level, custom_level)
            self.assertEqual(guest.audio_path.read_bytes(), custom_bytes)

            room = next(
                room for room in manager._rooms
                if room.room_id == welcome["room_code"]
            )
            server_audio_path = room.audio_path
            self.assertTrue(server_audio_path.is_file())
            await creator.close()
            for _ in range(50):
                if len(room._peers) == 1:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(len(room._peers), 1)
            self.assertTrue(server_audio_path.is_file())

            await guest.close()
            for _ in range(50):
                if not server_audio_path.exists():
                    break
                await asyncio.sleep(0.01)
            self.assertFalse(server_audio_path.exists())
            self.assertNotIn(room, manager._rooms)
        finally:
            await creator.close()
            await guest.close()
            await manager.close()

    async def test_server_validation_error_is_not_mislabeled_as_socket_failure(self):
        invalid_level = {
            **self.level,
            "notes": [[100, 4, 0]],
        }
        manager = GameRoomManager(
            invalid_level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await manager.start()
        session = GameSession("127.0.0.1", "Alice", manager.port)
        try:
            session.start(create_room=True)
            message = await asyncio.wait_for(
                asyncio.to_thread(session.messages.get, True, 3),
                timeout=4,
            )
            self.assertEqual(message["type"], "NETWORK_ERROR")
            self.assertEqual(
                message["message"],
                "Colonne ou duree de note invalide.",
            )
        finally:
            session.stop()
            await manager.close()

    async def test_players_can_join_created_room_using_its_code(self):
        manager = GameRoomManager(
            self.level,
            host="127.0.0.1",
            port=0,
            audio_path=self.audio_path,
        )
        await manager.start()
        creator = GameClient(self.root / "creator_songs")
        guest = GameClient(self.root / "guest_songs")
        invalid_guest = GameClient(self.root / "invalid_guest_songs")
        try:
            creator_welcome = await creator.connect(
                "127.0.0.1", "Alice", manager.port, create_room=True
            )
            room_code = creator_welcome["room_code"]
            guest_welcome = await guest.connect(
                "127.0.0.1",
                "Bob",
                manager.port,
                room_id=room_code.lower(),
            )
            self.assertEqual(guest_welcome["room_code"], room_code)
            self.assertEqual(
                [player["name"] for player in guest_welcome["players"]],
                ["Alice", "Bob"],
            )
            with self.assertRaisesRegex(ConnectionError, "salon"):
                await invalid_guest.connect(
                    "127.0.0.1",
                    "Eve",
                    manager.port,
                    room_id="000000",
                )
        finally:
            await creator.close()
            await guest.close()
            await invalid_guest.close()
            await manager.close()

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
