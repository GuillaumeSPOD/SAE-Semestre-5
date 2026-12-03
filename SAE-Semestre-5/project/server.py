"""Run the dedicated TCP game server."""

import asyncio
import logging
import os
import signal
from contextlib import closing
from pathlib import Path

from config import SONGS_DIR, TCP_PORT
from data import db, repo
from network.host import GameHost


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
            for available_level in repo.list_levels(connection, song["id"]):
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
    network_level = {
        field: level[field]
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
    }
    return network_level, audio_path


async def run_server() -> None:
    with closing(db.connect()) as connection:
        level, audio_path = load_game_from_library(
            connection,
            SONGS_DIR,
            level_id=_optional_integer_setting("GAME_LEVEL_ID"),
            song_id=_optional_integer_setting("GAME_SONG_ID"),
            difficulty=_optional_integer_setting("GAME_DIFFICULTY"),
        )

    game_host = GameHost(
        level,
        host=os.environ.get("GAME_HOST", "0.0.0.0"),
        port=_integer_setting("GAME_PORT", TCP_PORT),
        room_name=os.environ.get("GAME_ROOM_NAME", "BeatForge"),
        audio_path=audio_path,
        min_players=_integer_setting("GAME_MIN_PLAYERS", 2),
        max_players=_integer_setting("GAME_MAX_PLAYERS", 8),
    )
    logging.info(
        "Niveau charge: %s (difficulte %s), musique: %s",
        level["title"],
        level["difficulty"],
        audio_path.name,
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
