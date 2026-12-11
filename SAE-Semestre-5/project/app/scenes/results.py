import math
import sqlite3

import pygame

from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH
from app.ui.widgets import Button
from utils.mathutil import clamp, lerp

COUNT_TIME = 1.0     # duree du defilement du score (secondes)
GRADE_DELAY = 0.9    # le rang apparait a la fin du defilement
GRADE_POP = 0.35     # duree de l'effet "pop" du rang

# Zone du haut : rang | score | meilleurs scores
TOP_Y = 165
TOP_H = 180
GRADE_RECT = (90, TOP_Y, 180, TOP_H)
SCORE_RECT = (285, TOP_Y, 405, TOP_H)
BEST_RECT = (705, TOP_Y, 205, 280)
TILES_Y = 365
TILES_H = 80


def ease_out(t):
    """Demarre vite puis ralentit : donne un defilement agreable."""
    t = clamp(t, 0.0, 1.0)
    return 1 - (1 - t) ** 3


def grade_color(letter):
    return {
        "S": theme.PERFECT,
        "A": theme.VALID,
        "B": theme.ACCENT_BLUE,
        "C": theme.WARNING,
    }.get(letter, theme.INVALID)


def draw_soft_panel(surface, rect, color, glow=0.0, alpha=175):
    """Panneau sombre et uni (sans reflet) : le texte s'y lit plus facilement."""
    rect = pygame.Rect(rect)
    tmp = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(tmp, (*theme.PANEL, alpha), tmp.get_rect(), border_radius=14)
    surface.blit(tmp, rect.topleft)
    theme.draw_glow_rect(surface, rect, theme.scale_color(color, 0.7), glow,
                         radius=14, width=1)


