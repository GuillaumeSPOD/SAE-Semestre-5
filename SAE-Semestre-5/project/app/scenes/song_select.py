import sqlite3

import pygame

from app import audio
from app.library import scan_songs
from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from app.ui.widgets import Button, back_button
from utils.mathutil import clamp, lerp

VIEW_TOP = 120
VIEW_BOTTOM = HEIGHT - 70
ROW_X = 90
ROW_W = 820
SONG_H = 64
LEVEL_H = 44
GAP = 8


class SongSelectScene(Scene):
    pos = (1, 0)

    def __init__(self, manager):
        super().__init__(manager)
        self.b_back = back_button()
        self.songs = []
        self.expanded = None
        self.cursor = ("song", 0)
        self.scroll = 0.0
        self.scroll_target = 0.0
        self.message = ""
        self.generate_button = Button(
            "Generer depuis un WAV",
            WIDTH - 155,
            HEIGHT - 58,
            width=260,
            height=44,
            color=theme.ACCENT_BLUE,
        )

    def on_enter(self):
        self.message = ""
        try:
            self.songs = scan_songs(self.state.db())
        except (ImportError, OSError, sqlite3.Error) as error:
            self.songs = []
            self.message = f"Impossible de lire la bibliotheque : {error}"
        self.expanded = None
        self.cursor = ("song", 0)
        self.scroll = 0.0
        self.scroll_target = 0.0

    # ---- disposition ----

    def layout(self):
        """Liste de (cle, y, hauteur) en coordonnees contenu."""
        rows = []
        y = 0
        for i, song in enumerate(self.songs):
            rows.append((("song", i), y, SONG_H))
            y += SONG_H + GAP
            if self.expanded == i:
                if song["levels"]:
                    for j in range(len(song["levels"])):
                        rows.append((("level", i, j), y, LEVEL_H))
                        y += LEVEL_H + GAP
                else:
                    rows.append((("none", i), y, LEVEL_H))
                    y += LEVEL_H + GAP
        return rows, y

    def max_scroll(self, content_h):
        return max(0, content_h - (VIEW_BOTTOM - VIEW_TOP))

    def ensure_visible(self):
        rows, content_h = self.layout()
        view_h = VIEW_BOTTOM - VIEW_TOP
        for key, y, h in rows:
            if key == self.cursor:
                if y < self.scroll_target:
                    self.scroll_target = y
                elif y + h > self.scroll_target + view_h:
                    self.scroll_target = y + h - view_h
        self.scroll_target = clamp(self.scroll_target, 0, self.max_scroll(content_h))

    def move(self, delta):
        rows, _ = self.layout()
        keys = [key for key, _, _ in rows]
        if not keys:
            return
        index = keys.index(self.cursor) if self.cursor in keys else 0
        self.cursor = keys[(index + delta) % len(keys)]
        self.ensure_visible()

    # ---- actions ----

    def toggle_song(self, i):
        self.expanded = None if self.expanded == i else i
        self.cursor = ("song", i)
        audio.play_sfx("open" if self.expanded == i else "close")
        self.ensure_visible()

    def play_level(self, i, j):
        song = self.songs[i]
        if not song["audio_supported"]:
            self.message = f"WAV introuvable ou non pris en charge : {song['audio_path']}"
            return
        audio.play_sfx("select")
        try:
            self.manager.play_level(song["levels"][j]["id"])
        except (ImportError, OSError, sqlite3.Error, ValueError, KeyError) as error:
            self.message = f"Impossible de lancer le niveau : {error}"

    def activate(self, key):
        if key[0] == "song":
            self.toggle_song(key[1])
        elif key[0] == "level":
            self.play_level(key[1], key[2])

    def open_generator(self):
        audio.play_sfx("click")
        self.manager.scenes["generate"].open_for("song_select")
        self.manager.go("generate", "fade")

    def handle_event(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 \
                and self.b_back.hit(event.pos):
            self.manager.go("main_menu")
            return
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.manager.go("main_menu")
            elif event.key == pygame.K_g:
                self.open_generator()
            elif event.key == pygame.K_UP:
                self.move(-1)
            elif event.key == pygame.K_DOWN:
                self.move(1)
            elif event.key == pygame.K_RETURN:
                self.activate(self.cursor)

        elif event.type == pygame.MOUSEWHEEL:
            _, content_h = self.layout()
            self.scroll_target = clamp(
                self.scroll_target - event.y * 70, 0, self.max_scroll(content_h)
            )

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.generate_button.hit(event.pos):
                self.open_generator()
                return
            rows, _ = self.layout()
            if not (VIEW_TOP <= event.pos[1] <= VIEW_BOTTOM):
                return
            for key, y, h in rows:
                rect = pygame.Rect(ROW_X, VIEW_TOP + y - self.scroll, ROW_W, h)
                if rect.collidepoint(event.pos):
                    self.cursor = key
                    self.activate(key)
                    break

    def update(self, dt):
        self.b_back.update(dt)
        self.scroll = lerp(self.scroll, self.scroll_target, min(1.0, dt * 14.0))
        self.generate_button.update(dt)

    # ---- rendu ----

    def draw(self, surface):
        theme.draw_title(surface, "MUSIQUES", 65, size=52)

        if not self.songs:
            theme.draw_text(surface, "Aucune musique enregistree.", 26,
                            theme.WARNING, pos=(WIDTH // 2, HEIGHT // 2 - 20))
            theme.draw_text(
                            surface,
                            "Appuie sur G ou clique sur Generer depuis un WAV.",
                            20,
                            theme.TEXT_DIM, pos=(WIDTH // 2, HEIGHT // 2 + 20))
        else:
            rows, _ = self.layout()
            mouse = pygame.mouse.get_pos()
            surface.set_clip(pygame.Rect(0, VIEW_TOP - 6, WIDTH, VIEW_BOTTOM - VIEW_TOP + 12))
            for key, y, h in rows:
                rect = pygame.Rect(ROW_X, int(VIEW_TOP + y - self.scroll), ROW_W, h)
                if rect.bottom < VIEW_TOP - 10 or rect.top > VIEW_BOTTOM + 10:
                    continue
                selected = key == self.cursor
                hovered = rect.collidepoint(mouse) and VIEW_TOP <= mouse[1] <= VIEW_BOTTOM
                intensity = 1.0 if selected else (0.6 if hovered else 0.0)
                self.draw_row(surface, key, rect, intensity)
            surface.set_clip(None)

        if self.message:
            theme.draw_text(surface, self.message, 18, theme.INVALID,
                            pos=(WIDTH // 2, HEIGHT - 50))
        theme.draw_text(
            surface,
            "Haut/Bas ou molette : defiler | Entree : ouvrir / jouer | G : generer depuis un WAV",
            16,
            theme.TEXT_DIM,
            pos=(WIDTH // 2 - 120, HEIGHT - 25),
        )
        self.generate_button.draw(surface)
        self.b_back.draw(surface)

    def draw_row(self, surface, key, rect, intensity):
        if key[0] == "song":
            song = self.songs[key[1]]
            theme.draw_panel(surface, rect, theme.ACCENT, intensity)
            theme.draw_text(surface, song["title"], 26, anchor="topleft",
                            pos=(rect.x + 18, rect.y + 7))
            count = len(song["levels"])
            info = f"{count} niveau" + ("x" if count > 1 else "")
            if song.get("artist"):
                info = f"{song['artist']}  -  {info}"
            color = theme.TEXT_DIM
            if not song["audio_supported"]:
                info += " - WAV indisponible"
                color = theme.INVALID
            theme.draw_text(surface, info, 16, color, anchor="topleft",
                            pos=(rect.x + 18, rect.y + 38))
            mark = "v" if self.expanded == key[1] else ">"
            theme.draw_text(surface, mark, 24, theme.TEXT_DIM, anchor="midright",
                            pos=(rect.right - 20, rect.centery), bold=True)
        elif key[0] == "level":
            level = self.songs[key[1]]["levels"][key[2]]
            sub = pygame.Rect(rect.x + 40, rect.y, rect.w - 40, rect.h)
            theme.draw_panel(surface, sub, theme.ACCENT_BLUE, intensity)
            difficulty = level["difficulty"]
            theme.draw_text(surface, f"Difficulte {difficulty}", 20, anchor="midleft",
                            pos=(sub.x + 18, sub.centery))
            bar = pygame.Rect(sub.right - 270, sub.centery - 6, 240, 12)
            pygame.draw.rect(surface, (15, 5, 40), bar, border_radius=6)
            ratio = clamp(difficulty / 100.0, 0.0, 1.0)
            fill = pygame.Rect(bar.x, bar.y, int(bar.w * ratio), bar.h)
            color = (int(lerp(70, 255, ratio)), int(lerp(220, 60, ratio)), int(lerp(255, 120, ratio)))
            if fill.w > 0:
                pygame.draw.rect(surface, color, fill, border_radius=6)
        else:
            sub = pygame.Rect(rect.x + 40, rect.y, rect.w - 40, rect.h)
            theme.draw_text(surface, "Aucun niveau genere pour cette musique", 18,
                            theme.TEXT_DIM, anchor="midleft", pos=(sub.x + 18, sub.centery))
