
"""Authoritative TCP game host: distributes levels and relays live player scores."""

import asyncio
import base64
import binascii
import hashlib
import logging
import math
import os
import secrets
import tempfile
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
    """Host a game; events contains player and score updates for the UI."""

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
        room_id: str = "room-1",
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
            raise FileNotFoundError(
                f"Fichier audio introuvable: {self.audio_path}"
            )

        audio_size = self.audio_path.stat().st_size

        if not 0 < audio_size <= MAX_AUDIO_SIZE_BYTES:
            raise ValueError("Taille de fichier audio invalide ou trop importante.")

        if _sha256_file(self.audio_path) != level["audio_hash"]:
            raise ValueError(
                "Le hash du fichier audio ne correspond pas au niveau."
            )

        self.level = level
        self.host = host
        self.port = port
        self.room_name = room_name
        self.room_id = room_id
        self.min_players = min_players
        self.max_players = max_players

        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._server: asyncio.Server | None = None
        self._peers: dict[str, _Peer] = {}
        self._participants: dict[str, str] = {}
        self._finished_scores: dict[str, dict[str, Any]] = {}
        self._results_sent = False
        self._game_started = False

        self._games_started_total = 0
        self._connections_total = 0
        self._score_updates_total = 0
        self._finished_players_total = 0
        self._scores_by_player: dict[
            str, dict[str, int | float]
        ] = {}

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
            "players_ready": sum(
                peer.ready for peer in self._peers.values()
            ),
            "game_started": int(self._game_started),
            "games_started_total": self._games_started_total,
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
        self._games_started_total += 1

        self._participants = {
            peer.player_id: peer.name
            for peer in self._peers.values()
        }

        message = {"type": "START", "start_in": 2.0}

        await self._broadcast(message)
        await self.events.put(message)

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        hello: dict[str, Any] | None = None,
    ) -> None:
        peer: _Peer | None = None

        try:
            if hello is None:
                hello = await asyncio.wait_for(
                    read_message(reader), timeout=10
                )

            if hello["type"] != "HELLO":
                raise ValueError("Le premier message doit etre HELLO.")

            if self._game_started:
                raise ValueError("La partie a deja commence.")

            if len(self._peers) >= self.max_players:
                raise ValueError("La partie est complete.")

            name = hello.get("name")

            if (
                not isinstance(name, str)
                or not name.strip()
                or len(name) > 24
            ):
                raise ValueError("Pseudo invalide.")

            peer = _Peer(
                uuid.uuid4().hex,
                name.strip(),
                reader,
                writer,
            )

            self._peers[peer.player_id] = peer
            self._connections_total += 1

            await self._send(peer, {
                "type": "WELCOME",
                "player_id": peer.player_id,
                "players": self.players,
                "room_name": self.room_name,
                "room_id": self.room_id,
                "room_code": self.room_id,
            })

            await self._send(peer, {
                "type": "LEVEL",
                "level": self.level,
            })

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

            await self.events.put({
                "type": "PLAYER_JOINED",
                "player": self._public_player(peer),
            })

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
                await self._send_raw(
                    writer,
                    {"type": "ERROR", "message": str(error)},
                )
            except (ConnectionError, asyncio.IncompleteReadError):
                pass

        finally:
            if peer is not None and self._peers.pop(
                peer.player_id, None
            ) is not None:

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
                    "type": "PLAYER_LEFT",
                    "player_id": peer.player_id,
                    "name": peer.name,
                })

                await self._publish_results_if_finished()
                self._reset_room_if_empty()

            elif peer is None:
                writer.close()
                await writer.wait_closed()

    def _reset_room_if_empty(self) -> None:
        if (
            not self._game_started
            or self._peers
            or not self._results_sent
        ):
            return

        self._participants.clear()
        self._finished_scores.clear()
        self._scores_by_player.clear()
        self._results_sent = False
        self._game_started = False

    async def _handle_message(
        self,
        peer: _Peer,
        message: dict[str, Any],
    ) -> None:
        kind = message["type"]

        if kind == "READY":
            if self._game_started:
                raise ValueError("La partie a deja commence.")

            if not peer.ready:
                peer.ready = True

                await self.events.put({
                    "type": "PLAYER_READY",
                    "player": self._public_player(peer),
                })

            await self._broadcast_players()
            await self._maybe_start_game()

        elif kind == "SCORE":
            if not self._game_started or peer.finished:
                raise ValueError(
                    "Le joueur ne peut pas envoyer de score maintenant."
                )

            peer.score = _validate_score(
                message.get("score"),
                message.get("accuracy"),
                message.get("max_combo"),
            )

            self._score_updates_total += 1
            self._scores_by_player[peer.player_id] = peer.score

            forwarded = {
                "type": "SCORE",
                "player_id": peer.player_id,
                "name": peer.name,
                **peer.score,
            }

            await self._broadcast(forwarded)
            await self.events.put(forwarded)

        elif kind == "FINISH":
            if not self._game_started or peer.finished:
                raise ValueError(
                    "La partie du joueur est deja terminee ou non demarree."
                )

            peer.score = _validate_score(
                message.get("score"),
                message.get("accuracy"),
                message.get("max_combo"),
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
                "type": "FINISH",
                "player_id": peer.player_id,
                "name": peer.name,
                **peer.score,
            }

            await self._broadcast(finished)
            await self.events.put(finished)
            await self._publish_results_if_finished()

        elif kind == "LEAVE":
            return

        else:
            raise ValueError(
                f"Message inattendu du client: {kind}."
            )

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
            -int(result["score"]),
            -float(result["accuracy"]),
            -int(result["max_combo"]),
        ))

        results = {
            "type": "RESULTS",
            "scores": scores,
        }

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
            "score": 0,
            "accuracy": 0.0,
            "max_combo": 0,
        }

        self._scores_by_player[peer.player_id] = score
        self._finished_players_total += 1

        self._finished_scores[peer.player_id] = {
            "player_id": peer.player_id,
            "name": peer.name,
            **score,
        }

    async def _broadcast_players(self) -> None:
        await self._broadcast({
            "type": "PLAYERS",
            "players": self.players,
        })

    async def _broadcast(self, message: dict[str, Any]) -> None:
        peers = list(self._peers.values())

        results = await asyncio.gather(
            *(self._send(peer, message) for peer in peers),
            return_exceptions=True,
        )

        for peer, result in zip(peers, results):
            if isinstance(result, Exception):
                logger.info(
                    "Envoi impossible au joueur %s: %s",
                    peer.name,
                    result,
                )

    async def _send(
        self,
        peer: _Peer,
        message: dict[str, Any],
    ) -> None:
        async with peer.send_lock:
            peer.writer.write(encode_message(message))
            await peer.writer.drain()

    async def _send_audio(self, peer: _Peer) -> None:
        size = self.audio_path.stat().st_size

        if not 0 < size <= MAX_AUDIO_SIZE_BYTES:
            raise ValueError(
                "Taille de fichier audio invalide ou trop importante."
            )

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

        if (
            digest.hexdigest() != self.level["audio_hash"]
            or sent != size
        ):
            raise ValueError(
                "Le fichier audio a change pendant son transfert."
            )

        await self._send(peer, {"type": "AUDIO_END"})

    @staticmethod
    async def _send_raw(
        writer: asyncio.StreamWriter,
        message: dict[str, Any],
    ) -> None:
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


