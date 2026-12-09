from __future__ import annotations

import math
import re
from typing import Any

from config import COLUMNS, FORMAT_VERSION, MAX_LEVEL_NOTES

_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def validate_level(level: Any, *, column_count: int = COLUMNS) -> None:
    """Raise ValueError when a level cannot safely be used or transferred."""
    if (
        isinstance(column_count, bool)
        or not isinstance(column_count, int)
        or column_count < 1
    ):
        raise ValueError("Le nombre de colonnes doit etre un entier positif.")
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
    last_end_by_column: dict[int, int] = {}
    for note in notes:
        if not isinstance(note, (list, tuple)) or len(note) != 3:
            raise ValueError("Chaque note doit etre [time_ms, column, hold_ms].")
        time_ms, column, hold_ms = note
        if any(isinstance(value, bool) or not isinstance(value, int) for value in note):
            raise ValueError("Les valeurs d'une note doivent etre des entiers.")
        if not 0 <= time_ms <= level["duration_ms"] or time_ms < previous_time:
            raise ValueError("Les notes doivent etre triees et dans la duree du niveau.")
        if not 0 <= column < column_count or hold_ms < 0:
            raise ValueError("Colonne ou duree de note invalide.")
        if time_ms < last_end_by_column.get(column, -1):
            raise ValueError("Deux notes se chevauchent dans la meme colonne.")
        last_end_by_column[column] = time_ms + hold_ms
        previous_time = time_ms


def normalize_level_columns(level: Any) -> dict[str, Any]:
    """Adapt stored legacy levels to the current lane count, then validate."""
    if not isinstance(level, dict):
        validate_level(level)
        raise ValueError("Le niveau doit etre un objet JSON.")
    notes = level.get("notes")
    if not isinstance(notes, list):
        validate_level(level)
        raise ValueError("Liste de notes invalide ou trop volumineuse.")

    nonnegative_columns = [
        note[1]
        for note in notes
        if isinstance(note, (list, tuple))
        and len(note) == 3
        and isinstance(note[1], int)
        and not isinstance(note[1], bool)
        and note[1] >= 0
    ]
    source_column_count = max(
        COLUMNS,
        max(nonnegative_columns, default=-1) + 1,
    )
    validate_level(level, column_count=source_column_count)
    if source_column_count == COLUMNS:
        return level

    last_end_by_column = [-1] * COLUMNS
    normalized_notes = []
    for time_ms, column, hold_ms in notes:
        preferred_column = min(column, COLUMNS - 1)
        for shift in range(COLUMNS):
            target_column = (preferred_column + shift) % COLUMNS
            if time_ms >= last_end_by_column[target_column]:
                normalized_notes.append(
                    [time_ms, target_column, hold_ms]
                )
                last_end_by_column[target_column] = time_ms + hold_ms
                break
        else:
            raise ValueError(
                "Ce niveau contient trop de notes simultanees pour "
                f"{COLUMNS} pistes. Regenerez le niveau."
            )

    normalized_level = {**level, "notes": normalized_notes}
    validate_level(normalized_level)
    return normalized_level