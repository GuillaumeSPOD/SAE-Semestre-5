"""Run the dedicated TCP game server."""

import asyncio
import json
import logging
import os
import signal
from pathlib import Path

from config import TCP_PORT
from network.host import GameHost


def _integer_setting(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(f"{name} doit etre un entier.") from error


async def run_server() -> None:
    level_path = Path(os.environ.get("GAME_LEVEL_FILE", "/data/level.json"))
    audio_path = Path(os.environ.get("GAME_AUDIO_FILE", "/data/track.wav"))
    with level_path.open("r", encoding="utf-8") as level_file:
        level = json.load(level_file)

    game_host = GameHost(
        level,
        host=os.environ.get("GAME_HOST", "0.0.0.0"),
        port=_integer_setting("GAME_PORT", TCP_PORT),
        room_name=os.environ.get("GAME_ROOM_NAME", "BeatForge"),
        audio_path=audio_path,
        min_players=_integer_setting("GAME_MIN_PLAYERS", 2),
        max_players=_integer_setting("GAME_MAX_PLAYERS", 8),
    )
    await game_host.start()
    logging.info(
        "Serveur %s en ecoute sur %s:%s (joueurs: %s-%s)",
        game_host.room_name,
        game_host.host,
        game_host.port,
        game_host.min_players,
        game_host.max_players,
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
