import os
import queue

import pygame

from app import audio
from network.session import GameSession, adapt_level_for_main


class MultiplayerClient:
    """Etat reseau du mode multijoueur. poll() est appele a chaque frame."""

    def __init__(self):
        self.session = None
        self.room_code = ""
        self.rooms = []
        self.room_index = 0
        self.selected_room = None
        self.rooms_loading = False
        self.music_catalog = []
        self.music_index = 0
        self.music_loading = False
        self._browse_mode = None
        self.host = ""
        self.player_name = ""
        self.players = {}
        self.local_player_id = None
        self.results = []
        self.active = False
        self.finish_sent = False
        self.error = ""
        self.last_score_sent = 0

    @staticmethod
    def _resolve_host(host):
        configured_host = os.environ.get("GAME_SERVER_HOST", "").strip()
        return host.strip() or configured_host or "10.1.136.50"

    def launch(
        self,
        host,
        name,
        *,
        create_room,
        room_code=None,
        song_id=None,
        custom_level=None,
        custom_audio_path=None,
    ):
        """Retourne True si la session a demarre, sinon renseigne self.error."""
        host = self._resolve_host(host)
        name = name.strip()
        if not name or len(name) > 24:
            self.error = "Le pseudo doit contenir 1 a 24 caracteres."
            return False
        if not create_room and (
            not isinstance(room_code, str)
            or len(room_code.strip()) != 6
            or not room_code.strip().isalnum()
        ):
            self.error = "Le code du salon doit contenir 6 lettres ou chiffres."
            return False
        audio.stop()
        try:
            from config import TCP_PORT

            self.host = host
            self.player_name = name
            self.session = GameSession(host, name, TCP_PORT)
            self.session.start(
                create_room=create_room,
                room_code=None if create_room else room_code,
                song_id=song_id,
                custom_level=custom_level,
                custom_audio_path=custom_audio_path,
            )
            self.room_code = ""
            self.selected_room = None
            self._browse_mode = None
            self.error = ""
            return True
        except (ImportError, OSError, ValueError) as error:
            self.session = None
            self.error = f"Impossible de lancer le multijoueur : {error}"
            return False

    def browse_rooms(self, host, name):
        host = self._resolve_host(host)
        name = name.strip()
        if not name or len(name) > 24:
            self.error = "Le pseudo doit contenir 1 a 24 caracteres."
            return False
        try:
            from config import TCP_PORT

            if self.session is not None:
                self.session.stop()
            self.host = host
            self.player_name = name
            self.rooms = []
            self.room_index = 0
            self.selected_room = None
            self.rooms_loading = True
            self.music_loading = False
            self._browse_mode = "rooms"
            self.session = GameSession(host, name, TCP_PORT)
            self.session.start(list_rooms=True)
            self.error = ""
            return True
        except (ImportError, OSError, ValueError) as error:
            self.session = None
            self.rooms_loading = False
            self._browse_mode = None
            self.error = f"Impossible de lire les salons : {error}"
            return False

    def browse_music(self, host, name):
        host = self._resolve_host(host)
        name = name.strip()
        if not name or len(name) > 24:
            self.error = "Le pseudo doit contenir 1 a 24 caracteres."
            return False
        try:
            from config import TCP_PORT

            if self.session is not None:
                self.session.stop()
            self.host = host
            self.player_name = name
            self.music_catalog = []
            self.music_index = 0
            self.music_loading = True
            self.rooms_loading = False
            self._browse_mode = "music"
            self.session = GameSession(host, name, TCP_PORT)
            self.session.start(list_music=True)
            self.error = ""
            return True
        except (ImportError, OSError, ValueError) as error:
            self.session = None
            self.music_loading = False
            self._browse_mode = None
            self.error = f"Impossible de lire les musiques : {error}"
            return False

    def refresh_rooms(self):
        return self.browse_rooms(self.host, self.player_name)

    def reset(self):
        if self.session is not None:
            self.session.stop()
            self.session = None
        self.active = False
        self.finish_sent = False
        self.local_player_id = None
        self.room_code = ""
        self.rooms = []
        self.room_index = 0
        self.selected_room = None
        self.rooms_loading = False
        self.music_catalog = []
        self.music_index = 0
        self.music_loading = False
        self._browse_mode = None
        self.results = []
        self.players = {}
        self.error = ""

    def leave(self, manager):
        audio.stop()
        self.reset()
        manager.go("main_menu")

    def poll(self, manager):
        if self.session is None:
            return
        while self.session is not None:
            try:
                message = self.session.messages.get_nowait()
            except queue.Empty:
                return
            self._handle(manager, message)

    def _handle(self, manager, message):
        kind = message["type"]
        state = manager.state

        if kind == "CONNECTED":
            self.local_player_id = message["welcome"]["player_id"]
            self.room_code = message["welcome"].get(
                "room_code", message["welcome"].get("room_id", "")
            )
            self.players = {p["player_id"]: p for p in message["players"]}
            state.current_level = adapt_level_for_main(
                message["level"], message["audio_path"]
            )
            manager.scenes["gameplay"].prepare_visualizer(
                state.current_level["audio_path"]
            )
            manager.go("mp_lobby")

        elif kind == "ROOMS":
            self.rooms = message["rooms"]
            self.rooms_loading = False
            self._browse_mode = None
            self.room_index = min(
                self.room_index,
                max(0, len(self.rooms) - 1),
            )
            manager.go("mp_rooms")

        elif kind == "MUSIC":
            self.music_catalog = message["songs"]
            self.music_loading = False
            self._browse_mode = None
            self.music_index = 0
            manager.go("mp_music")

        elif kind == "PLAYERS":
            self.players = {p["player_id"]: p for p in message["players"]}

        elif kind == "START":
            if state.current_level is None:
                self.leave(manager)
                self.error = "Le serveur a lance la partie sans niveau."
                return
            self.active = True
            start_ticks = (
                pygame.time.get_ticks()
                + int(float(message.get("start_in", 2.0)) * 1000)
            )
            manager.scenes["gameplay"].start(
                state.current_level,
                scheduled_start_ticks=start_ticks,
                prepare_visualizer=False,
            )
            manager.go("gameplay", "fade")

        elif kind in {"SCORE", "FINISH"}:
            player_id = message.get("player_id")
            if player_id:
                player = self.players.setdefault(
                    player_id,
                    {"player_id": player_id, "name": message.get("name", "Joueur")},
                )
                player["score"] = {
                    key: message[key]
                    for key in ("score", "accuracy", "max_combo")
                    if key in message
                }
                player["finished"] = kind == "FINISH"

        elif kind == "RESULTS":
            self.results = message["scores"]
            manager.go("results", "fade")

        elif kind in {"NETWORK_ERROR", "DISCONNECTED"}:
            text = message.get("message", "Connexion perdue.")
            if self._browse_mode == "rooms":
                if self.session is not None:
                    self.session.stop()
                    self.session = None
                self.rooms_loading = False
                self._browse_mode = None
                self.error = text
                manager.go("mp_rooms")
                return
            if self._browse_mode == "music":
                if self.session is not None:
                    self.session.stop()
                    self.session = None
                self.music_loading = False
                self._browse_mode = None
                self.error = text
                manager.go("mp_music")
                return
            audio.stop()
            self.reset()
            self.error = text
            manager.go("mp_setup")