class GameRoomManager:
    """Route clients into independent lobbies."""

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
        available_games: dict[
            int, tuple[dict[str, Any], str | Path]
        ] | None = None,
        music_catalog: list[dict[str, Any]] | None = None,
    ) -> None:
        self.level = level
        self.host = host
        self.port = port
        self.room_name = room_name
        self.audio_path = Path(audio_path)
        self.min_players = min_players
        self.max_players = max_players

        self._custom_audio_dir = tempfile.TemporaryDirectory(
            prefix="beatforge-custom-"
        )

        self._custom_room_audio_dirs: dict[
            str, tempfile.TemporaryDirectory
        ] = {}

        self._room_pending_connections: dict[str, int] = {}

        self.available_games = available_games or {}

        self.music_catalog = (
            list(music_catalog)
            if music_catalog is not None
            else [
                {
                    "song_id": song_id,
                    "title": game_level["title"],
                    "difficulty": game_level["difficulty"],
                }
                for song_id, (game_level, _) in self.available_games.items()
            ]
        )

        if not self.music_catalog and not self.available_games:
            self.music_catalog = [{
                "song_id": None,
                "title": level["title"],
                "difficulty": level["difficulty"],
            }]

        self._server: asyncio.Server | None = None
        self._rooms: list[GameHost] = []
        self._rooms_lock = asyncio.Lock()

    def _new_room(
        self,
        song_id: int | None = None,
        custom_game: tuple[dict[str, Any], Path] | None = None,
    ) -> GameHost:
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

        room_code = "".join(
            secrets.choice(alphabet) for _ in range(6)
        )

        while any(
            room.room_id == room_code for room in self._rooms
        ):
            room_code = "".join(
                secrets.choice(alphabet) for _ in range(6)
            )

        level, audio_path = self.level, self.audio_path

        if custom_game is not None:
            if song_id is not None:
                raise ValueError(
                    "Choisissez une seule source de musique."
                )

            level, audio_path = custom_game

        elif song_id is not None:
            selected_game = self.available_games.get(song_id)

            if selected_game is None:
                raise ValueError(
                    "Cette musique n'est plus disponible sur le serveur."
                )

            level, audio_path = selected_game

        room = GameHost(
            level,
            host=self.host,
            port=self.port,
            room_name=self.room_name,
            audio_path=audio_path,
            min_players=self.min_players,
            max_players=self.max_players,
            room_id=room_code,
        )

        self._rooms.append(room)
        return room

    async def start(self) -> None:
        if self._server is not None:
            raise RuntimeError("Le serveur est deja demarre.")

        self._server = await asyncio.start_server(
            self._handle_connection,
            self.host,
            self.port,
        )

        self.port = int(
            self._server.sockets[0].getsockname()[1]
        )

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

        await asyncio.gather(
            *(room.close() for room in self._rooms),
            return_exceptions=True,
        )

        self._rooms.clear()

        for directory in self._custom_room_audio_dirs.values():
            directory.cleanup()

        self._custom_room_audio_dirs.clear()
        self._room_pending_connections.clear()
        self._custom_audio_dir.cleanup()

    def metrics_snapshot(self) -> dict[str, int | float]:
        snapshots = [
            room.metrics_snapshot()
            for room in self._rooms
        ]

        scored_players = sum(
            int(item["scored_players"])
            for item in snapshots
        )

        weighted_score = sum(
            float(item["score_average"])
            * int(item["scored_players"])
            for item in snapshots
        )

        weighted_accuracy = sum(
            float(item["accuracy_average"])
            * int(item["scored_players"])
            for item in snapshots
        )

        return {
            "players_connected": sum(
                int(item["players_connected"])
                for item in snapshots
            ),
            "players_ready": sum(
                int(item["players_ready"])
                for item in snapshots
            ),
            "game_started": sum(
                int(item["game_started"])
                for item in snapshots
            ),
            "games_started_total": sum(
                int(item["games_started_total"])
                for item in snapshots
            ),
            "connections_total": sum(
                int(item["connections_total"])
                for item in snapshots
            ),
            "score_updates_total": sum(
                int(item["score_updates_total"])
                for item in snapshots
            ),
            "players_finished_total": sum(
                int(item["players_finished_total"])
                for item in snapshots
            ),
            "scored_players": scored_players,
            "score_average": (
                weighted_score / scored_players
                if scored_players else 0.0
            ),
            "score_max": max(
                (
                    int(item["score_max"])
                    for item in snapshots
                ),
                default=0,
            ),
            "accuracy_average": (
                weighted_accuracy / scored_players
                if scored_players else 0.0
            ),
            "max_combo": max(
                (
                    int(item["max_combo"])
                    for item in snapshots
                ),
                default=0,
            ),
        }

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        room: GameHost | None = None
        custom_audio_dir: tempfile.TemporaryDirectory | None = None
        room_reserved = False

        try:
            request = await asyncio.wait_for(
                read_message(reader),
                timeout=10,
            )

            if request.get("type") == "LIST_ROOMS":
                async with self._rooms_lock:
                    rooms = self._list_joinable_rooms()

                await GameHost._send_raw(
                    writer,
                    {"type": "ROOMS", "rooms": rooms},
                )

                writer.close()
                await writer.wait_closed()
                return

            if request.get("type") == "LIST_MUSIC":
                await GameHost._send_raw(
                    writer,
                    {
                        "type": "MUSIC",
                        "songs": self.music_catalog,
                    },
                )

                writer.close()
                await writer.wait_closed()
                return

            request_type = request.get("type")

            if request_type not in {
                "HELLO",
                "CREATE_ROOM",
                "CREATE_ROOM_CUSTOM",
                "JOIN_ROOM",
            }:
                raise ValueError(
                    "Type de connexion inconnu. "
                    "Mettez a jour le serveur BeatForge."
                )

            player_name = request.get("name")

            if (
                not isinstance(player_name, str)
                or not player_name.strip()
                or len(player_name) > 24
            ):
                raise ValueError("Pseudo invalide.")

            custom_game = None

            if request_type == "CREATE_ROOM_CUSTOM":
                level = request.get("level")
                validate_level(level)

                custom_audio_dir = tempfile.TemporaryDirectory(
                    prefix="room-",
                    dir=self._custom_audio_dir.name,
                )

                audio_path = await _receive_custom_audio(
                    reader,
                    Path(custom_audio_dir.name),
                    level["audio_hash"],
                )

                custom_game = (level, audio_path)

            async with self._rooms_lock:

                if request_type == "CREATE_ROOM":
                    song_id = request.get("song_id")

                    if song_id is not None and (
                        isinstance(song_id, bool)
                        or not isinstance(song_id, int)
                    ):
                        raise ValueError(
                            "Identifiant de musique invalide."
                        )

                    room = self._new_room(song_id)

                    hello = {
                        "type": "HELLO",
                        "name": player_name,
                    }

                elif request_type == "CREATE_ROOM_CUSTOM":
                    if custom_audio_dir is None:
                        raise RuntimeError(
                            "Repertoire audio temporaire introuvable."
                        )

                    room = self._new_room(
                        custom_game=custom_game
                    )

                    self._custom_room_audio_dirs[
                        room.room_id
                    ] = custom_audio_dir

                    custom_audio_dir = None

                    hello = {
                        "type": "HELLO",
                        "name": player_name,
                    }

                elif request_type == "JOIN_ROOM":
                    room_code = request.get("room_code")

                    if (
                        not isinstance(room_code, str)
                        or not room_code.strip()
                    ):
                        raise ValueError(
                            "Saisissez le code du salon."
                        )

                    requested_room_id = room_code.strip().upper()

                    room = next(
                        (
                            candidate
                            for candidate in self._rooms
                            if (
                                candidate.room_id == requested_room_id
                                and not candidate._game_started
                                and len(candidate._peers)
                                + self._room_pending_connections.get(
                                    candidate.room_id, 0
                                ) < candidate.max_players
                            )
                        ),
                        None,
                    )

                    hello = {
                        "type": "HELLO",
                        "name": player_name,
                    }

                else:
                    requested_room_id = request.get("room_id")

                    if requested_room_id is None:
                        room = next(
                            (
                                candidate
                                for candidate in self._rooms
                                if (
                                    not candidate._game_started
                                    and len(candidate._peers)
                                    + self._room_pending_connections.get(
                                        candidate.room_id, 0
                                    ) < candidate.max_players
                                )
                            ),
                            None,
                        )

                    else:
                        room = next(
                            (
                                candidate
                                for candidate in self._rooms
                                if (
                                    candidate.room_id == requested_room_id
                                    and not candidate._game_started
                                    and len(candidate._peers)
                                    + self._room_pending_connections.get(
                                        candidate.room_id, 0
                                    ) < candidate.max_players
                                )
                            ),
                            None,
                        )

                    if room is None and requested_room_id is None:
                        room = self._new_room()

                    hello = request

                if room is not None:
                    self._room_pending_connections[room.room_id] = (
                        self._room_pending_connections.get(
                            room.room_id, 0
                        ) + 1
                    )

                    room_reserved = True

            if room is None:
                await GameHost._send_raw(
                    writer,
                    {
                        "type": "ERROR",
                        "message": (
                            "Ce salon n'existe plus, est complet "
                            "ou la partie a commence."
                        ),
                    },
                )

                writer.close()
                await writer.wait_closed()
                return

            await room._handle_connection(
                reader,
                writer,
                hello,
            )

        except (asyncio.IncompleteReadError, ConnectionError):
            writer.close()

            try:
                await writer.wait_closed()
            except ConnectionError:
                pass

        except ValueError as error:
            try:
                await GameHost._send_raw(
                    writer,
                    {
                        "type": "ERROR",
                        "message": str(error),
                    },
                )
            except (ConnectionError, asyncio.IncompleteReadError):
                pass

            writer.close()
            await writer.wait_closed()

        except asyncio.TimeoutError:
            try:
                await GameHost._send_raw(
                    writer,
                    {
                        "type": "ERROR",
                        "message": "Connexion expiree.",
                    },
                )
            except (ConnectionError, asyncio.IncompleteReadError):
                pass

            writer.close()
            await writer.wait_closed()

        finally:
            if custom_audio_dir is not None:
                custom_audio_dir.cleanup()

            # NETTOYAGE AUTOMATIQUE DES SALONS VIDES
            if room_reserved and room is not None:
                audio_dir_to_cleanup = None

                async with self._rooms_lock:
                    pending = (
                        self._room_pending_connections.get(
                            room.room_id, 0
                        ) - 1
                    )

                    if pending > 0:
                        self._room_pending_connections[
                            room.room_id
                        ] = pending

                    else:
                        self._room_pending_connections.pop(
                            room.room_id,
                            None,
                        )

                        # Plus aucun joueur ni connexion en attente :
                        # le salon peut être supprimé.
                        if not room._peers:
                            if room in self._rooms:
                                self._rooms.remove(room)

                                logger.info(
                                    "Salon vide supprime : %s",
                                    room.room_id,
                                )

                            # Nettoyer les fichiers audio personnalisés.
                            audio_dir_to_cleanup = (
                                self._custom_room_audio_dirs.pop(
                                    room.room_id,
                                    None,
                                )
                            )

                if audio_dir_to_cleanup is not None:
                    audio_dir_to_cleanup.cleanup()

    def _list_joinable_rooms(self) -> list[dict[str, Any]]:
        rooms = [
            {
                "name": room.room_name,
                "players": [
                    player["name"] for player in room.players
                ],
                "player_count": len(room._peers),
                "max_players": room.max_players,
            }
            for room in self._rooms
            if (
                not room._game_started
                and (
                    len(room._peers)
                    + self._room_pending_connections.get(
                        room.room_id, 0
                    )
                ) < room.max_players
            )
        ]

        return rooms


