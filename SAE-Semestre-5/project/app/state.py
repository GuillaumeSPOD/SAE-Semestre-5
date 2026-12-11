import json
import math
import os
from pathlib import Path

import pygame

from app import audio
from utils.mathutil import clamp


class AppState:
    """Etat partage entre toutes les scenes (parametres, base, niveau courant)."""

    def __init__(self):
        self.music_volume = 0.7
        self.sfx_volume = 0.3
        self.difficulty = 40
        self.lane_keys = ["q", "s", "d", "f"]
        self.reset_key = "r"
        self.hold_to_reset = True
        self.show_key_below_row = True
        self.mp_host = os.environ.get("GAME_SERVER_HOST", "")
        self.mp_name = os.environ.get("PLAYER_NAME", "Joueur")
        self.mp_room_code = ""
        self.current_level = None
        self._db = None

    # ---- parametres ----

    @staticmethod
    def settings_path():
        return Path.home() / ".beatforge" / "settings.json"

    def load(self):
        path = self.settings_path()
        if not path.is_file():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("objet JSON attendu")

            volume = data.get("music_volume", self.music_volume)
            if (isinstance(volume, (int, float)) and not isinstance(volume, bool)
                    and math.isfinite(volume)):
                self.music_volume = clamp(float(volume), 0.0, 1.0)
            sfx = data.get("sfx_volume", self.sfx_volume)
            if (isinstance(sfx, (int, float)) and not isinstance(sfx, bool)
                and math.isfinite(sfx)):
                self.sfx_volume = clamp(float(sfx), 0.0, 1.0)
            difficulty = data.get("difficulty", self.difficulty)
            if (isinstance(difficulty, int) and not isinstance(difficulty, bool)
                    and 0 <= difficulty <= 100):
                self.difficulty = difficulty

            keys = data.get("lane_keys", self.lane_keys)
            if (isinstance(keys, list) and len(keys) == 4
                    and all(isinstance(k, str) and k for k in keys)):
                for key in keys:
                    pygame.key.key_code(key)
                self.lane_keys = keys[:]

            reset = data.get("reset_key", self.reset_key)
            if isinstance(reset, str) and reset:
                pygame.key.key_code(reset)
                self.reset_key = reset

            self.hold_to_reset = bool(data.get("hold_to_reset", self.hold_to_reset))
            self.show_key_below_row = bool(
                data.get("show_key_below_row", self.show_key_below_row)
            )
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
            print(f"[PARAMETRES] Lecture impossible {path}: {error}")
        audio.set_sfx_volume(self.sfx_volume)
        audio.set_volume(self.music_volume)

    def save(self):
        path = self.settings_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({
                    "music_volume": self.music_volume,
                    "sfx_volume": self.sfx_volume,
                    "difficulty": self.difficulty,
                    "lane_keys": self.lane_keys,
                    "reset_key": self.reset_key,
                    "hold_to_reset": self.hold_to_reset,
                    "show_key_below_row": self.show_key_below_row,
                }, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError as error:
            print(f"[PARAMETRES] Ecriture impossible {path}: {error}")

    def set_volume(self, value):
        self.music_volume = clamp(float(value), 0.0, 1.0)
        audio.set_volume(self.music_volume)
        self.save()
        
    def set_sfx_volume(self, value):
        self.sfx_volume = clamp(float(value), 0.0, 1.0)
        audio.set_sfx_volume(self.sfx_volume)
        self.save()

    def set_difficulty(self, value):
        self.difficulty = int(clamp(value, 0, 100))
        self.save()

    def lane_key_code(self, lane):
        return pygame.key.key_code(self.lane_keys[lane])

    def reset_key_code(self):
        return pygame.key.key_code(self.reset_key)

    def assign_keybind(self, index, key_code):
        name = pygame.key.name(key_code)
        if index < 4:
            self.lane_keys[index] = name
        else:
            self.reset_key = name
        self.save()

    # ---- base de donnees ----

    def db(self):
        if self._db is None:
            from data import db
            self._db = db.connect()
        return self._db

    def close(self):
        if self._db is not None:
            self._db.close()
            self._db = None
