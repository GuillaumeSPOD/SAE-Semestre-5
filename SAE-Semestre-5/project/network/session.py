"""Thread bridge between the Pygame main loop and the asynchronous game client."""

import asyncio
import queue
import threading
from pathlib import Path
from typing import Any

from config import TCP_PORT
from network.client import GameClient


class GameSession:
    def __init__(
        self, host: str, name: str, port: int = TCP_PORT
    ) -> None:
        self.host = host
        self.name = name
        self.port = port
        self.messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stop_requested = threading.Event()
        self._create_room = False
        self._room_code: str | None = None
        self._list_rooms_only = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: GameClient | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(
        self,
        *,
        create_room: bool = False,
        room_code: str | None = None,
        list_rooms: bool = False,
        list_music: bool = False,
        song_id: int | None = None,
        custom_level: dict[str, Any] | None = None,
        custom_audio_path: str | Path | None = None,
    ) -> None:
        selected_modes = sum(
            (create_room, room_code is not None, list_rooms, list_music)
        )
        if selected_modes != 1:
            raise ValueError(
                "Choisissez une seule action : creer, lister les salons, "
                "lister les musiques ou rejoindre par code."
            )
        if song_id is not None and (
            not create_room
            or isinstance(song_id, bool)
            or not isinstance(song_id, int)
        ):
            raise ValueError("La musique ne peut etre choisie qu'a la creation.")
        if (custom_level is None) != (custom_audio_path is None):
            raise ValueError(
                "Le niveau et son fichier audio doivent etre fournis ensemble."
            )
        if custom_level is not None and (
            not create_room or song_id is not None
        ):
            raise ValueError(
                "Un niveau WAV personnalise est uniquement accepte a la creation."
            )
        self._create_room = create_room
        self._room_code = room_code.strip().upper() if room_code else None
        self._list_rooms_only = list_rooms
        self._list_music_only = list_music
        self._song_id = song_id
        self._custom_level = custom_level
        self._custom_audio_path = custom_audio_path
        self._thread.start()

    def send(self, operation: str, *args: Any) -> None:
        if self._loop is None or self._client is None:
            raise ConnectionError("Le client reseau n'est pas connecte.")
        method = getattr(self._client, operation)
        future = asyncio.run_coroutine_threadsafe(method(*args), self._loop)

        def report_failure(completed: Any) -> None:
            try:
                completed.result()
            except Exception as error:
                self.messages.put({
                    "type": "NETWORK_ERROR",
                    "message": str(error),
                })

        future.add_done_callback(report_failure)

    def stop(self) -> None:
        self._stop_requested.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3)

    def _run(self) -> None:
        asyncio.run(self._run_async())

    async def _run_async(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._client = GameClient()
        try:
            if self._list_rooms_only:
                rooms = await GameClient.list_rooms(self.host, self.port)
                self.messages.put({"type": "ROOMS", "rooms": rooms})
                return
            if self._list_music_only:
                songs = await GameClient.list_music(self.host, self.port)
                self.messages.put({"type": "MUSIC", "songs": songs})
                return
            welcome = await self._client.connect(
                self.host,
                self.name,
                port=self.port,
                room_id=self._room_code,
                create_room=self._create_room,
                song_id=self._song_id,
                custom_level=self._custom_level,
                custom_audio_path=self._custom_audio_path,
            )
            self.messages.put({
                "type": "CONNECTED",
                "welcome": welcome,
                "players": self._client.players,
                "level": self._client.level,
                "audio_path": str(self._client.audio_path),
            })
            while not self._stop_requested.is_set():
                try:
                    message = await asyncio.wait_for(
                        self._client.events.get(), timeout=0.1
                    )
                except asyncio.TimeoutError:
                    continue
                self.messages.put(message)
        except (OSError, ConnectionError, ValueError, asyncio.TimeoutError) as error:
            if not self._stop_requested.is_set():
                if isinstance(error, OSError) and (
                    isinstance(error, ConnectionRefusedError)
                    or getattr(error, "winerror", None) in {10061, 1225}
                ):
                    message = connection_error_message(
                        error, self.host, self.port
                    )
                elif isinstance(error, ConnectionError):
                    message = str(error)
                elif isinstance(error, OSError):
                    message = connection_error_message(
                        error, self.host, self.port
                    )
                else:
                    message = str(error)
                self.messages.put({
                    "type": "NETWORK_ERROR",
                    "message": message,
                })
        finally:
            await self._client.close()


def connection_error_message(error: OSError, host: str, port: int) -> str:
    if isinstance(error, ConnectionRefusedError) or getattr(
        error, "winerror", None
    ) in {10061, 1225}:
        return (
            f"Le serveur {host}:{port} refuse la connexion. "
            f"Verifiez qu'il est demarre et que le port TCP {port} "
            "est publie par Docker."
        )
    return f"Connexion impossible vers {host}:{port} : {error}"


def adapt_level_for_main(
    level: dict[str, Any], audio_path: str | Path
) -> dict[str, Any]:
    """Convert the wire-level schema into the format consumed by main.py."""
    notes = level.get("notes")
    if not isinstance(notes, list):
        raise ValueError("Le niveau reseau ne contient pas de notes valides.")
    return {
        "name": level["title"],
        "audio_path": Path(audio_path),
        "data": {
            "average_bpm": level["bpm"] or 120.0,
            "duration_ms": level["duration_ms"],
            "columns": 5,
            "notes": [
                {
                    "id": index,
                    "time_ms": note[0],
                    "column": note[1],
                    "duration_ms": note[2],
                }
                for index, note in enumerate(notes)
            ],
        },
    }


def score_dodge_run(note_count: int, damage_count: int) -> tuple[int, float]:
    if (
        isinstance(note_count, bool)
        or not isinstance(note_count, int)
        or note_count < 0
        or isinstance(damage_count, bool)
        or not isinstance(damage_count, int)
        or damage_count < 0
    ):
        raise ValueError("Le nombre de notes et de degats doit etre positif.")
    avoided = max(0, note_count - damage_count)
    return avoided * 1000, avoided / note_count if note_count else 1.0
