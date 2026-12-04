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
        *,
        audio_path: str | Path,
        min_players: int = 2,
        max_players: int = 8,
    ) -> None:
        if (
            isinstance(min_players, bool)
            or not isinstance(min_players, int)
            or isinstance(max_players, bool)
            or not isinstance(max_players, int)
            or min_players < 2
            or max_players < min_players
        ):
            raise ValueError("Limites de joueurs invalides.")
        validate_level(level)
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
        self.min_players = min_players
        self.max_players = max_players
        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._server: asyncio.Server | None = None
        self._peers: dict[str, _Peer] = {}
        self._participants: dict[str, str] = {}
        self._finished_scores: dict[str, dict[str, Any]] = {}
        self._results_sent = False
        self._game_started = False
        self._connections_total = 0
        self._score_updates_total = 0
        self._finished_players_total = 0
        self._scores_by_player: dict[str, dict[str, int | float]] = {}

    @property
    def players(self) -> list[dict[str, Any]]:
        return [
            {
                "player_id": peer.player_id,
                "name": peer.name,
                "ready": peer.ready,
                "finished": peer.finished,
                "score": peer.score,
            }
            for peer in self._peers.values()
        ]

    def metrics_snapshot(self) -> dict[str, int | float]:
        scores = list(self._scores_by_player.values())
        score_count = len(scores)
        return {
            "players_connected": len(self._peers),
            "players_ready": sum(peer.ready for peer in self._peers.values()),
            "game_started": int(self._game_started),
            "games_started_total": int(self._game_started),
            "connections_total": self._connections_total,
            "score_updates_total": self._score_updates_total,
            "players_finished_total": self._finished_players_total,
            "scored_players": score_count,
            "score_average": (
                sum(int(score["score"]) for score in scores) / score_count
                if score_count else 0.0
            ),
            "score_max": max(
                (int(score["score"]) for score in scores), default=0
            ),
            "accuracy_average": (
                sum(float(score["accuracy"]) for score in scores) / score_count
                if score_count else 0.0
            ),
            "max_combo": max(
                (int(score["max_combo"]) for score in scores), default=0
            ),
        }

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
            raise RuntimeError("Pas assez de joueurs pour commencer.")
        if any(not peer.ready for peer in self._peers.values()):
            raise RuntimeError("Tous les joueurs doivent etre prets.")
        self._game_started = True
        self._participants = {
            peer.player_id: peer.name for peer in self._peers.values()
        }
        message = {"type": "START", "start_in": 2.0}
        await self._broadcast(message)
        await self.events.put(message)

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
            if len(self._peers) >= self.max_players:
                raise ValueError("La partie est complete.")
            name = hello.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > 24:
                raise ValueError("Pseudo invalide.")
            peer = _Peer(uuid.uuid4().hex, name.strip(), reader, writer)
            self._peers[peer.player_id] = peer
            self._connections_total += 1
            await self._send(peer, {
                "type": "WELCOME",
                "player_id": peer.player_id,
                "players": self.players,
                "room_name": self.room_name,
            })
            await self._send(peer, {"type": "LEVEL", "level": self.level})
            audio_response = await asyncio.wait_for(
                read_message(reader), timeout=10
            )
            if audio_response.get("audio_hash") != self.level["audio_hash"]:
                raise ValueError("Hash audio annonce invalide.")
            if audio_response.get("type") == "AUDIO_REQUEST":
                await self._send_audio(peer)
            elif audio_response.get("type") != "AUDIO_CACHED":
                raise ValueError("Reponse de cache audio inattendue.")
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
                if (
                    self._game_started
                    and peer.player_id in self._participants
                    and peer.player_id not in self._finished_scores
                ):
                    self._record_finished_score(peer)
                    await self._broadcast({
                        "type": "FINISH",
                        "player_id": peer.player_id,
                        "name": peer.name,
                        **self._finished_scores[peer.player_id],
                        "disconnected": True,
                    })
                writer.close()
                await writer.wait_closed()
                await self._broadcast_players()
                await self.events.put({
                    "type": "PLAYER_LEFT", "player_id": peer.player_id,
                    "name": peer.name,
                })
                await self._publish_results_if_finished()
            elif peer is None:
                writer.close()
                await writer.wait_closed()

    async def _handle_message(self, peer: _Peer, message: dict[str, Any]) -> None:
        kind = message["type"]
        if kind == "READY":
            if self._game_started:
                raise ValueError("La partie a deja commence.")
            if not peer.ready:
                peer.ready = True
                await self.events.put({
                    "type": "PLAYER_READY", "player": self._public_player(peer)
                })
            await self._broadcast_players()
            await self._maybe_start_game()
        elif kind == "SCORE":
            if not self._game_started or peer.finished:
                raise ValueError("Le joueur ne peut pas envoyer de score maintenant.")
            peer.score = _validate_score(
                message.get("score"), message.get("accuracy"), message.get("max_combo")
            )
            self._score_updates_total += 1
            self._scores_by_player[peer.player_id] = peer.score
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
            self._scores_by_player[peer.player_id] = peer.score
            peer.finished = True
            self._finished_players_total += 1
            self._finished_scores[peer.player_id] = {
                "player_id": peer.player_id,
                "name": peer.name,
                **peer.score,
            }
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
        if (
            self._results_sent
            or not self._game_started
            or not self._participants
            or not all(
                player_id in self._finished_scores
                for player_id in self._participants
            )
        ):
            return
        scores = list(self._finished_scores.values())
        scores.sort(key=lambda result: (
            -int(result["score"]), -float(result["accuracy"]), -int(result["max_combo"])
        ))
        results = {"type": "RESULTS", "scores": scores}
        self._results_sent = True
        await self._broadcast(results)
        await self.events.put(results)

    async def _maybe_start_game(self) -> None:
        if (
            not self._game_started
            and len(self._peers) >= self.min_players
            and all(peer.ready for peer in self._peers.values())
        ):
            await self.start_game()

    def _record_finished_score(self, peer: _Peer) -> None:
        score = peer.score or {
            "score": 0, "accuracy": 0.0, "max_combo": 0
        }
        self._scores_by_player[peer.player_id] = score
        self._finished_players_total += 1
        self._finished_scores[peer.player_id] = {
            "player_id": peer.player_id,
            "name": peer.name,
            **score,
        }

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