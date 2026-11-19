"""Create a basic, evenly spaced chart for a user-provided audio track."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from config import (
    COLUMNS,
    FORMAT_VERSION,
    GENERATOR_VERSION,
    MAX_AUDIO_SIZE_BYTES,
    MAX_LEVEL_NOTES,
)
from utils.validation import validate_level


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as audio_file:
        for chunk in iter(lambda: audio_file.read(256 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_level(
    audio_path: Path,
    title: str,
    duration_ms: int,
    bpm: float,
    difficulty: int,
) -> dict:
    if not audio_path.is_file():
        raise FileNotFoundError(f"Fichier audio introuvable : {audio_path}")
    if audio_path.suffix.lower() not in {".mp3", ".wav", ".ogg"}:
        raise ValueError("Format audio non pris en charge.")
    if not 0 < audio_path.stat().st_size <= MAX_AUDIO_SIZE_BYTES:
        raise ValueError("Le fichier audio doit faire entre 1 octet et 100 Mio.")
    if (
        not title.strip()
        or isinstance(duration_ms, bool)
        or not isinstance(duration_ms, int)
        or duration_ms <= 0
        or isinstance(bpm, bool)
        or not isinstance(bpm, (int, float))
        or not math.isfinite(bpm)
        or bpm <= 0
        or isinstance(difficulty, bool)
        or not isinstance(difficulty, int)
        or difficulty < 0
    ):
        raise ValueError("Titre, duree, BPM ou difficulte invalide.")

    interval_ms = 60_000 / bpm
    if interval_ms < 1:
        raise ValueError("Le BPM est trop eleve pour generer des notes distinctes.")
    notes = []
    beat = 1
    while (time_ms := round(beat * interval_ms)) < duration_ms:
        if len(notes) >= MAX_LEVEL_NOTES:
            raise ValueError("Le niveau depasse le nombre maximal de notes.")
        notes.append([time_ms, (beat - 1) % COLUMNS, 0])
        beat += 1

    level = {
        "version": FORMAT_VERSION,
        "generator_version": GENERATOR_VERSION,
        "audio_hash": _sha256_file(audio_path),
        "title": title.strip(),
        "duration_ms": duration_ms,
        "preview_ms": 0,
        "bpm": bpm,
        "difficulty": difficulty,
        "notes": notes,
    }
    validate_level(level)
    return level


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--duration-ms", type=int, required=True)
    parser.add_argument("--bpm", type=float, default=120.0)
    parser.add_argument("--difficulty", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("server-data/level.json"))
    args = parser.parse_args()

    level = create_level(
        args.audio,
        args.title,
        args.duration_ms,
        args.bpm,
        args.difficulty,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(level, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Niveau genere : {args.output} ({len(level['notes'])} notes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
