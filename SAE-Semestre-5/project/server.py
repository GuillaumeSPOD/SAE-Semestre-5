"""Run the dedicated TCP game server."""

import asyncio
import logging
import os
import signal
from contextlib import closing
from pathlib import Path

from config import GENERATOR_VERSION, SONGS_DIR, TCP_PORT
from data import db, repo
from network.host import GameRoomManager
from utils.validation import normalize_level_columns

_METRIC_DESCRIPTIONS = {
    "beatforge_server_up": (
        "BeatForge server process is running.", "gauge", "1"
    ),
    "beatforge_players_connected": (
        "Number of players currently connected.", "gauge", "players_connected"
    ),
    "beatforge_players_ready": (
        "Number of connected players ready to start.", "gauge", "players_ready"
    ),
    "beatforge_game_started": (
        "Number of game rooms currently in progress.", "gauge", "game_started"
    ),
    "beatforge_games_started_total": (
        "Number of games started by this server process.", "counter",
        "games_started_total"
    ),
    "beatforge_connections_total": (
        "Number of accepted player connections.", "counter", "connections_total"
    ),
    "beatforge_score_updates_total": (
        "Number of live score updates received.", "counter",
        "score_updates_total"
    ),
    "beatforge_players_finished_total": (
        "Number of players who finished or disconnected during the game.",
        "counter", "players_finished_total"
    ),
    "beatforge_scored_players": (
        "Number of players with at least one reported score.", "gauge",
        "scored_players"
    ),
    "beatforge_score_average": (
        "Average latest score across players with reported scores.", "gauge",
        "score_average"
    ),
    "beatforge_score_max": (
        "Highest latest score among players.", "gauge", "score_max"
    ),
    "beatforge_accuracy_average": (
        "Average latest player accuracy as a ratio between zero and one.",
        "gauge", "accuracy_average"
    ),
    "beatforge_max_combo": (
        "Highest latest max-combo value among players.", "gauge", "max_combo"
    ),
}

_ROOM_METRIC_DESCRIPTIONS = {
    "beatforge_room_players_connected": (
        "Number of players currently connected in this room.",
        "gauge",
        "players_connected",
    ),
    "beatforge_room_players_ready": (
        "Number of players ready in this room.",
        "gauge",
        "players_ready",
    ),
    "beatforge_room_game_started": (
        "Whether a game is currently started in this room.",
        "gauge",
        "game_started",
    ),
    "beatforge_room_games_started_total": (
        "Number of games started in this room.",
        "counter",
        "games_started_total",
    ),
    "beatforge_room_score_updates_total": (
        "Number of live score updates received in this room.",
        "counter",
        "score_updates_total",
    ),
    "beatforge_room_scored_players": (
        "Number of players with a score in this room.",
        "gauge",
        "scored_players",
    ),
    "beatforge_room_score_average": (
        "Average latest score in this room.",
        "gauge",
        "score_average",
    ),
    "beatforge_room_score_max": (
        "Highest latest score in this room.",
        "gauge",
        "score_max",
    ),
    "beatforge_room_accuracy_average": (
        "Average latest accuracy in this room.",
        "gauge",
        "accuracy_average",
    ),
    "beatforge_room_max_combo": (
        "Highest latest combo in this room.",
        "gauge",
        "max_combo",
    ),
}


