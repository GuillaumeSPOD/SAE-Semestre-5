import os
from pathlib import Path

COLUMNS = 4
TCP_PORT = 50000
MAX_AUDIO_SIZE_BYTES = 100 * 1024 * 1024
NETWORK_AUDIO_CHUNK_SIZE = 256 * 1024
FORMAT_VERSION = 1
GENERATOR_VERSION = 1
MAX_LEVEL_NOTES = 100_000
SONGS_DIR = Path(os.environ.get(
    "BEATFORGE_SONGS_DIR",
    Path(__file__).resolve().parent / "songs",
))
DB_PATH = Path(os.environ.get("BEATFORGE_DB_PATH", Path(__file__).resolve().parent / "game.db"))
