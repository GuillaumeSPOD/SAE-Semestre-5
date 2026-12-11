import math
import sqlite3
from pathlib import Path

import pygame

from app import audio
from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from app.ui.widgets import Button, Slider, TextField, back_button
from utils.mathutil import clamp, lerp

# Panneau central : les 3 etapes, de haut en bas
CARD = pygame.Rect(140, 108, 720, 372)
INNER_X = CARD.x + 32               # bord gauche du contenu
INNER_W = CARD.w - 64               # largeur du contenu
STEP_TOPS = (CARD.y + 30, CARD.y + 140, CARD.y + 286)   # titres des etapes
STATUS_Y = 508                      # message d'etat
ACTIONS_Y = 540                     # boutons Generer / Jouer


def difficulty_color(value):
    """Bleu pour facile, rose pour difficile (comme la liste des musiques)."""
    ratio = clamp(value / 100.0, 0.0, 1.0)
    return (int(lerp(70, 255, ratio)), int(lerp(220, 60, ratio)), int(lerp(255, 120, ratio)))


def draw_soft_panel(surface, rect, color, glow=0.0, alpha=175):
    """Panneau sombre et uni (sans reflet) : le contenu s'y lit plus facilement."""
    rect = pygame.Rect(rect)
    tmp = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(tmp, (*theme.PANEL, alpha), tmp.get_rect(), border_radius=16)
    surface.blit(tmp, rect.topleft)
    theme.draw_glow_rect(surface, rect, theme.scale_color(color, 0.7), glow,
                         radius=16, width=1)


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
        top1, top2, top3 = STEP_TOPS
        # Etape 1 : le fichier (nom a gauche, bouton a droite)
        self.file_rect = pygame.Rect(INNER_X, top1 + 24, INNER_W - 230, 44)
        self.b_choose = Button("Choisir un WAV", INNER_X + INNER_W - 105, top1 + 24,
                               width=210, height=44)
        # Etape 2 : titre et artiste, pre-remplis a partir du fichier
        self.f_title = TextField((INNER_X, top2 + 24, INNER_W, 40), "Titre",
                                 placeholder="Nom de la musique")
        self.f_artist = TextField((INNER_X, top2 + 72, INNER_W, 40), "Artiste",
                                  placeholder="Facultatif", color=theme.ACCENT_BLUE)
        # Etape 3 : la difficulte
        self.slider = Slider((INNER_X, top3 + 30, INNER_W, 14), 0, 100, self.state.difficulty)
        # Actions sous le panneau
        self.b_generate = Button("Generer le niveau", cx, ACTIONS_Y, width=310,
                                 color=theme.ACCENT_BLUE)
        self.b_play = Button("Jouer ce niveau", cx + 165, ACTIONS_Y, width=310,
                             color=theme.VALID)
        self.b_back = back_button()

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
        # Niveau pret : "Generer" a gauche, "Jouer" a droite ; sinon "Generer" au centre.
        self.b_generate.rect.centerx = WIDTH // 2 - 165 if self.level_id is not None else WIDTH // 2
        self.slider.color = difficulty_color(self.slider.value)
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
        theme.draw_title(surface, "GENERER UN NIVEAU", 62, size=48)
        draw_soft_panel(surface, CARD, theme.ACCENT, glow=0.25)
        selected = self.items()[min(self.index, len(self.items()) - 1)]
        top1, top2, top3 = STEP_TOPS

        # ---- etape 1 : fichier ----
        self.draw_step(surface, 1, "FICHIER AUDIO", top1, done=self.audio_path is not None)
        chip = self.file_rect
        draw_soft_panel(surface, chip, theme.ACCENT_BLUE, alpha=120)
        if self.audio_path:
            name = Path(self.audio_path).name
            if len(name) > 42:
                name = name[:39] + "..."
            theme.draw_text(surface, name, 18, theme.TEXT, anchor="midleft",
                            pos=(chip.x + 16, chip.centery))
        else:
            theme.draw_text(surface, "Aucun fichier choisi (format WAV)", 18, theme.TEXT_DIM,
                            anchor="midleft", pos=(chip.x + 16, chip.centery))
        self.b_choose.draw(surface)
        self.draw_separator(surface, top2 - 22)

        # ---- etape 2 : titre et artiste ----
        named = bool(self.f_title.value.strip())
        self.draw_step(surface, 2, "INFORMATIONS", top2, done=self.audio_path is not None and named)
        self.f_title.draw(surface, selected == "title")
        self.f_artist.draw(surface, selected == "artist")
        self.draw_separator(surface, top3 - 22)

        # ---- etape 3 : difficulte ----
        value = self.slider.value
        color = difficulty_color(value)
        self.draw_step(surface, 3, "DIFFICULTE", top3, done=self.level_id is not None)
        theme.draw_text(surface, str(value), 26, color, bold=True, anchor="midright",
                        pos=(INNER_X + INNER_W, top3))
        self.slider.draw(surface)
        below = top3 + 64
        theme.draw_text(surface, "Facile", 14, theme.TEXT_DIM, anchor="midleft",
                        pos=(INNER_X, below))
        theme.draw_text(surface, "Gauche/Droite : 1  |  Maj : 10", 14, theme.TEXT_DIM,
                        pos=(cx, below))
        theme.draw_text(surface, "Difficile", 14, theme.TEXT_DIM, anchor="midright",
                        pos=(INNER_X + INNER_W, below))

        # ---- etat et actions ----
        self.draw_status(surface)
        self.b_generate.draw(surface)
        if self.level_id is not None:
            self.b_play.draw(surface)
        self.b_back.draw(surface)
        theme.draw_text(
            surface,
            "Haut/Bas : naviguer  |  Tab : champ suivant  |  Entree : valider  |  Echap : retour",
            15, theme.TEXT_DIM, pos=(cx, HEIGHT - 22),
        )

    def draw_step(self, surface, number, title, y, done=False):
        """Pastille numerotee + titre de l'etape (pastille verte une fois l'etape faite)."""
        color = theme.VALID if done else theme.ACCENT
        center = (INNER_X + 13, y)
        pygame.draw.circle(surface, theme.scale_color(color, 0.35), center, 13)
        pygame.draw.circle(surface, color, center, 13, 2)
        theme.draw_text(surface, str(number), 15, theme.TEXT, bold=True, pos=center)
        theme.draw_text(surface, title, 16, color if done else theme.ACCENT_BLUE, bold=True,
                        anchor="midleft", pos=(INNER_X + 36, y))

    def draw_separator(self, surface, y):
        pygame.draw.line(surface, (58, 48, 98), (INNER_X, y), (INNER_X + INNER_W, y), 1)

    def draw_status(self, surface):
        """Message d'etat entre le panneau et les boutons (avec une roue pendant la generation)."""
        cx = WIDTH // 2
        if self.active_import is not None:
            t = pygame.time.get_ticks() / 1000.0
            text = self.message or "Generation du niveau en cours..."
            rect = theme.draw_text(surface, text, 19, theme.ACCENT_BLUE, pos=(cx + 16, STATUS_Y))
            spinner = pygame.Rect(0, 0, 20, 20)
            spinner.center = (rect.left - 18, STATUS_Y)
            start = t * 5.0
            pygame.draw.arc(surface, theme.ACCENT_BLUE, spinner, start, start + math.pi * 1.4, 3)
        elif self.message:
            theme.draw_text(surface, self.message, 19, self.message_color, pos=(cx, STATUS_Y))
        elif self.audio_path is None:
            theme.draw_text(surface, "Commence par choisir un fichier WAV.", 19,
                            theme.TEXT_DIM, pos=(cx, STATUS_Y))