async def _receive_custom_audio(
    reader: asyncio.StreamReader,
    audio_dir: Path,
    expected_hash: str,
) -> Path:
    begin = await asyncio.wait_for(
        read_message(reader),
        timeout=30,
    )

    size = begin.get("size")

    if (
        begin.get("type") != "CUSTOM_AUDIO_BEGIN"
        or begin.get("audio_hash") != expected_hash
        or begin.get("extension") != ".wav"
        or isinstance(size, bool)
        or not isinstance(size, int)
        or not 0 < size <= MAX_AUDIO_SIZE_BYTES
    ):
        raise ValueError(
            "Informations du WAV personnalise invalides."
        )

    destination = audio_dir / f"{expected_hash}.wav"

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".upload-",
        suffix=".part",
        dir=audio_dir,
    )

    temporary_path = Path(temporary_name)
    digest = hashlib.sha256()
    received = 0

    try:
        with os.fdopen(descriptor, "wb") as audio_file:
            while True:
                message = await asyncio.wait_for(
                    read_message(reader),
                    timeout=30,
                )

                if message.get("type") == "CUSTOM_AUDIO_END":
                    break

                if message.get("type") != "CUSTOM_AUDIO_CHUNK":
                    raise ValueError(
                        "Bloc WAV personnalise inattendu."
                    )

                offset = message.get("offset")
                encoded = message.get("data")

                if (
                    isinstance(offset, bool)
                    or offset != received
                    or not isinstance(encoded, str)
                ):
                    raise ValueError(
                        "Ordre des blocs WAV invalide."
                    )

                try:
                    chunk = base64.b64decode(
                        encoded,
                        validate=True,
                    )
                except (ValueError, binascii.Error) as error:
                    raise ValueError(
                        "Bloc WAV personnalise invalide."
                    ) from error

                if (
                    not chunk
                    or len(chunk) > NETWORK_AUDIO_CHUNK_SIZE
                    or received + len(chunk) > size
                ):
                    raise ValueError(
                        "Taille de bloc WAV invalide."
                    )

                audio_file.write(chunk)
                digest.update(chunk)
                received += len(chunk)

        if (
            received != size
            or digest.hexdigest() != expected_hash
        ):
            raise ValueError(
                "Le WAV recu ne correspond pas au niveau."
            )

        os.replace(temporary_path, destination)
        return destination

    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def _validate_score(
    score: Any,
    accuracy: Any,
    max_combo: Any,
) -> dict[str, int | float]:
    if (
        isinstance(score, bool)
        or not isinstance(score, int)
        or score < 0
    ):
        raise ValueError("Score invalide.")

    if (
        isinstance(accuracy, bool)
        or not isinstance(accuracy, (int, float))
        or not math.isfinite(accuracy)
        or not 0 <= accuracy <= 1
    ):
        raise ValueError("Precision invalide.")

    if (
        isinstance(max_combo, bool)
        or not isinstance(max_combo, int)
        or max_combo < 0
    ):
        raise ValueError("Combo invalide.")

    return {
        "score": score,
        "accuracy": float(accuracy),
        "max_combo": max_combo,
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as audio_file:
        while chunk := audio_file.read(NETWORK_AUDIO_CHUNK_SIZE):
            digest.update(chunk)

    return digest.hexdigest()
