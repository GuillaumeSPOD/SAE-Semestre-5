
"""Compatibility entry point for the unified BeatForge application."""

import argparse
import os
import sys
import subprocess
import hashlib
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


def install_requirements():
    if getattr(sys, "frozen", False):
        return

    requirements = BASE_DIR / "requirements.txt"
    cache_file = BASE_DIR / ".requirements_installed"

    if not requirements.exists():
        raise FileNotFoundError("requirements.txt est introuvable.")

    current_hash = hashlib.sha256(
        requirements.read_bytes()
    ).hexdigest()

    current_hash += f":{sys.executable}:{sys.version}"

    if cache_file.exists():
        if cache_file.read_text() == current_hash:
            return

    print("Installation des dépendances de BeatForge...")

    subprocess.check_call([
        sys.executable,
        "-m",
        "pip",
        "install",
        "-r",
        str(requirements)
    ])

    cache_file.write_text(current_hash)

    print("Dépendances installées avec succès.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Launch BeatForge")

    parser.add_argument("--host")
    parser.add_argument("--name")

    args, _ = parser.parse_known_args()

    if args.host:
        os.environ["GAME_SERVER_HOST"] = args.host

    if args.name:
        os.environ["PLAYER_NAME"] = args.name

    try:
        install_requirements()

    except (subprocess.CalledProcessError, OSError) as error:
        print(f"Erreur lors de l'installation : {error}")
        sys.exit(1)

    from app.bootstrap import run

    run()
