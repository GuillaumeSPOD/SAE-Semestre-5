"""Export a generated database level and its WAV for the dedicated server."""

import argparse
import json
import shutil
from contextlib import closing
from pathlib import Path

from config import SONGS_DIR
from data import db, repo
from utils.validation import validate_level


LEVEL_FIELDS = (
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


def export_level(level_id: int, output_dir: Path) -> tuple[Path, Path]:
    with closing(db.connect()) as connection:
        stored_level = repo.get_level(connection, level_id)
        if stored_level is None:
            raise ValueError(f"Niveau introuvable dans la base: {level_id}")
        song = repo.get_song_by_hash(connection, stored_level["audio_hash"])

    level = {field: stored_level[field] for field in LEVEL_FIELDS}
    validate_level(level)
    if song is None:
        raise ValueError("La musique associee au niveau est introuvable.")

    audio_source = SONGS_DIR / song["filename"]
    if not audio_source.is_file() or audio_source.suffix.lower() != ".wav":
        raise FileNotFoundError(
            f"Fichier WAV associe au niveau introuvable: {audio_source}"
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    level_path = output_dir / "level.json"
    audio_path = output_dir / "track.wav"
    shutil.copy2(audio_source, audio_path)
    level_path.write_text(
        json.dumps(level, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return level_path, audio_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare a generated level for the Docker game server."
    )
    parser.add_argument("--level-id", type=int, required=True)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("server-data"),
    )
    args = parser.parse_args()

    level_path, audio_path = export_level(args.level_id, args.output_dir)
    print(f"Niveau exporte: {level_path}")
    print(f"Audio exporte: {audio_path}")


if __name__ == "__main__":
    main()