class ResultsScene(Scene):
    pos = None

    def __init__(self, manager):
        super().__init__(manager)
        cx = WIDTH // 2
        self.b_replay = Button("Rejouer", cx, 500)
        self.b_menu = Button("Menu principal", cx, 570)
        self.b_quit = Button("Quitter la partie", cx, 570)
        # Enregistrement du score solo
        self.saved_run = None      # partie deja enregistree (evite les doublons)
        self.saved_score_id = None
        self.best_scores = []
        self.score_message = ""
        self.previous_best = None
        self.is_record = False
        self.anim = 0.0            # temps depuis l'ouverture de l'ecran (animations)

    def on_enter(self):
        self.anim = 0.0
        mp = self.manager.mp
        if mp.active:
            if mp.session is not None and not mp.finish_sent:
                score = self.manager.scenes["gameplay"].score
                mp.session.send("finish", score.value(), score.accuracy(), score.max_combo)
                mp.finish_sent = True
            return
        self.save_solo_score()

    def save_solo_score(self):
        """Enregistre le score de la partie solo en base (une seule fois par partie)."""
        gameplay = self.manager.scenes["gameplay"]
        level = self.state.current_level or {}
        level_id = level.get("level_id")
        # Chaque partie a son propre instant de depart : il identifie la partie.
        run = (level_id, gameplay.game_start_ticks)
        if run == self.saved_run:
            return
        self.saved_run = run
        self.saved_score_id = None
        self.best_scores = []
        self.score_message = ""
        self.previous_best = None
        self.is_record = False
        if level_id is None:
            return
        try:
            from utils.scores import save_solo_score

            result = save_solo_score(self.state.db(), level_id, gameplay.score)
        except (ImportError, OSError, sqlite3.Error, ValueError) as error:
            print(f"[SCORES] {error}")
            self.score_message = "Score non enregistre"
            return
        self.saved_score_id = result["score_id"]
        self.best_scores = result["best"]
        self.previous_best = result["previous_best"]
        self.is_record = result["is_record"]
        if result["is_record"]:
            self.score_message = "Nouveau record !"
        elif result["first"]:
            self.score_message = "Premier score !"

    def replay(self):
        gameplay = self.manager.scenes["gameplay"]
        gameplay.restart()
        self.manager.go("gameplay", "fade")

    def leave_to_menu(self):
        self.manager.go("main_menu")

    def handle_event(self, event):
        mp = self.manager.mp
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RETURN:
                if mp.active:
                    mp.leave(self.manager)
                else:
                    self.replay()
            elif event.key == pygame.K_ESCAPE:
                if mp.active:
                    mp.leave(self.manager)
                else:
                    self.leave_to_menu()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if mp.active:
                if self.b_quit.hit(event.pos):
                    mp.leave(self.manager)
            elif self.b_replay.hit(event.pos):
                self.replay()
            elif self.b_menu.hit(event.pos):
                self.leave_to_menu()

    def update(self, dt):
        self.anim += dt
        if self.manager.mp.active:
            self.b_quit.update(dt, True)
        else:
            self.b_replay.update(dt, True)
            self.b_menu.update(dt)

    def draw(self, surface):
        mp = self.manager.mp
        level = self.state.current_level or {}
        theme.draw_title(surface, "NIVEAU TERMINE", 70, size=56)
        from utils.stats import song_label

        theme.draw_text(surface, song_label(level.get("name"), level.get("artist")), 22,
                        theme.TEXT_DIM,
                        pos=(WIDTH // 2, 128))

        if mp.active:
            if mp.results:
                for i, result in enumerate(mp.results):
                    theme.draw_text(
                        surface,
                        f"{i + 1}. {result['name']} - {result['score']} pts | "
                        f"{result['accuracy'] * 100:.1f}% | combo {result['max_combo']}",
                        20, pos=(WIDTH // 2, 200 + i * 34),
                    )
            else:
                theme.draw_text(surface, "Resultats en attente des autres joueurs...",
                                24, theme.TEXT_DIM, pos=(WIDTH // 2, 260))
            self.b_quit.draw(surface)
        else:
            score = self.manager.scenes["gameplay"].score
            self.draw_grade(surface, score)
            self.draw_score(surface, score)
            self.draw_tiles(surface, score)
            self.draw_best_scores(surface)
            self.b_replay.draw(surface)
            self.b_menu.draw(surface)

    # ---- partie solo ----

    def progress(self):
        """Avancement du defilement des chiffres, de 0 a 1."""
        return ease_out(self.anim / COUNT_TIME)

    def draw_grade(self, surface, score):
        """Le rang (S, A, B, C, D) qui apparait avec un effet de pop."""
        from utils.scores import grade

        letter = grade(score.accuracy())
        color = grade_color(letter)
        rect = pygame.Rect(GRADE_RECT)
        draw_soft_panel(surface, rect, color, glow=0.45)
        theme.draw_text(surface, "RANG", 15, theme.TEXT_DIM, bold=True,
                        pos=(rect.centerx, rect.y + 24))

        t = clamp((self.anim - GRADE_DELAY) / GRADE_POP, 0.0, 1.0)
        if t <= 0:
            return
        center = (rect.centerx, rect.y + 104)
        # halo colore derriere la lettre, qui respire doucement
        pulse = 0.85 + 0.15 * math.sin(self.anim * 3.0)
        halo = theme.make_alpha_glow(70, color, 2.0, int(110 * t * pulse))
        surface.blit(halo, (center[0] - halo.get_width() // 2,
                            center[1] - halo.get_height() // 2))
        # la lettre arrive en grand puis se pose a sa taille
        image = theme.get_font(112, True).render(letter, True, color)
        scale = lerp(1.8, 1.0, ease_out(t))
        image = pygame.transform.rotozoom(image, 0, scale)
        image.set_alpha(int(255 * t))
        surface.blit(image, image.get_rect(center=center))

    def draw_score(self, surface, score):
        """Le score qui defile, le message de record et la jauge de precision."""
        rect = pygame.Rect(SCORE_RECT)
        draw_soft_panel(surface, rect, theme.ACCENT, glow=0.25)
        x = rect.x + 26
        theme.draw_text(surface, "SCORE", 15, theme.TEXT_DIM, bold=True,
                        anchor="midleft", pos=(x, rect.y + 24))
        shown = int(round(score.value() * self.progress()))
        theme.draw_text(surface, str(shown), 64, theme.TEXT, bold=True,
                        anchor="midleft", pos=(x, rect.y + 72), shadow=True)

        # Record : apparait avec le rang, et clignote doucement si battu
        if self.anim > GRADE_DELAY:
            y = rect.y + 120
            if self.is_record:
                glow = 0.7 + 0.3 * math.sin(self.anim * 5.0)
                gain = score.value() - self.previous_best
                color = theme.mix(theme.WARNING, theme.PERFECT, glow)
                title = theme.draw_text(surface, "NOUVEAU RECORD !", 20, color, bold=True,
                                        anchor="midleft", pos=(x, y))
                theme.draw_text(surface, f"+{gain} pts", 18, theme.VALID, bold=True,
                                anchor="midleft", pos=(title.right + 14, y))
            elif self.previous_best is not None:
                gap = self.previous_best - score.value()
                text = ("Record egale !" if gap == 0
                        else f"Record : {self.previous_best} pts  (-{gap})")
                theme.draw_text(surface, text, 18, theme.TEXT_DIM, anchor="midleft", pos=(x, y))
            elif self.score_message:
                color = theme.INVALID if "non" in self.score_message else theme.ACCENT_BLUE
                theme.draw_text(surface, self.score_message, 18, color, bold=True,
                                anchor="midleft", pos=(x, y))

        # Jauge de precision
        y = rect.bottom - 26
        theme.draw_text(surface, "Precision", 16, theme.TEXT_DIM, anchor="midleft", pos=(x, y))
        bar = pygame.Rect(x + 92, y - 5, rect.right - 26 - 70 - (x + 92), 10)
        pygame.draw.rect(surface, (20, 12, 48), bar, border_radius=5)
        accuracy = score.accuracy()
        width = int(bar.w * clamp(accuracy, 0.0, 1.0) * self.progress())
        if width > 0:
            fill = pygame.Rect(bar.x, bar.y, max(10, width), bar.h)
            pygame.draw.rect(surface, theme.ACCENT_BLUE, fill, border_radius=5)
        theme.draw_text(surface, f"{accuracy * self.progress() * 100:.0f} %", 18, theme.TEXT,
                        bold=True, anchor="midright", pos=(rect.right - 26, y))

    def draw_tiles(self, surface, score):
        """Les 4 compteurs de la partie, chacun dans sa tuile de couleur."""
        tiles = (
            ("Notes touchees", score.hits, theme.TEXT),
            ("Perfect", score.perfect, theme.PERFECT),
            ("Combo max", score.max_combo, theme.ACCENT_BLUE),
            ("Notes ratees", score.miss, theme.INVALID),
        )
        left = GRADE_RECT[0]
        total = SCORE_RECT[0] + SCORE_RECT[2] - left
        width = (total - 3 * 12) // 4
        for i, (label, value, color) in enumerate(tiles):
            rect = pygame.Rect(left + i * (width + 12), TILES_Y, width, TILES_H)
            draw_soft_panel(surface, rect, color, glow=0.15)
            theme.draw_text(surface, str(int(round(value * self.progress()))), 30, color,
                            bold=True, pos=(rect.centerx, rect.y + 32))
            theme.draw_text(surface, label, 15, theme.TEXT_DIM, pos=(rect.centerx, rect.y + 60))

    def draw_best_scores(self, surface):
        """Panneau a droite : meilleurs scores du niveau, partie actuelle surlignee."""
        if not self.best_scores:
            return
        rect = pygame.Rect(BEST_RECT)
        draw_soft_panel(surface, rect, theme.ACCENT_BLUE, glow=0.2)
        theme.draw_text(surface, "MEILLEURS SCORES", 15, theme.TEXT_DIM, bold=True,
                        pos=(rect.centerx, rect.y + 24))
        for i, row in enumerate(self.best_scores):
            y = rect.y + 64 + i * 40
            current = row["id"] == self.saved_score_id
            color = theme.PERFECT if current else theme.TEXT
            if current:
                # bandeau derriere la partie qu'on vient de jouer
                band = pygame.Surface((rect.w - 16, 32), pygame.SRCALPHA)
                pygame.draw.rect(band, (*theme.PERFECT, 40), band.get_rect(), border_radius=8)
                surface.blit(band, (rect.x + 8, y - 16))
            theme.draw_text(surface, f"{i + 1}.", 17, color, bold=True,
                            anchor="midleft", pos=(rect.x + 18, y))
            theme.draw_text(surface, str(row["score"]), 17, color, bold=current,
                            anchor="midleft", pos=(rect.x + 46, y))
            theme.draw_text(surface, f"{row['accuracy'] * 100:.0f}%", 16,
                            color if current else theme.TEXT_DIM,
                            anchor="midright", pos=(rect.right - 18, y))
