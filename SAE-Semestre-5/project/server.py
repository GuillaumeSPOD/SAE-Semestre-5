"""Headless single-room multiplayer server entry point."""

import asyncio
import json
import logging
import os
import signal
from pathlib import Path

from config import DB_PATH, SONGS_DIR, TCP_PORT
from data import repo
from data.db import connect
from network.host import GameHost
from utils.validation import validate_level

logger = logging.getLogger("beatforge.server")


def _metrics_payload(host: GameHost, totals: dict[str, int]) -> bytes:
    connected_players = sum(
        player["player_id"] != "host" for player in host.players
    )
    payload = (
        "# HELP beatforge_connected_players Players currently connected.\n"
        "# TYPE beatforge_connected_players gauge\n"
        f"beatforge_connected_players {connected_players}\n"
        "# HELP beatforge_game_started Whether the current game has started.\n"
        "# TYPE beatforge_game_started gauge\n"
        f"beatforge_game_started {int(host.game_started)}\n"
        "# HELP beatforge_score_updates_total Live score updates received.\n"
        "# TYPE beatforge_score_updates_total counter\n"
        f"beatforge_score_updates_total {totals['score_updates']}\n"
        "# HELP beatforge_games_completed_total Completed games.\n"
        "# TYPE beatforge_games_completed_total counter\n"
        f"beatforge_games_completed_total {totals['games_completed']}\n"
    )
    return payload.encode("utf-8")


async def _handle_metrics(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    host: GameHost,
    totals: dict[str, int],
) -> None:
    try:
        request_line = await asyncio.wait_for(reader.readline(), timeout=5)
    except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError):
        writer.close()
        await writer.wait_closed()
        return

    path = request_line.split(b" ")[1] if len(request_line.split(b" ")) > 1 else b""
    if path == b"/metrics":
        status = "200 OK"
        body = _metrics_payload(host, totals)
        content_type = "text/plain; version=0.0.4; charset=utf-8"
    else:
        status = "404 Not Found"
        body = b"Not found\n"
        content_type = "text/plain; charset=utf-8"

    response = (
        f"HTTP/1.1 {status}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii") + body
    try:
        writer.write(response)
        await writer.drain()
    except ConnectionError:
        pass
    finally:
        writer.close()
        await writer.wait_closed()


def _positive_int(name: str, default: int | None = None) -> int:
    value = os.environ.get(name)
    if value is None and default is not None:
        value = str(default)
    if value is None:
        raise ValueError(f"Definissez {name} avec un entier positif.")
    try:
        parsed = int(value)
    except ValueError as error:
        raise ValueError(f"{name} doit etre un entier positif.") from error
    if parsed < 1:
        raise ValueError(f"{name} doit etre un entier positif.")
    return parsed


def _load_game() -> tuple[dict, Path]:
    level_file = os.environ.get("GAME_LEVEL_FILE")
    audio_file = os.environ.get("GAME_AUDIO_FILE")
    if level_file:
        level_path = Path(level_file)
        level = json.loads(level_path.read_text(encoding="utf-8"))
        validate_level(level)
        if not audio_file:
            raise ValueError("Definissez GAME_AUDIO_FILE pour le niveau JSON.")
        audio_path = Path(audio_file)
        if not audio_path.is_file():
            raise FileNotFoundError(f"Fichier audio introuvable: {audio_path}.")
        return level, audio_path

    level_id = _positive_int("GAME_LEVEL_ID")

    connection = connect()
    try:
        level = repo.get_level(connection, level_id)
        if level is None:
            raise ValueError(f"Aucun niveau {level_id} dans la base {DB_PATH}.")
        song = repo.get_song_by_hash(connection, level["audio_hash"])
        if song is None:
            raise ValueError(f"Aucune musique associee au niveau {level_id}.")
        filename = str(song["filename"]).replace("\\", "/")
        audio_path = Path(audio_file) if audio_file else SONGS_DIR / Path(filename).name
    finally:
        connection.close()

    if not audio_path.is_file():
        raise FileNotFoundError(
            f"Fichier audio introuvable: {audio_path}. "
            "Placez-le dans le dossier songs ou definissez GAME_AUDIO_FILE."
        )
    return level, audio_path


async def _serve() -> None:
    level, audio_path = _load_game()
    minimum = _positive_int("GAME_MIN_PLAYERS", 2)
    maximum = _positive_int("GAME_MAX_PLAYERS", 8)
    if maximum < minimum:
        raise ValueError("GAME_MAX_PLAYERS doit etre superieur ou egal a GAME_MIN_PLAYERS.")

    host = GameHost(
        level,
        host=os.environ.get("GAME_HOST", "0.0.0.0"),
        port=_positive_int("GAME_PORT", TCP_PORT),
        room_name=os.environ.get("GAME_ROOM_NAME", "BeatForge"),
        audio_path=audio_path,
        host_player=False,
        min_players=minimum,
        max_players=maximum,
        auto_start=True,
    )
    await host.start()
    totals = {"score_updates": 0, "games_completed": 0}
    metrics_server = await asyncio.start_server(
        lambda reader, writer: _handle_metrics(reader, writer, host, totals),
        os.environ.get("GAME_HOST", "0.0.0.0"),
        _positive_int("METRICS_PORT", 8000),
    )
    logger.info(
        "Serveur pret sur %s:%s (joueurs: %s-%s, niveau: %s)",
        os.environ.get("GAME_HOST", "0.0.0.0"),
        host.port,
        minimum,
        maximum,
        level["title"],
    )
    logger.info("Metriques Prometheus disponibles sur le port %s.", _positive_int("METRICS_PORT", 8000))

    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(stop_signal, stopping.set)
        except (NotImplementedError, RuntimeError):
            pass

    async def report_events() -> None:
        while True:
            event = await host.events.get()
            event_type = event["type"]
            if event_type == "PLAYER_JOINED":
                logger.info("Joueur connecte: %s", event["player"]["name"])
            elif event_type == "PLAYER_LEFT":
                logger.info("Joueur deconnecte: %s", event["name"])
            elif event_type == "START":
                logger.info("Partie demarree.")
            elif event_type == "RESULTS":
                totals["games_completed"] += 1
                logger.info("Partie terminee: %s", event["scores"])
            elif event_type == "SCORE":
                totals["score_updates"] += 1
                logger.info(
                    "Score %s: %s (precision %.2f%%, combo %s)",
                    event["name"],
                    event["score"],
                    event["accuracy"] * 100,
                    event["max_combo"],
                )

    reporter = asyncio.create_task(report_events())
    stopper = asyncio.create_task(stopping.wait())
    try:
        await stopper
    finally:
        reporter.cancel()
        await asyncio.gather(reporter, return_exceptions=True)
        metrics_server.close()
        await metrics_server.wait_closed()
        await host.close()


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        asyncio.run(_serve())
    except (OSError, ValueError) as error:
        logger.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
