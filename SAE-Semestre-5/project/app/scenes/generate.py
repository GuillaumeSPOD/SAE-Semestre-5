import sqlite3
from pathlib import Path

import pygame

from app import audio
from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from app.ui.widgets import Button, Slider


class GenerateScene(Scene):
    pos = (0, -1)

    def __init__(self, manager):
        super().__init__(manager)
        cx = WIDTH // 2
        self.audio_path = None
        self.active_import = None
        self.level_id = None
        self.message = ""
        self.message_color = theme.TEXT_DIM
        self.index = 0
        self.return_scene = "main_menu"
        self.multiplayer_creation = False
        self.b_choose = Button("1. Choisir un WAV", cx, 225, width=400)
        self.slider = Slider((cx - 250, 395, 500, 14), 0, 100, self.state.difficulty)
        self.b_generate = Button(
            "2. Generer le niveau", cx, 465, width=400,
            color=theme.ACCENT_BLUE,
        )
        self.b_play = Button(
            "Jouer ce niveau", cx, 535, width=440, color=theme.VALID
        )
        self.b_back = Button("Retour", cx, 605, height=50)

    def on_enter(self):
        self.slider.value = self.state.difficulty
        self.index = 0

    def open_for(self, return_scene, *, multiplayer_creation=False):
        self.return_scene = return_scene
        self.multiplayer_creation = multiplayer_creation
        self.audio_path = None
        self.active_import = None
        self.level_id = None
        self.message = ""
        self.message_color = theme.TEXT_DIM
        self.index = 0
        self.b_play.label = (
            "Creer le salon avec ce niveau"
            if multiplayer_creation
            else "Jouer ce niveau"
        )

    def on_exit(self):
        self.slider.dragging = False

    def items(self):
        items = ["choose", "slider", "generate"]
        if self.level_id is not None:
            items.append("play")
        items.append("back")
        return items

    def set_message(self, text, color=theme.TEXT_DIM):
        self.message = text
        self.message_color = color

    def choose_file(self):
        try:
            import tkinter as tk
            from tkinter import filedialog
        except ImportError as error:
            self.set_message("tkinter indisponible (python3-tk).", theme.INVALID)
            print(f"[IMPORT] {error}")
            return
        try:
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            try:
                path = filedialog.askopenfilename(
                    title="Choisir un fichier WAV",
                    filetypes=[("Fichiers WAV", "*.wav")],
                )
            finally:
                root.destroy()
        except (OSError, RuntimeError, tk.TclError) as error:
            self.set_message("Boite de selection indisponible.", theme.INVALID)
            print(f"[IMPORT] {error}")
            return
        if path:
            self.audio_path = path
            self.level_id = None
            self.set_message("")

    def start_generation(self):
        if self.audio_path is None:
            self.set_message("Choisissez d'abord un fichier WAV.", theme.WARNING)
            return
        try:
            from utils.importer import SongImport

            self.state.set_difficulty(self.slider.value)
            self.active_import = SongImport(
                self.state.db(), self.audio_path, self.state.difficulty
            )
            self.level_id = None
            self.set_message(self.active_import.message)
        except (ImportError, OSError, sqlite3.Error, ValueError) as error:
            self.active_import = None
            self.set_message(f"Generation impossible : {error}", theme.INVALID)
            return
        if self.active_import.state == self.active_import.ERROR:
            self.set_message(self.active_import.message, theme.INVALID)
            self.active_import = None
        elif self.active_import.state == self.active_import.DONE:
            self.level_id = self.active_import.level_id
            self.active_import = None
            self.set_message("Niveau deja disponible.", theme.VALID)

    def activate(self, item):
        if self.active_import is not None and item != "back":
            return
        if item == "choose":
            self.choose_file()
        elif item == "generate":
            self.start_generation()
        elif item == "play":
            if self.multiplayer_creation:
                self.create_multiplayer_room()
                return
            try:
                self.manager.play_level(self.level_id)
            except (ImportError, OSError, sqlite3.Error, ValueError, KeyError) as error:
                self.set_message(f"Lecture impossible : {error}", theme.INVALID)
        elif item == "back":
            self.active_import = None
            self.manager.go(self.return_scene)

    def create_multiplayer_room(self):
        try:
            from data import repo
            from utils.importer import load_generated_level
            from utils.validation import normalize_level_columns

            stored_level = repo.get_level(self.state.db(), self.level_id)
            if stored_level is None:
                raise ValueError("Le niveau genere est introuvable.")
            level = normalize_level_columns(stored_level)
            audio_path = load_generated_level(
                self.state.db(), self.level_id
            )["audio_path"]
            network_level = {
                field: level[field]
                for field in (
                    "version",
                    "generator_version",
                    "audio_hash",
                    "title",
                    "duration_ms",
                    "preview_ms",
                    "bpm",
                    "difficulty",
                    "notes",
                )
            }
            if self.manager.mp.launch(
                self.state.mp_host,
                self.state.mp_name,
                create_room=True,
                custom_level=network_level,
                custom_audio_path=audio_path,
            ):
                self.manager.go("mp_connecting", "fade")
            else:
                self.set_message(self.manager.mp.error, theme.INVALID)
        except (
            ImportError,
            OSError,
            sqlite3.Error,
            ValueError,
            KeyError,
        ) as error:
            self.set_message(
                f"Creation du salon impossible : {error}", theme.INVALID
            )

    def handle_event(self, event):
        busy = self.active_import is not None
        released = (event.type == pygame.MOUSEBUTTONUP and event.button == 1
                    and self.slider.dragging)
        if released:
            audio.play_sfx("slider")
        if not busy and self.slider.handle_event(event):
            self.state.set_difficulty(self.slider.value)
            self.index = 1
            return

        if event.type == pygame.KEYDOWN:
            items = self.items()
            if event.key == pygame.K_ESCAPE:
                self.activate("back")
            elif event.key == pygame.K_UP:
                self.index = (self.index - 1) % len(items)
            elif event.key == pygame.K_DOWN:
                self.index = (self.index + 1) % len(items)
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT) and not busy:
                if items[self.index] == "slider":
                    step = 10 if event.mod & pygame.KMOD_SHIFT else 1
                    direction = -1 if event.key == pygame.K_LEFT else 1
                    self.slider.value = max(0, min(100, self.slider.value + direction * step))
                    self.state.set_difficulty(self.slider.value)
                    audio.play_sfx("slider")
            elif event.key == pygame.K_RETURN:
                self.activate(items[min(self.index, len(items) - 1)])

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            buttons = {
                "choose": self.b_choose, "generate": self.b_generate,
                "play": self.b_play, "back": self.b_back,
            }
            for name in self.items():
                button = buttons.get(name)
                if button is not None and button.hit(event.pos):
                    self.index = self.items().index(name)
                    self.activate(name)
                    break

    def update(self, dt):
        items = self.items()
        self.index = min(self.index, len(items) - 1)
        selected = items[self.index]
        busy = self.active_import is not None
        self.b_choose.enabled = not busy
        self.b_generate.enabled = not busy
        self.b_play.enabled = not busy
        self.b_choose.update(dt, selected == "choose")
        self.b_generate.update(dt, selected == "generate")
        self.b_play.update(dt, selected == "play")
        self.b_back.update(dt, selected == "back")

        if self.active_import is not None:
            try:
                status = self.active_import.update()
                self.set_message(self.active_import.message)
                if status == self.active_import.DONE:
                    self.level_id = self.active_import.level_id
                    self.active_import = None
                    self.set_message("Niveau genere.", theme.VALID)
                elif status == self.active_import.ERROR:
                    self.active_import = None
                    self.message_color = theme.INVALID
            except (OSError, sqlite3.Error, ValueError) as error:
                self.active_import = None
                self.set_message(f"Generation impossible : {error}", theme.INVALID)

    def draw(self, surface):
        cx = WIDTH // 2
        theme.draw_title(surface, "GENERER UN NIVEAU", 85, size=52)
        theme.draw_text(surface, "Choisis un WAV et une difficulte de 0 a 100",
                        20, theme.TEXT_DIM, pos=(cx, 160))

        name = Path(self.audio_path).name if self.audio_path else "Aucun fichier"
        theme.draw_text(surface, name, 20,
                        theme.TEXT if self.audio_path else theme.TEXT_DIM,
                        pos=(cx, 205))
        self.b_choose.draw(surface)

        theme.draw_text(surface, f"Difficulte : {self.slider.value}", 30,
                        theme.WARNING, bold=True, pos=(cx, 360), shadow=True)
        self.slider.draw(surface)
        theme.draw_text(surface, "Gauche/Droite : 1 | Maj + Gauche/Droite : 10",
                        16, theme.TEXT_DIM, pos=(cx, 425))

        self.b_generate.draw(surface)
        if self.level_id is not None:
            self.b_play.draw(surface)
        self.b_back.draw(surface)

        if self.message:
            theme.draw_text(surface, self.message, 20, self.message_color,
                            pos=(cx, HEIGHT - 22))
