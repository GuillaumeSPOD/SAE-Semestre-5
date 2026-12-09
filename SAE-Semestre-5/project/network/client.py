"""TCP game client for downloading a level and receiving live score updates."""

import asyncio
import base64
import binascii
import hashlib
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from config import MAX_AUDIO_SIZE_BYTES, NETWORK_AUDIO_CHUNK_SIZE, SONGS_DIR, TCP_PORT
from network.protocol import ProtocolError, encode_message, read_message
from utils.validation import validate_level


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as audio_file:
        while chunk := audio_file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class GameClient:
    def __init__(self, audio_dir: str | Path = SONGS_DIR) -> None:
        self.audio_dir = Path(audio_dir)
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.player_id: str | None = None
        self.players: list[dict[str, Any]] = []
        self.level: dict[str, Any] | None = None
        self.audio_path: Path | None = None
        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._receive_task: asyncio.Task[None] | None = None
        self._send_lock = asyncio.Lock()

    async def connect(
        self,
        host: str,
        player_name: str,
        port: int = TCP_PORT,
        room_id: str | None = None,
        *,
        create_room: bool = False,
        song_id: int | None = None,
        custom_level: dict[str, Any] | None = None,
        custom_audio_path: str | Path | None = None,
    ) -> dict[str, Any]:
        if self.writer is not None:
            raise RuntimeError("Le client est deja connecte.")
        if not player_name.strip() or len(player_name) > 24:
            raise ValueError("Pseudo invalide.")
        if (custom_level is None) != (custom_audio_path is None):
            raise ValueError("Le niveau et son fichier audio doivent etre fournis ensemble.")
        if custom_level is not None:
            if not create_room or song_id is not None:
                raise ValueError(
                    "Un niveau WAV personnalise est uniquement accepte a la creation."
                )
            validate_level(custom_level)
            custom_audio_path = Path(custom_audio_path)
            if (
                custom_audio_path.suffix.lower() != ".wav"
                or not custom_audio_path.is_file()
            ):
                raise ValueError("Le fichier audio personnalise doit etre un WAV.")
            size = custom_audio_path.stat().st_size
            if not 0 < size <= MAX_AUDIO_SIZE_BYTES:
                raise ValueError("Taille de fichier audio invalide ou trop importante.")
            if _sha256_file(custom_audio_path) != custom_level["audio_hash"]:
                raise ValueError("Le hash audio ne correspond pas au niveau.")
        self.reader, self.writer = await asyncio.open_connection(host, port)
        try:
            if custom_level is not None:
                request = {
                    "type": "CREATE_ROOM_CUSTOM",
                    "name": player_name.strip(),
                    "level": custom_level,
                }
            elif create_room:
                request = {
                    "type": "CREATE_ROOM",
                    "name": player_name.strip(),
                }
                if song_id is not None:
                    request["song_id"] = song_id
            elif room_id is not None:
                request = {
                    "type": "JOIN_ROOM",
                    "name": player_name.strip(),
                    "room_code": room_id.strip().upper(),
                }
            else:
                request = {
                    "type": "HELLO",
                    "name": player_name.strip(),
                    "room_id": None,
                }
            await self._send(request)
            if custom_level is not None:
                await self._send_custom_audio(custom_audio_path, custom_level)
            welcome = await asyncio.wait_for(read_message(self.reader), timeout=10)
            if welcome["type"] == "ERROR":
                raise ConnectionError(welcome.get("message", "Connexion refusee."))
            if welcome["type"] != "WELCOME":
                raise ConnectionError("Reponse WELCOME attendue.")
            self.player_id = welcome.get("player_id")
            self.players = welcome.get("players", [])
            level_message = await asyncio.wait_for(read_message(self.reader), timeout=10)
            if level_message["type"] != "LEVEL":
                raise ConnectionError("Le niveau de la partie n'a pas ete recu.")
            self.level = level_message.get("level")
            validate_level(self.level)
            cached_audio = self._find_cached_audio(self.level["audio_hash"])
            await self._send({
                "type": "AUDIO_CACHED" if cached_audio else "AUDIO_REQUEST",
                "audio_hash": self.level["audio_hash"],
            })
            self.audio_path = (
                cached_audio if cached_audio else await self._receive_audio()
            )
        except BaseException:
            await self.close()
            raise
        self._receive_task = asyncio.create_task(self._receive_messages())
        return welcome

    @staticmethod
    async def list_rooms(host: str, port: int = TCP_PORT) -> list[dict[str, Any]]:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=10
        )
        try:
            writer.write(encode_message({"type": "LIST_ROOMS"}))
            await writer.drain()
            response = await asyncio.wait_for(read_message(reader), timeout=10)
            if response["type"] == "ERROR":
                raise ConnectionError(response.get("message", "Liste des salons indisponible."))
            if response["type"] != "ROOMS":
                raise ConnectionError("Reponse ROOMS attendue.")
            rooms = response.get("rooms")
            if not isinstance(rooms, list):
                raise ConnectionError("Liste de salons invalide.")
            return rooms
        finally:
            writer.close()
            await writer.wait_closed()

    @staticmethod
    async def list_music(host: str, port: int = TCP_PORT) -> list[dict[str, Any]]:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=10
        )
        try:
            writer.write(encode_message({"type": "LIST_MUSIC"}))
            await writer.drain()
            response = await asyncio.wait_for(read_message(reader), timeout=10)
            if response["type"] == "ERROR":
                raise ConnectionError(
                    response.get("message", "Catalogue musical indisponible.")
                )
            if response["type"] != "MUSIC":
                raise ConnectionError("Reponse MUSIC attendue.")
            songs = response.get("songs")
            if not isinstance(songs, list):
                raise ConnectionError("Catalogue musical invalide.")
            return songs
        finally:
            writer.close()
            await writer.wait_closed()

    def _find_cached_audio(self, audio_hash: str) -> Path | None:
        for path in self.audio_dir.glob(f"{audio_hash}.*"):
            if path.suffix.lower() not in {".mp3", ".wav", ".ogg"}:
                continue
            if not path.is_file():
                continue
            digest = hashlib.sha256()
            with path.open("rb") as audio_file:
                while chunk := audio_file.read(1024 * 1024):
                    digest.update(chunk)
            if digest.hexdigest() == audio_hash:
                return path
        return None

    async def ready(self) -> None:
        await self._send({"type": "READY"})

    async def send_score(self, score: int, accuracy: float, max_combo: int) -> None:
        if (
            isinstance(accuracy, bool)
            or not isinstance(accuracy, (int, float))
            or not math.isfinite(accuracy)
        ):
            raise ValueError("Precision invalide.")
        await self._send({
            "type": "SCORE", "score": score,
            "accuracy": accuracy, "max_combo": max_combo,
        })

    async def finish(self, score: int, accuracy: float, max_combo: int) -> None:
        await self._send({
            "type": "FINISH", "score": score,
            "accuracy": accuracy, "max_combo": max_combo,
        })

    async def close(self) -> None:
        if self.writer is None:
            return
        writer = self.writer
        task = self._receive_task
        self.writer = None
        self.reader = None
        self._receive_task = None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if not writer.is_closing():
            try:
                writer.write(encode_message({"type": "LEAVE"}))
                await writer.drain()
            except (ConnectionError, OSError):
                pass
            writer.close()
        await writer.wait_closed()

    async def _send(self, message: dict[str, Any]) -> None:
        if self.writer is None:
            raise ConnectionError("Client non connecte.")
        async with self._send_lock:
            self.writer.write(encode_message(message))
            await self.writer.drain()

    async def _send_custom_audio(
        self, audio_path: str | Path, level: dict[str, Any]
    ) -> None:
        path = Path(audio_path)
        size = path.stat().st_size
        await self._send({
            "type": "CUSTOM_AUDIO_BEGIN",
            "audio_hash": level["audio_hash"],
            "size": size,
            "extension": ".wav",
        })
        digest = hashlib.sha256()
        sent = 0
        with path.open("rb") as audio_file:
            while chunk := audio_file.read(NETWORK_AUDIO_CHUNK_SIZE):
                digest.update(chunk)
                await self._send({
                    "type": "CUSTOM_AUDIO_CHUNK",
                    "offset": sent,
                    "data": base64.b64encode(chunk).decode("ascii"),
                })
                sent += len(chunk)
        if digest.hexdigest() != level["audio_hash"] or sent != size:
            raise ValueError("Le fichier audio a change pendant son transfert.")
        await self._send({"type": "CUSTOM_AUDIO_END"})

    async def _receive_audio(self) -> Path:
        assert self.reader is not None
        begin = await asyncio.wait_for(read_message(self.reader), timeout=30)
        if begin["type"] != "AUDIO_BEGIN":
            raise ConnectionError("Le fichier audio du niveau n'a pas ete annonce.")
        audio_hash = begin.get("audio_hash")
        size = begin.get("size")
        extension = begin.get("extension")
        if (
            audio_hash != self.level["audio_hash"]
            or isinstance(size, bool)
            or not isinstance(size, int)
            or not 0 < size <= MAX_AUDIO_SIZE_BYTES
            or extension not in {".mp3", ".wav", ".ogg"}
        ):
            raise ValueError("Informations du fichier audio invalides.")

        self.audio_dir.mkdir(parents=True, exist_ok=True)
        destination = self.audio_dir / f"{audio_hash}{extension}"
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{audio_hash}.", suffix=".part", dir=self.audio_dir
        )
        temporary_path = Path(temporary_name)
        digest = hashlib.sha256()
        received = 0
        try:
            with os.fdopen(descriptor, "wb") as audio_file:
                while True:
                    message = await asyncio.wait_for(read_message(self.reader), timeout=30)
                    if message["type"] == "AUDIO_END":
                        break
                    if message["type"] != "AUDIO_CHUNK":
                        raise ValueError("Bloc audio inattendu.")
                    offset = message.get("offset")
                    encoded = message.get("data")
                    if (
                        isinstance(offset, bool)
                        or offset != received
                        or not isinstance(encoded, str)
                    ):
                        raise ValueError("Ordre des blocs audio invalide.")
                    try:
                        chunk = base64.b64decode(encoded, validate=True)
                    except (ValueError, binascii.Error) as error:
                        raise ValueError("Bloc audio invalide.") from error
                    if (
                        not chunk
                        or len(chunk) > NETWORK_AUDIO_CHUNK_SIZE
                        or received + len(chunk) > size
                    ):
                        raise ValueError("Taille de bloc audio invalide.")
                    audio_file.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
            if received != size or digest.hexdigest() != audio_hash:
                raise ValueError("Le fichier audio recu ne correspond pas au niveau.")
            os.replace(temporary_path, destination)
            return destination
        except BaseException:
            temporary_path.unlink(missing_ok=True)
            raise

    async def _receive_messages(self) -> None:
        assert self.reader is not None
        try:
            while True:
                message = await read_message(self.reader)
                if message["type"] == "PLAYERS":
                    self.players = message["players"]
                await self.events.put(message)
        except asyncio.CancelledError:
            raise
        except (asyncio.IncompleteReadError, ConnectionError) as error:
            await self.events.put({"type": "DISCONNECTED", "message": str(error)})
        except (ProtocolError, ValueError) as error:
            await self.events.put({"type": "NETWORK_ERROR", "message": str(error)})