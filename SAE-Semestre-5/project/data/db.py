"""Ouverture de la base sqlite et gestion des migrations."""

import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "game.db"

# Version du schema attendue par le code.
# Pour faire evoluer la base : incrementer SCHEMA_VERSION et ajouter
# une entree dans MIGRATIONS (version cible -> script SQL).
SCHEMA_VERSION = 3
MIGRATIONS: dict[int, str] = {
    # Version 2 : le joueur peut indiquer l'artiste d'une musique.
    2: "ALTER TABLE songs ADD COLUMN artist TEXT;",
    # Version 3 : detail de chaque partie (notes touchees, perfect, ratees).
    # Les parties jouees avant la mise a jour gardent ces colonnes vides (NULL).
    3: """
        ALTER TABLE scores ADD COLUMN hits INTEGER CHECK (hits IS NULL OR hits >= 0);
        ALTER TABLE scores ADD COLUMN perfect INTEGER CHECK (perfect IS NULL OR perfect >= 0);
        ALTER TABLE scores ADD COLUMN miss INTEGER CHECK (miss IS NULL OR miss >= 0);
    """,
}


def _default_path() -> Path:
    # DB_PATH vient de config.py s'il est defini, sinon game.db a la racine.
    try:
        import config
        return Path(getattr(config, "DB_PATH", DEFAULT_DB_PATH))
    except ImportError:
        return DEFAULT_DB_PATH


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Ouvre la base, active les cles etrangeres, cree ou migre le schema.

    path peut valoir ":memory:" pour les tests.
    """
    if path is None:
        path = _default_path()
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    _migrate(connection)
    return connection


def _migrate(connection: sqlite3.Connection) -> None:
    version = connection.execute("PRAGMA user_version").fetchone()[0]

    if version > SCHEMA_VERSION:
        raise RuntimeError(
            f"Base en version {version}, plus recente que le code "
            f"(version {SCHEMA_VERSION})."
        )

    if version == 0:
        # Base neuve : on cree directement le schema courant.
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        connection.commit()
        return

    for target in range(version + 1, SCHEMA_VERSION + 1):
        script = MIGRATIONS[target]
        connection.executescript(
            f"BEGIN;\n{script}\nPRAGMA user_version = {target};\nCOMMIT;"
        )