def _integer_setting(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(f"{name} doit etre un entier.") from error


def _optional_integer_setting(name: str) -> int | None:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return None
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(f"{name} doit etre un entier.") from error


def load_game_from_library(
    connection,
    songs_dir: Path,
    *,
    level_id: int | None = None,
    song_id: int | None = None,
    difficulty: int | None = None,
) -> tuple[dict, Path]:
    if level_id is not None and (song_id is not None or difficulty is not None):
        raise ValueError(
            "GAME_LEVEL_ID ne peut pas etre combine avec "
            "GAME_SONG_ID ou GAME_DIFFICULTY."
        )

    if level_id is not None:
        level = repo.get_level(connection, level_id)
        if level is None:
            raise ValueError(f"Niveau introuvable dans la bibliotheque: {level_id}.")
    else:
        level = None
        for song in repo.list_songs(connection):
            if song_id is not None and song["id"] != song_id:
                continue
            available_levels = sorted(
                repo.list_levels(connection, song["id"]),
                key=lambda available: (
                    available["difficulty"],
                    available["generator_version"] != GENERATOR_VERSION,
                    -available["generator_version"],
                ),
            )
            for available_level in available_levels:
                if (
                    difficulty is not None
                    and available_level["difficulty"] != difficulty
                ):
                    continue
                level = repo.get_level(connection, available_level["id"])
                break
            if level is not None:
                break

        if level is None:
            if song_id is not None:
                raise ValueError(
                    f"Aucun niveau genere pour la musique {song_id}"
                    + (
                        f" en difficulte {difficulty}."
                        if difficulty is not None else "."
                    )
                )
            if difficulty is not None:
                raise ValueError(
                    f"Aucun niveau genere en difficulte {difficulty}."
                )
            raise ValueError(
                "La bibliotheque ne contient aucun niveau genere. "
                "Importe une musique et genere son niveau avant de lancer le serveur."
            )

    song = repo.get_song_by_hash(connection, level["audio_hash"])
    if song is None:
        raise ValueError("La musique associee au niveau est introuvable.")

    audio_path = songs_dir / song["filename"]
    if audio_path.suffix.lower() != ".wav" or not audio_path.is_file():
        raise FileNotFoundError(
            f"Fichier WAV associe au niveau introuvable: {audio_path}"
        )
    network_level = normalize_level_columns(level)
    return {
        field: network_level[field]
        for field in (
            "version",
            "generator_version",
            "audio_hash",
            "title",
            "duration_ms",
            "preview_ms",
            "bpm",
            "difficulty",
            "notes",
        )
    }, audio_path


def load_available_games(
    connection,
    songs_dir: Path,
    *,
    difficulty: int | None = None,
) -> tuple[dict[int, tuple[dict, Path]], list[dict]]:
    games = {}
    catalog = []
    for song in repo.list_songs(connection):
        levels = repo.list_levels(connection, song["id"])
        if difficulty is not None and not any(
            level["difficulty"] == difficulty for level in levels
        ):
            continue
        if not levels:
            continue
        audio_path = songs_dir / song["filename"]
        if audio_path.suffix.lower() != ".wav" or not audio_path.is_file():
            continue
        level, audio_path = load_game_from_library(
            connection,
            songs_dir,
            song_id=song["id"],
            difficulty=difficulty,
        )
        games[song["id"]] = (level, audio_path)
        catalog.append({
            "song_id": song["id"],
            "title": song["title"],
            "difficulty": level["difficulty"],
        })
    return games, catalog


def render_prometheus_metrics(game_host: GameRoomManager) -> bytes:
    snapshot = game_host.metrics_snapshot()
    lines = []
    for metric, (description, metric_type, snapshot_key) in (
        _METRIC_DESCRIPTIONS.items()
    ):
        lines.extend((
            f"# HELP {metric} {description}",
            f"# TYPE {metric} {metric_type}",
            f"{metric} {snapshot.get(snapshot_key, 1)}",
        ))

    rooms = getattr(game_host, "_rooms", None)
    if rooms is None:
        rooms = [game_host]
    for room in rooms:
        room_id = getattr(room, "room_id", "room-1")
        room_name = getattr(room, "room_name", "BeatForge")
        room_snapshot = room.metrics_snapshot()
        for metric, (description, metric_type, snapshot_key) in (
            _ROOM_METRIC_DESCRIPTIONS.items()
        ):
            lines.extend((
                f"# HELP {metric} {description}",
                f"# TYPE {metric} {metric_type}",
                (
                    f'{metric}{{room_id="{_prometheus_label(room_id)}",'
                    f'room_name="{_prometheus_label(room_name)}"}} '
                    f"{room_snapshot.get(snapshot_key, 1)}"
                ),
            ))
    return ("\n".join(lines) + "\n").encode("utf-8")


def _prometheus_label(value: object) -> str:
    text = str(value)
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


async def _handle_metrics_connection(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    game_host: GameRoomManager,
) -> None:
    status = "200 OK"
    body = b"ok\n"
    content_type = "text/plain; charset=utf-8"
    try:
        request_line = await asyncio.wait_for(reader.readline(), timeout=5)
        if len(request_line) > 4096:
            raise ValueError("HTTP request line too long")
        parts = request_line.decode("ascii").strip().split()
        if len(parts) != 3 or not parts[2].startswith("HTTP/1."):
            status = "400 Bad Request"
            body = b"Bad Request\n"
        elif parts[0] != "GET":
            status = "405 Method Not Allowed"
            body = b"Method Not Allowed\n"
        elif parts[1] == "/metrics":
            body = render_prometheus_metrics(game_host)
            content_type = "text/plain; version=0.0.4; charset=utf-8"
        elif parts[1] != "/health":
            status = "404 Not Found"
            body = b"Not Found\n"

        response = (
            f"HTTP/1.1 {status}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Connection: close\r\n"
            "X-Content-Type-Options: nosniff\r\n\r\n"
        ).encode("ascii") + body
        writer.write(response)
        await writer.drain()
    except (asyncio.TimeoutError, UnicodeDecodeError, ValueError):
        writer.write(
            b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n"
            b"Content-Length: 12\r\n\r\nBad Request\n"
        )
        await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()


async def run_server() -> None:
    with closing(db.connect()) as connection:
        selected_level_id = _optional_integer_setting("GAME_LEVEL_ID")
        selected_song_id = _optional_integer_setting("GAME_SONG_ID")
        selected_difficulty = _optional_integer_setting("GAME_DIFFICULTY")
        level, audio_path = load_game_from_library(
            connection,
            SONGS_DIR,
            level_id=selected_level_id,
            song_id=selected_song_id,
            difficulty=selected_difficulty,
        )
        available_games, music_catalog = load_available_games(
            connection,
            SONGS_DIR,
            difficulty=selected_difficulty,
        )

    game_host = GameRoomManager(
        level,
        host=os.environ.get("GAME_HOST", "0.0.0.0"),
        port=_integer_setting("GAME_PORT", TCP_PORT),
        room_name=os.environ.get("GAME_ROOM_NAME", "BeatForge"),
        audio_path=audio_path,
        min_players=_integer_setting("GAME_MIN_PLAYERS", 2),
        max_players=_integer_setting("GAME_MAX_PLAYERS", 8),
        available_games=available_games,
        music_catalog=music_catalog,
    )
    logging.info(
        "Niveau charge: %s (difficulte %s), musique: %s",
        level["title"],
        level["difficulty"],
        audio_path.name,
    )
    await game_host.start()
    metrics_host = os.environ.get("GAME_METRICS_HOST", "0.0.0.0")
    metrics_port = _integer_setting("GAME_METRICS_PORT", 8000)
    metrics_server = await asyncio.start_server(
        lambda reader, writer: _handle_metrics_connection(
            reader, writer, game_host
        ),
        metrics_host,
        metrics_port,
    )
    logging.info(
        "Serveur %s en ecoute sur %s:%s (joueurs: %s-%s)",
        game_host.room_name,
        game_host.host,
        game_host.port,
        game_host.min_players,
        game_host.max_players,
    )
    logging.info(
        "Metriques Prometheus disponibles sur %s:%s/metrics",
        metrics_host,
        metrics_port,
    )

    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(stop_signal, stopped.set)
        except NotImplementedError:
            pass

    try:
        await stopped.wait()
    finally:
        metrics_server.close()
        await metrics_server.wait_closed()
        await game_host.close()
        logging.info("Serveur de jeu arrete.")


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(run_server())


if __name__ == "__main__":
    main()
