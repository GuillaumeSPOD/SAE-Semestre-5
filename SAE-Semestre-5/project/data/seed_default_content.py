"""Seed the packaged game with one existing, already-analysed WAV and its levels."""

import argparse
import shutil
import sqlite3
from pathlib import Path

from data import db, repo
from utils.hashing import sha256_file


def _read_only_connection(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(
        f"{path.resolve().as_uri()}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def seed_default_content(
    source_database: str | Path,
    source_songs: str | Path,
    output_project: str | Path,
    song_filename: str,
) -> tuple[Path, Path, list[int]]:
    source_database = Path(source_database)
    source_songs = Path(source_songs)
    output_project = Path(output_project)
    if Path(song_filename).name != song_filename:
        raise ValueError("Le nom de fichier audio doit etre simple.")
    if Path(song_filename).suffix.lower() != ".wav":
        raise ValueError("La musique par defaut doit etre un fichier WAV.")

    source_audio = source_songs / song_filename
    if not source_audio.is_file():
        raise FileNotFoundError(f"Musique introuvable : {source_audio}")

    source_connection = _read_only_connection(source_database)
    try:
        matching_songs = [
            song for song in repo.list_songs(source_connection)
            if song["filename"] == song_filename
        ]
        if len(matching_songs) != 1:
            raise ValueError(
                f"La musique {song_filename} doit exister une seule fois "
                "dans la bibliotheque source."
            )
        source_song = matching_songs[0]
        if sha256_file(source_audio) != source_song["hash"]:
            raise ValueError(
                "Le fichier WAV ne correspond pas a l'empreinte en base."
            )
        source_levels = [
            repo.get_level(source_connection, level["id"])
            for level in repo.list_levels(source_connection, source_song["id"])
        ]
    finally:
        source_connection.close()

    if not source_levels:
        raise ValueError("La musique choisie ne possede aucun niveau analyse.")

    songs_dir = output_project / "songs"
    songs_dir.mkdir(parents=True, exist_ok=True)
    audio_path = songs_dir / source_song["filename"]
    shutil.copy2(source_audio, audio_path)

    database_path = output_project / "game.db"
    connection = db.connect(database_path)
    try:
        song_id = repo.add_song(
            connection,
            source_song["hash"],
            source_song["title"],
            source_song["filename"],
            source_song["duration_ms"],
            source_song["preview_ms"],
            source_song["bpm"],
        )
        level_ids = [
            repo.add_level(connection, song_id, level)
            for level in source_levels
        ]
    finally:
        connection.close()

    return audio_path, database_path, level_ids


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-database", required=True, type=Path)
    parser.add_argument("--source-songs", required=True, type=Path)
    parser.add_argument("--output-project", required=True, type=Path)
    parser.add_argument("--song-filename", required=True)
    args = parser.parse_args()
    audio_path, database_path, level_ids = seed_default_content(
        args.source_database,
        args.source_songs,
        args.output_project,
        args.song_filename,
    )
    print(f"Default audio: {audio_path}")
    print(f"Default database: {database_path} (levels {level_ids})")


if __name__ == "__main__":
    main()
