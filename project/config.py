from pathlib import Path

COLUMNS = 5
TCP_PORT = 50000
UDP_PORT = 50001
FORMAT_VERSION = 1
GENERATOR_VERSION = 1
MAX_LEVEL_NOTES = 100_000
SONGS_DIR = Path(__file__).resolve().parent / "songs"
DB_PATH = Path(__file__).resolve().parent / "game.db"