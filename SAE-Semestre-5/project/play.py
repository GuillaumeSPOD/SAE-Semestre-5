"""Compatibility entry point for the unified BeatForge application."""

import argparse
import os


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Launch BeatForge")
    parser.add_argument("--host")
    parser.add_argument("--name")
    args, _ = parser.parse_known_args()
    if args.host:
        os.environ["GAME_SERVER_HOST"] = args.host
    if args.name:
        os.environ["PLAYER_NAME"] = args.name
    from app.bootstrap import run

    run()
