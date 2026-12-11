import sqlite3
from pathlib import Path

import pygame

from app import audio
from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from app.ui.widgets import Button, Slider, TextField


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
        self.b_choose = Button("1. Choisir un WAV", cx, 205, width=400)
        # Titre et artiste : pre-remplis a partir du fichier, modifiables par le joueur
        self.f_title = TextField((cx - 250, 268, 500, 36), "Titre",
                                 placeholder="Nom de la musique")
        self.f_artist = TextField((cx - 250, 312, 500, 36), "Artiste",
                                  placeholder="Facultatif", color=theme.ACCENT_BLUE)
        self.slider = Slider((cx - 250, 403, 500, 14), 0, 100, self.state.difficulty)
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
        pygame.key.start_text_input()   # pour pouvoir taper le titre et l'artiste

    def open_for(self, return_scene, *, multiplayer_creation=False):
        self.return_scene = return_scene
        self.multiplayer_creation = multiplayer_creation
        self.audio_path = None
        self.active_import = None
        self.level_id = None
        self.message = ""
        self.message_color = theme.TEXT_DIM
        self.index = 0
        self.f_title.set_value("")
        self.f_artist.set_value("")
        self.b_play.label = (
            "Creer le salon avec ce niveau"
            if multiplayer_creation
            else "Jouer ce niveau"
        )

    def on_exit(self):
        self.slider.dragging = False
        pygame.key.stop_text_input()

    def items(self):
        items = ["choose", "title", "artist", "slider", "generate"]
        if self.level_id is not None:
            items.append("play")
        items.append("back")
        return items

    def active_field(self):
        """Le champ de saisie selectionne, ou None."""
        selected = self.items()[min(self.index, len(self.items()) - 1)]
        field = {"title": self.f_title, "artist": self.f_artist}.get(selected)
        return field if field is not None and field.enabled else None

    def fill_song_info(self, path):
        """Pre-remplit le titre et l'artiste pour le fichier choisi."""
        try:
            from utils.importer import suggest_song_info

            title, artist = suggest_song_info(self.state.db(), path)
        except (ImportError, OSError, sqlite3.Error) as error:
            print(f"[IMPORT] {error}")
            title, artist = Path(path).stem, ""
        self.f_title.set_value(title)
        self.f_artist.set_value(artist)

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
            self.fill_song_info(path)
            self.set_message("Verifie le titre et l'artiste, puis choisis la difficulte.")

    def start_generation(self):
        if self.audio_path is None:
            self.set_message("Choisissez d'abord un fichier WAV.", theme.WARNING)
            return
        try:
            from utils.importer import SongImport

            self.state.set_difficulty(self.slider.value)
            self.active_import = SongImport(
                self.state.db(), self.audio_path, self.state.difficulty,
                title=self.f_title.value, artist=self.f_artist.value,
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
            self.index = self.items().index("slider")
            return

        # Un champ de saisie selectionne recoit le texte tape et les fleches.
        field = self.active_field()
        if field is not None and not busy:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
                self.index = (self.index + 1) % len(self.items())   # champ suivant
                return
            if field.handle_event(event):
                return

        if event.type == pygame.KEYDOWN:
            items = self.items()
            if event.key == pygame.K_ESCAPE:
                self.activate("back")
            elif event.key == pygame.K_TAB:
                self.index = (self.index + 1) % len(items)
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
            for name, text_field in (("title", self.f_title), ("artist", self.f_artist)):
                if text_field.enabled and not busy and text_field.rect.collidepoint(event.pos):
                    self.index = self.items().index(name)
                    text_field.click(event.pos)
                    return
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
        # On ne peut nommer la musique qu'une fois le fichier choisi.
        for name, text_field in (("title", self.f_title), ("artist", self.f_artist)):
            text_field.enabled = self.audio_path is not None and not busy
            text_field.update(dt, selected == name)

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
        theme.draw_text(surface, "Choisis un WAV, nomme-le, puis choisis une difficulte de 0 a 100",
                        20, theme.TEXT_DIM, pos=(cx, 148))

        name = Path(self.audio_path).name if self.audio_path else "Aucun fichier"
        theme.draw_text(surface, name, 20,
                        theme.TEXT if self.audio_path else theme.TEXT_DIM,
                        pos=(cx, 185))
        self.b_choose.draw(surface)
        selected = self.items()[min(self.index, len(self.items()) - 1)]
        self.f_title.draw(surface, selected == "title")
        self.f_artist.draw(surface, selected == "artist")

        theme.draw_text(surface, f"Difficulte : {self.slider.value}", 30,
                        theme.WARNING, bold=True, pos=(cx, 372), shadow=True)
        self.slider.draw(surface)
        theme.draw_text(surface, "Gauche/Droite : 1 | Maj + Gauche/Droite : 10",
                        16, theme.TEXT_DIM, pos=(cx, 433))

        self.b_generate.draw(surface)
        if self.level_id is not None:
            self.b_play.draw(surface)
        self.b_back.draw(surface)

        if self.message:
            theme.draw_text(surface, self.message, 20, self.message_color,
                            pos=(cx, HEIGHT - 22))
