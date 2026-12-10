import os
import sys
from pathlib import Path

COLUMNS = 4
TCP_PORT = 50000
MAX_AUDIO_SIZE_BYTES = 100 * 1024 * 1024
NETWORK_AUDIO_CHUNK_SIZE = 256 * 1024
FORMAT_VERSION = 1
GENERATOR_VERSION = 2
MAX_LEVEL_NOTES = 100_000
PROJECT_DIR = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    DATA_DIR = Path(os.environ.get(
        "LOCALAPPDATA", Path.home() / "AppData" / "Local"
    )) / "BeatForge"
else:
    DATA_DIR = PROJECT_DIR
SONGS_DIR = Path(os.environ.get(
    "BEATFORGE_SONGS_DIR",
    DATA_DIR / "songs",
))
DB_PATH = Path(os.environ.get("BEATFORGE_DB_PATH", DATA_DIR / "game.db"))
