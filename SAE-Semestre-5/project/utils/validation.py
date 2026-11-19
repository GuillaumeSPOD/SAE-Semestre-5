from __future__ import annotations

import math
import re
from typing import Any

from config import COLUMNS, FORMAT_VERSION, MAX_LEVEL_NOTES

_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def validate_level(level: Any) -> None:
    """Raise ValueError when a level cannot safely be used or transferred."""
    if not isinstance(level, dict):
        raise ValueError("Le niveau doit etre un objet JSON.")

    required = {
        "version", "generator_version", "audio_hash", "title",
        "duration_ms", "preview_ms", "bpm", "difficulty", "notes",
    }
    missing = required.difference(level)
    if missing:
        raise ValueError(f"Champs manquants dans le niveau: {', '.join(sorted(missing))}.")
    if isinstance(level["version"], bool) or level["version"] != FORMAT_VERSION:
        raise ValueError("Version de format de niveau non prise en charge.")
    if (
        isinstance(level["generator_version"], bool)
        or not isinstance(level["generator_version"], int)
        or level["generator_version"] < 1
    ):
        raise ValueError("Version du generateur invalide.")
    if not isinstance(level["audio_hash"], str) or not _HASH_PATTERN.fullmatch(level["audio_hash"]):
        raise ValueError("Hash audio invalide.")
    if not isinstance(level["title"], str) or not level["title"].strip():
        raise ValueError("Titre du niveau invalide.")
    for field in ("duration_ms", "preview_ms", "difficulty"):
        if isinstance(level[field], bool) or not isinstance(level[field], int):
            raise ValueError(f"{field} doit etre un entier.")
    if level["duration_ms"] <= 0 or not 0 <= level["preview_ms"] <= level["duration_ms"]:
        raise ValueError("Duree ou position d'apercu invalide.")
    if level["difficulty"] < 0:
        raise ValueError("Difficulte invalide.")
    bpm = level["bpm"]
    if bpm is not None and (
        isinstance(bpm, bool) or not isinstance(bpm, (int, float))
        or not math.isfinite(bpm) or bpm <= 0
    ):
        raise ValueError("BPM invalide.")

    notes = level["notes"]
    if not isinstance(notes, list) or len(notes) > MAX_LEVEL_NOTES:
        raise ValueError("Liste de notes invalide ou trop volumineuse.")
    previous_time = -1
    last_end_by_column = [-1] * COLUMNS
    for note in notes:
        if not isinstance(note, (list, tuple)) or len(note) != 3:
            raise ValueError("Chaque note doit etre [time_ms, column, hold_ms].")
        time_ms, column, hold_ms = note
        if any(isinstance(value, bool) or not isinstance(value, int) for value in note):
            raise ValueError("Les valeurs d'une note doivent etre des entiers.")
        if not 0 <= time_ms <= level["duration_ms"] or time_ms < previous_time:
            raise ValueError("Les notes doivent etre triees et dans la duree du niveau.")
        if not 0 <= column < COLUMNS or hold_ms < 0:
            raise ValueError("Colonne ou duree de note invalide.")
        if time_ms < last_end_by_column[column]:
            raise ValueError("Deux notes se chevauchent dans la meme colonne.")
        last_end_by_column[column] = time_ms + hold_ms
        previous_time = time_ms