import shutil
from pathlib import Path

import librosa
import numpy as np

from config import (COLUMNS, FORMAT_VERSION, GENERATOR_VERSION,
                    MAX_AUDIO_SIZE_BYTES, SONGS_DIR)
from data import repo
from generation import generator
from utils.validation import validate_level


def find_cached(connection, audio_hash, difficulty):
    """Return the level id if already generated, else None."""
    song = repo.get_song_by_hash(connection, audio_hash)
    if song is None:
        return None
    level = repo.find_level(connection, song["id"], difficulty, GENERATOR_VERSION)
    return level["id"] if level else None


def build_level(path, difficulty, audio_hash):
    """Slow (about 10 s). Pure computation, safe to run in a thread.

    Raises ValueError with a message that can be shown in the UI.
    """
    path = Path(path)
    if path.suffix.lower() != ".wav":
        raise ValueError("Seuls les fichiers WAV sont acceptes.")
    if not 0 < path.stat().st_size <= MAX_AUDIO_SIZE_BYTES:
        raise ValueError("Taille de fichier audio invalide.")

    # Default sample rate (22050) is required by the generator.
    y, sr = librosa.load(str(path))
    duration_ms = int(len(y) / sr * 1000)
    if duration_ms <= 0:
        raise ValueError("Fichier audio vide.")

    raw = generator.generate_notes(y, sr, difficulty)
    placed = generator.put_notes_in_columns(raw, COLUMNS)
    notes = [
        [int(n["time_ms"]), int(n["column"]), int(n["duration_ms"])]
        for n in placed
        if n["time_ms"] <= duration_ms
    ]
    if not notes:
        raise ValueError("Aucune note generee.")

    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    bpm = float(np.asarray(tempo).item())

    level = {
        "version": FORMAT_VERSION,
        "generator_version": GENERATOR_VERSION,
        "audio_hash": audio_hash,
        "title": path.stem,
        "duration_ms": duration_ms,
        "preview_ms": 0,
        "bpm": bpm if bpm > 0 else None,
        "difficulty": int(difficulty),
        "notes": notes,
    }
    validate_level(level)
    return level


def store_level(connection, path, level):
    """Copy the audio to SONGS_DIR and write song + level. Returns level id.

    Must be called from the thread that owns the SQLite connection.
    """
    songs_dir = Path(SONGS_DIR)
    songs_dir.mkdir(parents=True, exist_ok=True)
    dest = songs_dir / f"{level['audio_hash']}.wav"
    if not dest.exists():
        shutil.copy2(path, dest)
    song_id = repo.add_song(
        connection, level["audio_hash"], level["title"], dest.name,
        level["duration_ms"], level["preview_ms"], level["bpm"],
    )
    return repo.add_level(connection, song_id, level)
