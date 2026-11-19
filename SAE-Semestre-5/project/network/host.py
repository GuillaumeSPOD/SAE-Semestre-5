"""Authoritative TCP game host: distributes levels and relays live player scores."""

import asyncio
import base64
import hashlib
import logging
import math
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from config import MAX_AUDIO_SIZE_BYTES, NETWORK_AUDIO_CHUNK_SIZE, TCP_PORT
from network.protocol import encode_message, read_message
from utils.validation import validate_level

logger = logging.getLogger(__name__)


@dataclass
class _Peer:
    player_id: str
    name: str
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    ready: bool = False
    finished: bool = False
    score: dict[str, int | float] | None = None


class GameHost:
    """Host a game; ``events`` contains player and score updates for the UI."""

    def __init__(
        self,
        level: dict[str, Any],
        host: str = "0.0.0.0",
        port: int = TCP_PORT,
        room_name: str = "BeatForge",
        host_name: str = "Hote",
        *,
        audio_path: str | Path,
        host_player: bool = True,
        min_players: int = 1,
        max_players: int | None = None,
        auto_start: bool = False,
    ) -> None:
        validate_level(level)
        if not isinstance(host_player, bool) or not isinstance(auto_start, bool):
            raise ValueError("Les options host_player et auto_start doivent etre booleennes.")
        if isinstance(min_players, bool) or not isinstance(min_players, int) or min_players < 1:
            raise ValueError("Le nombre minimum de joueurs doit etre un entier positif.")
        if max_players is not None and (
            isinstance(max_players, bool)
            or not isinstance(max_players, int)
            or max_players < min_players
        ):
            raise ValueError("Le nombre maximum de joueurs doit etre superieur au minimum.")
        self.audio_path = Path(audio_path)
        if self.audio_path.suffix.lower() not in {".mp3", ".wav", ".ogg"}:
            raise ValueError("Format audio non pris en charge.")
        if not self.audio_path.is_file():
            raise FileNotFoundError(f"Fichier audio introuvable: {self.audio_path}")
        audio_size = self.audio_path.stat().st_size
        if not 0 < audio_size <= MAX_AUDIO_SIZE_BYTES:
            raise ValueError("Taille de fichier audio invalide ou trop importante.")
        if _sha256_file(self.audio_path) != level["audio_hash"]:
            raise ValueError("Le hash du fichier audio ne correspond pas au niveau.")
        self.level = level
        self.host = host
        self.port = port
        self.room_name = room_name
        self.host_name = host_name
        self.host_player = host_player
        self.min_players = min_players
        self.max_players = max_players
        self.auto_start = auto_start
        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._server: asyncio.Server | None = None
        self._peers: dict[str, _Peer] = {}
        self._host_score: dict[str, int | float] | None = None
        self._host_finished = False
        self._results_sent = False
        self._game_started = False

    @property
    def players(self) -> list[dict[str, Any]]:
        players = [{
            "player_id": "host",
            "name": self.host_name,
            "ready": True,
            "finished": self._host_finished,
            "score": self._host_score,
        }] if self.host_player else []
        players.extend({
            "player_id": peer.player_id,
            "name": peer.name,
            "ready": peer.ready,
            "finished": peer.finished,
            "score": peer.score,
        } for peer in self._peers.values())
        return players

    @property
    def game_started(self) -> bool:
        return self._game_started

    async def start(self) -> None:
        if self._server is not None:
            raise RuntimeError("Le serveur est deja demarre.")
        server = await asyncio.start_server(
            self._handle_connection, self.host, self.port
        )
        self._server = server
        self.port = int(server.sockets[0].getsockname()[1])

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        peers = list(self._peers.values())
        self._peers.clear()
        for peer in peers:
            peer.writer.close()
        await asyncio.gather(
            *(peer.writer.wait_closed() for peer in peers),
            return_exceptions=True,
        )

    async def start_game(self) -> None:
        if self._game_started:
            raise RuntimeError("La partie a deja commence.")
        if len(self._peers) < self.min_players:
            raise RuntimeError("Pas assez de joueurs pour demarrer la partie.")
        if any(not peer.ready for peer in self._peers.values()):
            raise RuntimeError("Tous les joueurs doivent etre prets.")
        self._game_started = True
        await self._broadcast({"type": "START"})
        await self.events.put({"type": "START"})

    async def update_host_score(
        self, score: int, accuracy: float, max_combo: int
    ) -> None:
        if not self.host_player:
            raise RuntimeError("Cette salle n'a pas de joueur hote.")
        if not self._game_started or self._host_finished:
            raise RuntimeError("Le score de l'hote ne peut pas etre modifie maintenant.")
        stats = _validate_score(score, accuracy, max_combo)
        self._host_score = stats
        message = {
            "type": "SCORE", "player_id": "host",
            "name": self.host_name, **stats,
        }
        await self._broadcast(message)
        await self.events.put(message)

    async def finish_host(
        self, score: int, accuracy: float, max_combo: int
    ) -> None:
        if not self.host_player:
            raise RuntimeError("Cette salle n'a pas de joueur hote.")
        if not self._game_started or self._host_finished:
            raise RuntimeError("La partie de l'hote est deja terminee ou non demarree.")
        self._host_score = _validate_score(score, accuracy, max_combo)
        self._host_finished = True
        message = {
            "type": "FINISH", "player_id": "host",
            "name": self.host_name, **self._host_score,
        }
        await self._broadcast(message)
        await self.events.put(message)
        await self._publish_results_if_finished()

    async def _handle_connection(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        peer: _Peer | None = None
        try:
            hello = await asyncio.wait_for(read_message(reader), timeout=10)
            if hello["type"] != "HELLO":
                raise ValueError("Le premier message doit etre HELLO.")
            if self._game_started:
                raise ValueError("La partie a deja commence.")
            if self.max_players is not None and len(self._peers) >= self.max_players:
                raise ValueError("La salle est complete.")
            name = hello.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > 24:
                raise ValueError("Pseudo invalide.")
            peer = _Peer(uuid.uuid4().hex, name.strip(), reader, writer)
            self._peers[peer.player_id] = peer
            await self._send(peer, {
                "type": "WELCOME",
                "player_id": peer.player_id,
                "players": self.players,
                "room_name": self.room_name,
            })
            await self._send(peer, {"type": "LEVEL", "level": self.level})
            await self._send_audio(peer)
            await self._broadcast_players()
            await self.events.put({"type": "PLAYER_JOINED", "player": self._public_player(peer)})

            while True:
                message = await read_message(reader)
                await self._handle_message(peer, message)
                if message["type"] == "LEAVE":
                    break
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        except (ValueError, asyncio.TimeoutError) as error:
            logger.info("Connexion LAN refusee: %s", error)
            try:
                await self._send_raw(writer, {"type": "ERROR", "message": str(error)})
            except (ConnectionError, asyncio.IncompleteReadError):
                pass
        finally:
            if peer is not None and self._peers.pop(peer.player_id, None) is not None:
                writer.close()
                await writer.wait_closed()
                await self._broadcast_players()
                await self.events.put({
                    "type": "PLAYER_LEFT", "player_id": peer.player_id,
                    "name": peer.name,
                })
                await self._publish_results_if_finished()
                if not self.host_player and not self._peers and self._game_started:
                    self._host_score = None
                    self._host_finished = False
                    self._results_sent = False
                    self._game_started = False
                    await self.events.put({"type": "ROOM_RESET"})
            elif peer is None:
                writer.close()
                await writer.wait_closed()

    async def _handle_message(self, peer: _Peer, message: dict[str, Any]) -> None:
        kind = message["type"]
        if kind == "READY":
            if self._game_started:
                raise ValueError("La partie a deja commence.")
            peer.ready = True
            await self._broadcast_players()
            await self.events.put({"type": "PLAYER_READY", "player": self._public_player(peer)})
            if (
                self.auto_start
                and not self._game_started
                and len(self._peers) >= self.min_players
                and all(connected_peer.ready for connected_peer in self._peers.values())
            ):
                await self.start_game()
        elif kind == "SCORE":
            if not self._game_started or peer.finished:
                raise ValueError("Le joueur ne peut pas envoyer de score maintenant.")
            peer.score = _validate_score(
                message.get("score"), message.get("accuracy"), message.get("max_combo")
            )
            forwarded = {
                "type": "SCORE", "player_id": peer.player_id,
                "name": peer.name, **peer.score,
            }
            await self._broadcast(forwarded)
            await self.events.put(forwarded)
        elif kind == "FINISH":
            if not self._game_started or peer.finished:
                raise ValueError("La partie du joueur est deja terminee ou non demarree.")
            peer.score = _validate_score(
                message.get("score"), message.get("accuracy"), message.get("max_combo")
            )
            peer.finished = True
            finished = {
                "type": "FINISH", "player_id": peer.player_id,
                "name": peer.name, **peer.score,
            }
            await self._broadcast(finished)
            await self.events.put(finished)
            await self._publish_results_if_finished()
        elif kind == "LEAVE":
            return
        else:
            raise ValueError(f"Message inattendu du client: {kind}.")

    async def _publish_results_if_finished(self) -> None:
        if self._results_sent or not self._peers or not all(
            peer.finished for peer in self._peers.values()
        ):
            return
        if self.host_player and not self._host_finished:
            return
        scores = [
            {"player_id": "host", "name": self.host_name, **self._host_score}
        ] if self.host_player and self._host_score is not None else []
        scores.extend(
            {"player_id": peer.player_id, "name": peer.name, **peer.score}
            for peer in self._peers.values() if peer.score is not None
        )
        scores.sort(key=lambda result: (
            -int(result["score"]), -float(result["accuracy"]), -int(result["max_combo"])
        ))
        results = {"type": "RESULTS", "scores": scores}
        self._results_sent = True
        await self._broadcast(results)
        await self.events.put(results)

    async def _broadcast_players(self) -> None:
        await self._broadcast({"type": "PLAYERS", "players": self.players})

    async def _broadcast(self, message: dict[str, Any]) -> None:
        peers = list(self._peers.values())
        results = await asyncio.gather(
            *(self._send(peer, message) for peer in peers),
            return_exceptions=True,
        )
        for peer, result in zip(peers, results):
            if isinstance(result, Exception):
                logger.info("Envoi impossible au joueur %s: %s", peer.name, result)

    async def _send(self, peer: _Peer, message: dict[str, Any]) -> None:
        async with peer.send_lock:
            peer.writer.write(encode_message(message))
            await peer.writer.drain()

    async def _send_audio(self, peer: _Peer) -> None:
        size = self.audio_path.stat().st_size
        if not 0 < size <= MAX_AUDIO_SIZE_BYTES:
            raise ValueError("Taille de fichier audio invalide ou trop importante.")
        await self._send(peer, {
            "type": "AUDIO_BEGIN",
            "audio_hash": self.level["audio_hash"],
            "size": size,
            "extension": self.audio_path.suffix.lower(),
        })
        digest = hashlib.sha256()
        sent = 0
        with self.audio_path.open("rb") as audio_file:
            while chunk := audio_file.read(NETWORK_AUDIO_CHUNK_SIZE):
                digest.update(chunk)
                await self._send(peer, {
                    "type": "AUDIO_CHUNK",
                    "offset": sent,
                    "data": base64.b64encode(chunk).decode("ascii"),
                })
                sent += len(chunk)
        if digest.hexdigest() != self.level["audio_hash"] or sent != size:
            raise ValueError("Le fichier audio a change pendant son transfert.")
        await self._send(peer, {"type": "AUDIO_END"})

    @staticmethod
    async def _send_raw(writer: asyncio.StreamWriter, message: dict[str, Any]) -> None:
        writer.write(encode_message(message))
        await writer.drain()

    @staticmethod
    def _public_player(peer: _Peer) -> dict[str, Any]:
        return {
            "player_id": peer.player_id,
            "name": peer.name,
            "ready": peer.ready,
            "finished": peer.finished,
            "score": peer.score,
        }


def _validate_score(score: Any, accuracy: Any, max_combo: Any) -> dict[str, int | float]:
    if isinstance(score, bool) or not isinstance(score, int) or score < 0:
        raise ValueError("Score invalide.")
    if (
        isinstance(accuracy, bool)
        or not isinstance(accuracy, (int, float))
        or not math.isfinite(accuracy)
        or not 0 <= accuracy <= 1
    ):
        raise ValueError("Precision invalide.")
    if isinstance(max_combo, bool) or not isinstance(max_combo, int) or max_combo < 0:
        raise ValueError("Combo invalide.")
    return {"score": score, "accuracy": float(accuracy), "max_combo": max_combo}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as audio_file:
        while chunk := audio_file.read(NETWORK_AUDIO_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()