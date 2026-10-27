"""LAN client for receiving the shared level and score updates."""

import asyncio
from typing import Any

from config import TCP_PORT
from network.protocol import ProtocolError, encode_message, read_message
from utils.validation import validate_level


class GameClient:
    def __init__(self) -> None:
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.player_id: str | None = None
        self.players: list[dict[str, Any]] = []
        self.level: dict[str, Any] | None = None
        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._receive_task: asyncio.Task[None] | None = None
        self._send_lock = asyncio.Lock()

    async def connect(
        self, host: str, player_name: str, port: int = TCP_PORT
    ) -> dict[str, Any]:
        if self.writer is not None:
            raise RuntimeError("Le client est deja connecte.")
        if not player_name.strip() or len(player_name) > 24:
            raise ValueError("Pseudo invalide.")
        self.reader, self.writer = await asyncio.open_connection(host, port)
        try:
            await self._send({"type": "HELLO", "name": player_name.strip()})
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
        except BaseException:
            await self.close()
            raise
        self._receive_task = asyncio.create_task(self._receive_messages())
        return welcome

    async def ready(self) -> None:
        await self._send({"type": "READY"})

    async def send_score(self, score: int, accuracy: float, max_combo: int) -> None:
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