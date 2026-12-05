"""Compatibility entry point for the unified BeatForge application."""

import argparse
import os
import runpy
from pathlib import Path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Launch BeatForge")
    parser.add_argument("--host")
    parser.add_argument("--name")
    args, _ = parser.parse_known_args()
    if args.host:
        os.environ["GAME_SERVER_HOST"] = args.host
    if args.name:
        os.environ["PLAYER_NAME"] = args.name
    runpy.run_path(
        str(Path(__file__).with_name("main.py")),
        run_name="__main__",
    )
