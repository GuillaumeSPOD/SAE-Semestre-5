"""Ecran des statistiques, en deux onglets.

- Resume  : les statistiques globales du joueur : trois grandes stats mises
            en avant, puis deux panneaux en liste (Activite, Bibliotheque).
- Progression : calendrier d'activite, progression, detail des notes, rangs
            et habitudes de jeu.
- Niveaux : la liste sur trois etages, comme la liste des musiques :
            musique -> ses niveaux (un par difficulte) -> la progression et
            les meilleurs scores d'un niveau.
"""

import sqlite3

import pygame

from app.scene import Scene
from app.ui import theme
from app.ui.widgets import back_button
from app.ui.theme import WIDTH, HEIGHT
from utils.mathutil import clamp, lerp

TABS = ("Resume", "Progression", "Niveaux")
SUMMARY_TAB, PROGRESS_TAB, LEVELS_TAB = 0, 1, 2

# Onglet Progression : 4 panneaux sur 2 lignes
ROW1 = (165, 215)                    # (haut, hauteur) de la premiere ligne
ROW2 = (400, 235)
LEFT_W = 470                         # largeur des panneaux de gauche
CAL_WEEKS = 12                       # semaines affichees dans le calendrier
CAL_CELL = 18
CAL_STEP = 22
TAB_W = 200
TAB_H = 38
TAB_Y = 104

# Onglet Resume : 3 grandes stats en haut, puis 2 panneaux en liste
HERO_TOP = 165
HERO_H = 118
HERO_GAP = 20
LIST_TOP = 305
LIST_ROW_H = 48
LIST_HEAD_H = 48

# Onglet Niveaux
VIEW_TOP = 160
VIEW_BOTTOM = HEIGHT - 70
ROW_X = 90
ROW_W = 820
SONG_H = 60
LEVEL_H = 46
GRAPH_H = 150
SCORE_H = 32
GAP = 8
INDENT = 40          # decalage d'un etage a l'autre
TOP_SCORES = 10
HISTORY_SHOWN = 50   # nombre maximum de parties sur la courbe
TITLE_MAX = 34


class StatsScene(Scene):
    # Position dans l'espace des menus : en haut a gauche du menu principal
    # (entre 'Generer un niveau' en haut et 'Parametres' a gauche).
    # Le gestionnaire de scenes fait alors glisser l'ecran, comme les autres menus.
    pos = (-1, -1)

    def __init__(self, manager):
        super().__init__(manager)
        self.b_back = back_button()
        self.tab = 0
        self.stats = None
        self.summary = {}            # statistiques calculees en Python (series, records...)
        self.progress = {}           # donnees de l'onglet Progression
        self.songs = []
        self.expanded_song = None    # index de la musique ouverte
        self.expanded_level = None   # (musique, niveau) dont on voit le detail
        self.top_scores = []
        self.history = []            # parties du niveau ouvert, dans l'ordre
        self.cursor = ("song", 0)
        self.scroll = 0.0
        self.scroll_target = 0.0
        self.message = ""

    def on_enter(self):
        from config import GENERATOR_VERSION
        from data import repo
        from utils.stats import (calendar_weeks, count_records, favorite_moment, games_per_day,
                                 grade_counts, group_by_song, progression, streaks,
                                 visible_levels)

        self.tab = 0
        self.message = ""
        self.expanded_song = None
        self.expanded_level = None
        self.top_scores = []
        self.history = []
        self.cursor = ("song", 0)
        self.scroll = 0.0
        self.scroll_target = 0.0
        try:
            connection = self.state.db()
            self.stats = repo.player_stats(connection)
            history = repo.score_history(connection)
            levels = visible_levels(repo.level_summaries(connection), GENERATOR_VERSION)
            self.songs = group_by_song(levels)
        except (OSError, sqlite3.Error, ValueError) as error:
            self.stats = None
            self.summary = {}
            self.progress = {}
            self.songs = []
            self.message = f"Impossible de lire les statistiques : {error}"
            return

        current, best = streaks(game["played_at"] for game in history)
        self.summary = {
            "streak": current,
            "best_streak": best,
            "records": count_records(history),
            "songs": len(self.songs),
            "levels": sum(len(song["levels"]) for song in self.songs),
            "never_played": sum(
                1 for song in self.songs for level in song["levels"] if level["games"] == 0
            ),
        }
        played_ats = [game["played_at"] for game in history]
        per_day = games_per_day(played_ats)
        self.progress = {
            "calendar": calendar_weeks(per_day, weeks=CAL_WEEKS),
            "days_played": sum(
                1 for column in calendar_weeks(per_day, weeks=CAL_WEEKS)
                for cell in column if cell and cell[1] > 0
            ),
            "progression": progression(history),
            "moment": favorite_moment(played_ats),
            "grades": grade_counts(history),
        }
        # Une seule musique : on l'ouvre directement.
        if len(self.songs) == 1:
            self.expanded_song = 0

    # ================================================================ onglets

    def tab_rect(self, index):
        total = len(TABS) * TAB_W + (len(TABS) - 1) * 16
        x = WIDTH // 2 - total // 2 + index * (TAB_W + 16)
        return pygame.Rect(x, TAB_Y, TAB_W, TAB_H)

    def switch_tab(self, index):
        self.tab = index % len(TABS)
        self.message = ""

    # ================================================== onglet Niveaux : disposition

    def layout(self):
        """Liste de (cle, y, hauteur) en coordonnees contenu."""
        rows = []
        y = 0
        for i, song in enumerate(self.songs):
            rows.append((("song", i), y, SONG_H))
            y += SONG_H + GAP
            if self.expanded_song != i:
                continue
            for j in range(len(song["levels"])):
                rows.append((("level", i, j), y, LEVEL_H))
                y += LEVEL_H + GAP
                if self.expanded_level == (i, j):
                    rows.append((("graph", i, j), y, GRAPH_H))
                    y += GRAPH_H + 6
                    for k in range(len(self.top_scores)):
                        rows.append((("score", i, j, k), y, SCORE_H))
                        y += SCORE_H + 4
                    y += GAP
            y += GAP  # petit espace avant la musique suivante
        return rows, y

    def selectable(self):
        """Les lignes ou le curseur peut aller (musiques et niveaux)."""
        rows, _ = self.layout()
        return [key for key, _, _ in rows if key[0] in ("song", "level")]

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
        keys = self.selectable()
        if not keys:
            return
        index = keys.index(self.cursor) if self.cursor in keys else 0
        self.cursor = keys[(index + delta) % len(keys)]
        self.ensure_visible()

    # ================================================== onglet Niveaux : actions

    def toggle_song(self, i):
        """Ouvre ou ferme une musique (on voit alors ses niveaux)."""
        self.cursor = ("song", i)
        self.message = ""
        if self.expanded_song == i:
            self.expanded_song = None
        else:
            self.expanded_song = i
        self.expanded_level = None
        self.top_scores = []
        self.history = []
        self.ensure_visible()

    def toggle_level(self, i, j):
        """Ouvre ou ferme le detail d'un niveau : courbe de progression et meilleurs scores."""
        from data import repo

        self.cursor = ("level", i, j)
        self.message = ""
        level = self.songs[i]["levels"][j]
        if self.expanded_level == (i, j):
            self.expanded_level = None
            self.top_scores = []
            self.history = []
        elif level["games"] == 0:
            self.message = "Ce niveau n'a pas encore ete joue."
        else:
            try:
                connection = self.state.db()
                self.top_scores = repo.best_scores(connection, level["level_id"], limit=TOP_SCORES)
                self.history = repo.score_history(connection, level["level_id"])[-HISTORY_SHOWN:]
            except sqlite3.Error as error:
                self.top_scores = []
                self.history = []
                self.message = f"Impossible de lire les scores : {error}"
                return
            self.expanded_level = (i, j)
        self.ensure_visible()

    def activate(self, key):
        if key[0] == "song":
            self.toggle_song(key[1])
        elif key[0] == "level":
            self.toggle_level(key[1], key[2])

    # ================================================================ evenements

    def handle_event(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 \
                and self.b_back.hit(event.pos):
            self.manager.go("main_menu")
            return
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.manager.go("main_menu")
            elif event.key in (pygame.K_LEFT, pygame.K_TAB):
                self.switch_tab(self.tab - 1 if event.key == pygame.K_LEFT else self.tab + 1)
            elif event.key == pygame.K_RIGHT:
                self.switch_tab(self.tab + 1)
            elif self.tab == LEVELS_TAB:
                if event.key == pygame.K_UP:
                    self.move(-1)
                elif event.key == pygame.K_DOWN:
                    self.move(1)
                elif event.key == pygame.K_RETURN and self.songs:
                    self.activate(self.cursor)

        elif event.type == pygame.MOUSEWHEEL and self.tab == LEVELS_TAB:
            _, content_h = self.layout()
            self.scroll_target = clamp(
                self.scroll_target - event.y * 70, 0, self.max_scroll(content_h)
            )

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for index in range(len(TABS)):
                if self.tab_rect(index).collidepoint(event.pos):
                    self.switch_tab(index)
                    return
            if self.tab != LEVELS_TAB or not (VIEW_TOP <= event.pos[1] <= VIEW_BOTTOM):
                return
            rows, _ = self.layout()
            for key, y, h in rows:
                rect = self.row_rect(key, y, h)
                if key[0] in ("song", "level") and rect.collidepoint(event.pos):
                    self.activate(key)
                    break

    def update(self, dt):
        self.b_back.update(dt)
        self.scroll = lerp(self.scroll, self.scroll_target, min(1.0, dt * 14.0))

    # ================================================================ rendu

    def draw(self, surface):
        theme.draw_title(surface, "STATISTIQUES", 62, size=52)
        self.draw_tabs(surface)
        if self.tab == SUMMARY_TAB:
            self.draw_summary_tab(surface)
            hint = "Gauche/Droite : changer d'onglet | Echap : retour"
        elif self.tab == PROGRESS_TAB:
            self.draw_progress_tab(surface)
            hint = "Gauche/Droite : changer d'onglet | Echap : retour"
        else:
            self.draw_levels_tab(surface)
            hint = ("Haut/Bas ou molette : defiler | Entree : ouvrir / fermer"
                    " | Gauche/Droite : onglet | Echap : retour")
        if self.message:
            theme.draw_text(surface, self.message, 18, theme.INVALID,
                            pos=(WIDTH // 2, HEIGHT - 50))
        theme.draw_text(surface, hint, 17, theme.TEXT_DIM, pos=(WIDTH // 2, HEIGHT - 25))
        self.b_back.draw(surface)

    def draw_tabs(self, surface):
        mouse = pygame.mouse.get_pos()
        for index, label in enumerate(TABS):
            rect = self.tab_rect(index)
            active = index == self.tab
            intensity = 1.0 if active else (0.5 if rect.collidepoint(mouse) else 0.0)
            theme.draw_panel(surface, rect, theme.ACCENT, intensity)
            theme.draw_text(surface, label, 20, theme.TEXT if active else theme.TEXT_DIM,
                            bold=active, pos=rect.center)

    # ---------------------------------------------------------- onglet Resume

    def draw_summary_tab(self, surface):
        """Trois grandes stats mises en avant, puis deux panneaux faciles a lire."""
        if self.stats is None:
            return
        self.draw_heroes(surface)
        self.draw_lists(surface)

    def draw_heroes(self, surface):
        """Les 3 stats principales, en grand, chacune avec sa couleur."""
        from utils.stats import format_accuracy

        stats, s = self.stats, self.summary
        played = stats["games"] > 0
        width = (ROW_W - 2 * HERO_GAP) // 3

        def card(index, color, label):
            rect = pygame.Rect(ROW_X + index * (width + HERO_GAP), HERO_TOP, width, HERO_H)
            draw_soft_panel(surface, rect, color, glow=0.35)
            # fine bande de couleur en haut de la carte
            strip = pygame.Rect(rect.x + 14, rect.y, rect.w - 28, 3)
            pygame.draw.rect(surface, color, strip, border_radius=2)
            theme.draw_text(surface, label, 15, theme.TEXT_DIM, bold=True,
                            pos=(rect.centerx, rect.y + 24))
            return rect

        # 1. Meilleur score
        rect = card(0, theme.PERFECT, "MEILLEUR SCORE")
        theme.draw_text(surface, "-" if not played else str(stats["best_score"]), 42,
                        theme.PERFECT, bold=True, pos=(rect.centerx, rect.y + 62))
        detail = (f"{shorten(stats['best_score_title'], 16)} - diff. {stats['best_score_difficulty']}"
                  if played else "Joue une partie !")
        theme.draw_text(surface, detail, 16, theme.TEXT_DIM, pos=(rect.centerx, rect.y + 97))

        # 2. Precision moyenne, avec une jauge
        rect = card(1, theme.ACCENT_BLUE, "PRECISION MOYENNE")
        theme.draw_text(surface, format_accuracy(stats["average_accuracy"]), 42,
                        theme.ACCENT_BLUE, bold=True, pos=(rect.centerx, rect.y + 62))
        gauge = pygame.Rect(rect.centerx - 90, rect.y + 93, 180, 8)
        pygame.draw.rect(surface, (20, 12, 48), gauge, border_radius=4)
        ratio = clamp(stats["average_accuracy"] or 0.0, 0.0, 1.0)
        if ratio > 0:
            fill = pygame.Rect(gauge.x, gauge.y, max(8, int(gauge.w * ratio)), gauge.h)
            pygame.draw.rect(surface, theme.ACCENT_BLUE, fill, border_radius=4)

        # 3. Serie de jours
        rect = card(2, theme.ACCENT, "SERIE EN COURS")
        theme.draw_text(surface, days_text(s["streak"]), 42, theme.ACCENT, bold=True,
                        pos=(rect.centerx, rect.y + 62))
        theme.draw_text(surface, f"meilleure serie : {days_text(s['best_streak'])}", 16,
                        theme.TEXT_DIM, pos=(rect.centerx, rect.y + 97))

    def draw_lists(self, surface):
        """Deux panneaux : nom de la stat a gauche, valeur a droite."""
        from utils.stats import format_duration, format_relative

        stats, s = self.stats, self.summary
        played = stats["games"] > 0
        never = s["never_played"]
        favorite_games = stats["favorite_difficulty_games"]

        def value(number):
            return "-" if number is None else str(number)

        activity = (
            ("Parties jouees", str(stats["games"]), None),
            ("Temps de jeu", format_duration(stats["total_ms"]), None),
            ("Derniere partie", format_relative(stats["last_played"]), None),
            ("Meilleur combo", value(stats["best_combo"]), None),
            ("Records battus", str(s["records"]), None),
        )
        library = (
            ("Musiques", str(s["songs"]), None),
            ("Niveaux generes", str(s["levels"]),
             f"dont {never} jamais joue{plural(never)}" if never else None),
            ("Difficulte preferee", value(stats["favorite_difficulty"]),
             f"{favorite_games} partie{plural(favorite_games)}" if played else None),
            ("Difficulte moyenne",
             "-" if stats["average_difficulty"] is None else f"{stats['average_difficulty']:.0f}",
             None),
            ("Musique favorite",
             shorten(stats["favorite_song"], 16) if stats.get("favorite_song") else "-", None),
        )
        width = (ROW_W - HERO_GAP) // 2
        for index, (title, rows) in enumerate((("ACTIVITE", activity), ("BIBLIOTHEQUE", library))):
            rect = pygame.Rect(ROW_X + index * (width + HERO_GAP), LIST_TOP, width,
                               LIST_HEAD_H + len(rows) * LIST_ROW_H + 8)
            draw_soft_panel(surface, rect, theme.ACCENT_BLUE)
            theme.draw_text(surface, title, 16, theme.ACCENT_BLUE, bold=True,
                            anchor="midleft", pos=(rect.x + 20, rect.y + 26))
            for i, (label, text, note) in enumerate(rows):
                y = rect.y + LIST_HEAD_H + i * LIST_ROW_H
                pygame.draw.line(surface, (58, 48, 98), (rect.x + 20, y), (rect.right - 20, y), 1)
                middle = y + LIST_ROW_H // 2
                theme.draw_text(surface, label, 18, theme.TEXT_DIM, anchor="midleft",
                                pos=(rect.x + 20, middle))
                value_rect = theme.draw_text(surface, text, 20, theme.TEXT, bold=True,
                                             anchor="midright", pos=(rect.right - 20, middle))
                if note:
                    left = value_rect.left if value_rect is not None else rect.right - 60
                    theme.draw_text(surface, note, 15, theme.TEXT_DIM, anchor="midright",
                                    pos=(left - 10, middle))

    # ------------------------------------------------------ onglet Progression

    def draw_progress_tab(self, surface):
        """Calendrier et progression en haut ; notes, rangs et habitudes en bas."""
        if self.stats is None:
            return
        right_x = ROW_X + LEFT_W + 20
        right_w = ROW_X + ROW_W - right_x
        self.draw_calendar(surface, pygame.Rect(ROW_X, ROW1[0], LEFT_W, ROW1[1]))
        self.draw_progression(surface, pygame.Rect(right_x, ROW1[0], right_w, ROW1[1]))
        self.draw_notes(surface, pygame.Rect(ROW_X, ROW2[0], LEFT_W, ROW2[1]))
        self.draw_grades_and_habits(surface, pygame.Rect(right_x, ROW2[0], right_w, ROW2[1]))

    def panel_title(self, surface, rect, title):
        draw_soft_panel(surface, rect, theme.ACCENT_BLUE)
        theme.draw_text(surface, title, 16, theme.ACCENT_BLUE, bold=True,
                        anchor="midleft", pos=(rect.x + 20, rect.y + 24))

    def draw_calendar(self, surface, rect):
        """Une case par jour sur 12 semaines : plus elle est claire, plus on a joue."""
        self.panel_title(surface, rect, f"ACTIVITE - {CAL_WEEKS} DERNIERES SEMAINES")
        grid_x, grid_y = rect.x + 52, rect.y + 48
        for row, name in ((0, "Lun"), (2, "Mer"), (4, "Ven"), (6, "Dim")):
            theme.draw_text(surface, name, 13, theme.TEXT_DIM, anchor="midleft",
                            pos=(rect.x + 18, grid_y + row * CAL_STEP + CAL_CELL // 2))
        today = date_today()
        for col, column in enumerate(self.progress.get("calendar", [])):
            for row, cell in enumerate(column):
                if cell is None:
                    continue
                day, count = cell
                box = pygame.Rect(grid_x + col * CAL_STEP, grid_y + row * CAL_STEP,
                                  CAL_CELL, CAL_CELL)
                pygame.draw.rect(surface, activity_color(count), box, border_radius=4)
                if day == today:
                    pygame.draw.rect(surface, theme.TEXT, box, 1, border_radius=4)

        # A droite de la grille : le total et la legende
        info_x = grid_x + CAL_WEEKS * CAL_STEP + 18
        days = self.progress.get("days_played", 0)
        theme.draw_text(surface, str(days), 34, theme.TEXT, bold=True, anchor="midleft",
                        pos=(info_x, rect.y + 78))
        theme.draw_text(surface, f"jour{plural(days)} joue{plural(days)}", 15, theme.TEXT_DIM,
                        anchor="midleft", pos=(info_x, rect.y + 108))
        # Legende : 5 cases de la moins claire a la plus claire
        legend_y = rect.bottom - 46
        for i, count in enumerate((0, 1, 2, 3, 5)):
            box = pygame.Rect(info_x + i * 16, legend_y, 13, 13)
            pygame.draw.rect(surface, activity_color(count), box, border_radius=3)
        theme.draw_text(surface, "moins  ->  plus", 12, theme.TEXT_DIM, anchor="midleft",
                        pos=(info_x, legend_y + 28))

    def draw_progression(self, surface, rect):
        """Precision moyenne des premieres parties comparee aux dernieres."""
        self.panel_title(surface, rect, "PROGRESSION")
        data = self.progress.get("progression")
        if data is None:
            theme.draw_text(surface, "Joue au moins 4 parties", 17, theme.TEXT_DIM,
                            pos=(rect.centerx, rect.centery - 2))
            theme.draw_text(surface, "pour voir ta progression.", 17, theme.TEXT_DIM,
                            pos=(rect.centerx, rect.centery + 22))
            return
        left_x, right_x = rect.x + rect.w * 0.27, rect.x + rect.w * 0.73
        theme.draw_text(surface, "Debut", 15, theme.TEXT_DIM, pos=(left_x, rect.y + 60))
        theme.draw_text(surface, "Maintenant", 15, theme.TEXT_DIM, pos=(right_x, rect.y + 60))
        theme.draw_text(surface, f"{data['first_accuracy'] * 100:.0f} %", 32, theme.TEXT_DIM,
                        bold=True, pos=(left_x, rect.y + 94))
        theme.draw_text(surface, f"{data['last_accuracy'] * 100:.0f} %", 32, theme.TEXT,
                        bold=True, pos=(right_x, rect.y + 94))
        draw_arrow_right(surface, rect.centerx, rect.y + 94, theme.TEXT_DIM)

        gain = round((data["last_accuracy"] - data["first_accuracy"]) * 100)
        color = theme.VALID if gain >= 0 else theme.INVALID
        sign = "+" if gain >= 0 else ""
        theme.draw_text(surface, f"{sign}{gain} point{plural(abs(gain))} de precision", 18,
                        color, bold=True, pos=(rect.centerx, rect.y + 138))
        theme.draw_text(
            surface,
            f"Score moyen : {data['first_score']:.0f}  ->  {data['last_score']:.0f}",
            15, theme.TEXT_DIM, pos=(rect.centerx, rect.y + 166),
        )
        sample = data["sample"]
        theme.draw_text(surface, f"({sample} premiere{plural(sample)} et {sample} derniere"
                        f"{plural(sample)} parties)", 13, theme.TEXT_DIM,
                        pos=(rect.centerx, rect.bottom - 18))

    def draw_notes(self, surface, rect):
        """Total des notes, taux de perfect et full combos."""
        from utils.stats import format_accuracy, perfect_rate

        stats = self.stats
        self.panel_title(surface, rect, "NOTES")
        detailed = stats["detailed_games"] > 0
        full = stats["full_combos"]
        rows = (
            ("Notes touchees", str(stats["total_hits"]) if detailed else "-", None),
            ("Notes ratees", str(stats["total_miss"]) if detailed else "-", None),
            ("Taux de perfect",
             format_accuracy(perfect_rate(stats["total_perfect"], stats["total_hits"])),
             f"{stats['total_perfect']} perfect" if detailed else None),
            ("Full combos", str(full) if detailed else "-",
             "parties sans note ratee" if detailed else None),
        )
        draw_rows(surface, rect, rows, top=48, height=42)
        if stats["games"] > stats["detailed_games"]:
            # Les parties d'avant la mise a jour n'ont pas ce detail
            theme.draw_text(
                surface,
                f"Detail disponible pour {stats['detailed_games']} partie"
                f"{plural(stats['detailed_games'])} sur {stats['games']}",
                13, theme.TEXT_DIM, pos=(rect.centerx, rect.bottom - 16),
            )

    def draw_grades_and_habits(self, surface, rect):
        """Nombre de parties par rang, puis artiste et moment preferes."""
        self.panel_title(surface, rect, "RANGS ET HABITUDES")
        grades = self.progress.get("grades", {})
        tile_w = (rect.w - 40 - 4 * 8) // 5
        for i, letter in enumerate(("S", "A", "B", "C", "D")):
            tile = pygame.Rect(rect.x + 20 + i * (tile_w + 8), rect.y + 44, tile_w, 62)
            color = GRADE_COLORS[letter]
            count = grades.get(letter, 0)
            pygame.draw.rect(surface, theme.scale_color(color, 0.22 if count else 0.1), tile,
                             border_radius=10)
            pygame.draw.rect(surface, theme.scale_color(color, 0.8 if count else 0.35), tile, 1,
                             border_radius=10)
            theme.draw_text(surface, letter, 24, color if count else theme.TEXT_DIM, bold=True,
                            pos=(tile.centerx, tile.y + 22))
            theme.draw_text(surface, str(count), 15, theme.TEXT if count else theme.TEXT_DIM,
                            pos=(tile.centerx, tile.y + 47))

        stats = self.stats
        moment = self.progress.get("moment")
        rows = (
            ("Artiste favori",
             shorten(stats["favorite_artist"], 12) if stats.get("favorite_artist") else "-",
             None),
            ("Tu joues surtout", moment[0] if moment else "-", None),
        )
        draw_rows(surface, rect, rows, top=122, height=44)
    # --------------------------------------------------------- onglet Niveaux

    def row_rect(self, key, y, h):
        """Rectangle d'une ligne a l'ecran : chaque etage est decale vers la droite."""
        depth = {"song": 0, "level": 1, "graph": 2, "score": 2}[key[0]]
        x = ROW_X + depth * INDENT
        return pygame.Rect(x, int(VIEW_TOP + y - self.scroll), ROW_W - depth * INDENT, h)

    def draw_levels_tab(self, surface):
        if not self.songs:
            if not self.message:
                theme.draw_text(surface, "Aucun niveau genere pour l'instant.", 24,
                                theme.WARNING, pos=(WIDTH // 2, VIEW_TOP + 120))
                theme.draw_text(surface, "Utilise 'Generer un niveau' depuis le menu.", 18,
                                theme.TEXT_DIM, pos=(WIDTH // 2, VIEW_TOP + 155))
            return
        rows, _ = self.layout()
        mouse = pygame.mouse.get_pos()
        surface.set_clip(pygame.Rect(0, VIEW_TOP - 6, WIDTH, VIEW_BOTTOM - VIEW_TOP + 12))
        for key, y, h in rows:
            rect = self.row_rect(key, y, h)
            if rect.bottom < VIEW_TOP - 10 or rect.top > VIEW_BOTTOM + 10:
                continue
            if key[0] == "graph":
                self.draw_graph(surface, rect)
                continue
            if key[0] == "score":
                self.draw_score_row(surface, key[3], rect)
                continue
            selected = key == self.cursor
            hovered = rect.collidepoint(mouse) and VIEW_TOP <= mouse[1] <= VIEW_BOTTOM
            intensity = 1.0 if selected else (0.6 if hovered else 0.0)
            if key[0] == "song":
                self.draw_song_row(surface, key[1], rect, intensity)
            else:
                self.draw_level_row(surface, key[1], key[2], rect, intensity)
        surface.set_clip(None)

    def draw_song_row(self, surface, i, rect, intensity):
        """Etage 1 : la musique, avec le resume de tous ses niveaux."""
        song = self.songs[i]
        theme.draw_panel(surface, rect, theme.ACCENT, intensity)
        theme.draw_text(surface, shorten(song["title"]), 24, anchor="topleft",
                        pos=(rect.x + 18, rect.y + 6))
        count = len(song["levels"])
        info = (f"{count} niveau{'x' if count > 1 else ''} - "
                f"{song['games']} partie{plural(song['games'])}")
        if song.get("artist"):
            info = f"{shorten(song['artist'], 24)}  -  {info}"
        theme.draw_text(surface, info, 16, theme.TEXT_DIM, anchor="topleft",
                        pos=(rect.x + 18, rect.y + 36))
        if song["best_score"] is not None:
            theme.draw_text(surface, f"Record {song['best_score']} pts", 22, theme.PERFECT,
                            bold=True, anchor="midright", pos=(rect.right - 50, rect.centery))
        else:
            theme.draw_text(surface, "Jamais jouee", 18, theme.TEXT_DIM,
                            anchor="midright", pos=(rect.right - 50, rect.centery))
        mark = "v" if self.expanded_song == i else ">"
        theme.draw_text(surface, mark, 24, theme.TEXT_DIM, anchor="midright",
                        pos=(rect.right - 18, rect.centery), bold=True)

    def draw_level_row(self, surface, i, j, rect, intensity):
        """Etage 2 : un niveau de difficulte de la musique."""
        from utils.stats import format_accuracy

        level = self.songs[i]["levels"][j]
        theme.draw_panel(surface, rect, theme.ACCENT_BLUE, intensity)
        difficulty = level["difficulty"]
        theme.draw_text(surface, f"Difficulte {difficulty}", 20, anchor="midleft",
                        pos=(rect.x + 18, rect.centery))
        draw_difficulty_bar(surface, rect.x + 170, rect.centery, difficulty)

        games = level["games"]
        if games == 0:
            theme.draw_text(surface, "Jamais joue", 18, theme.TEXT_DIM,
                            anchor="midright", pos=(rect.right - 50, rect.centery))
            return
        theme.draw_text(surface, f"{games} partie{plural(games)}", 18, theme.TEXT_DIM,
                        anchor="midleft", pos=(rect.x + 330, rect.centery))
        theme.draw_text(surface, f"{level['best_score']} pts", 20, theme.PERFECT, bold=True,
                        anchor="midright", pos=(rect.right - 130, rect.centery))
        theme.draw_text(surface, format_accuracy(level["best_accuracy"]), 18,
                        anchor="midright", pos=(rect.right - 50, rect.centery))
        mark = "v" if self.expanded_level == (i, j) else ">"
        theme.draw_text(surface, mark, 20, theme.TEXT_DIM, anchor="midright",
                        pos=(rect.right - 18, rect.centery), bold=True)

    def draw_graph(self, surface, rect):
        """Etage 3 : la courbe des scores du niveau, partie apres partie.

        Les points jaunes sont les parties ou le record a ete battu.
        """
        from utils.stats import record_flags

        theme.draw_panel(surface, rect, theme.ACCENT_BLUE, 0.1, alpha=150)
        games = len(self.history)
        theme.draw_text(surface, f"PROGRESSION - {games} partie{plural(games)}", 15,
                        theme.TEXT_DIM, bold=True, anchor="topleft", pos=(rect.x + 16, rect.y + 10))
        if games < 2:
            theme.draw_text(surface, "Joue une autre partie pour voir ta progression.", 17,
                            theme.TEXT_DIM, pos=(rect.centerx, rect.centery + 10))
            return

        scores = [game["score"] for game in self.history]
        records = record_flags(self.history)
        low, high = min(scores), max(scores)
        plot = pygame.Rect(rect.x + 80, rect.y + 36, rect.w - 110, rect.h - 52)

        # Axe vertical : score maximum en haut, minimum en bas.
        theme.draw_text(surface, str(high), 14, theme.TEXT_DIM, anchor="midright",
                        pos=(plot.x - 10, plot.top))
        theme.draw_text(surface, str(low), 14, theme.TEXT_DIM, anchor="midright",
                        pos=(plot.x - 10, plot.bottom))
        pygame.draw.line(surface, (70, 60, 110), plot.topleft, plot.bottomleft, 1)
        pygame.draw.line(surface, (70, 60, 110), plot.bottomleft, plot.bottomright, 1)

        points = []
        for index, score in enumerate(scores):
            x = plot.x + plot.w * index / (games - 1)
            ratio = 0.5 if high == low else (score - low) / (high - low)
            points.append((int(x), int(plot.bottom - ratio * plot.h)))
        pygame.draw.lines(surface, theme.ACCENT_BLUE, False, points, 3)
        for point, is_record in zip(points, records):
            color = theme.PERFECT if is_record else theme.ACCENT_BLUE
            pygame.draw.circle(surface, color, point, 6 if is_record else 4)

        legend = pygame.Rect(rect.right - 190, rect.y + 10, 0, 0)
        pygame.draw.circle(surface, theme.PERFECT, (legend.x, legend.y + 9), 5)
        theme.draw_text(surface, "record battu", 14, theme.TEXT_DIM, anchor="midleft",
                        pos=(legend.x + 12, legend.y + 9))

    def draw_score_row(self, surface, k, rect):
        """Etage 3 : une des meilleures parties jouees sur ce niveau."""
        from utils.stats import format_accuracy, format_date

        row = self.top_scores[k]
        theme.draw_panel(surface, rect, theme.ACCENT_BLUE, 0.0, alpha=130)
        color = theme.PERFECT if k == 0 else theme.TEXT
        y = rect.centery
        theme.draw_text(surface, f"{k + 1}.", 17, color, bold=True, anchor="midleft",
                        pos=(rect.x + 16, y))
        theme.draw_text(surface, f"{row['score']} pts", 17, color, bold=k == 0,
                        anchor="midleft", pos=(rect.x + 56, y))
        theme.draw_text(surface, format_accuracy(row["accuracy"]), 17, anchor="midleft",
                        pos=(rect.x + 200, y))
        theme.draw_text(surface, f"combo {row['max_combo']}", 17, theme.TEXT_DIM,
                        anchor="midleft", pos=(rect.x + 290, y))
        # detail de la partie (enregistre depuis la version 3 de la base)
        if row.get("miss") is not None:
            if row["miss"] == 0 and (row.get("hits") or 0) > 0:
                theme.draw_text(surface, "FULL COMBO", 15, theme.PERFECT, bold=True,
                                anchor="midleft", pos=(rect.x + 400, y))
            else:
                theme.draw_text(surface, f"{row['miss']} ratee{plural(row['miss'])}", 16,
                                theme.INVALID, anchor="midleft", pos=(rect.x + 400, y))
        theme.draw_text(surface, format_date(row["played_at"]), 16, theme.TEXT_DIM,
                        anchor="midright", pos=(rect.right - 16, y))


def draw_difficulty_bar(surface, x, center_y, difficulty):
    """Petite barre de couleur : bleu = facile, rose = difficile (comme la liste des musiques)."""
    bar = pygame.Rect(x, center_y - 5, 140, 10)
    pygame.draw.rect(surface, (15, 5, 40), bar, border_radius=5)
    ratio = clamp(difficulty / 100.0, 0.0, 1.0)
    fill = pygame.Rect(bar.x, bar.y, int(bar.w * ratio), bar.h)
    color = (int(lerp(70, 255, ratio)), int(lerp(220, 60, ratio)), int(lerp(255, 120, ratio)))
    if fill.w > 0:
        pygame.draw.rect(surface, color, fill, border_radius=5)


def draw_soft_panel(surface, rect, color, glow=0.0, alpha=175):
    """Panneau sombre et uni (sans reflet) : le texte s'y lit plus facilement."""
    tmp = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(tmp, (*theme.PANEL, alpha), tmp.get_rect(), border_radius=14)
    surface.blit(tmp, rect.topleft)
    theme.draw_glow_rect(surface, rect, theme.scale_color(color, 0.7), glow,
                         radius=14, width=1)


def date_today():
    from datetime import date

    return date.today()


def activity_color(count):
    """Couleur d'une case du calendrier selon le nombre de parties ce jour-la."""
    if count <= 0:
        return (32, 24, 62)
    level = min(count, 4) / 4.0
    return theme.mix(theme.scale_color(theme.ACCENT_BLUE, 0.45), theme.ACCENT, level)


def draw_arrow_right(surface, x, y, color):
    pygame.draw.line(surface, color, (x - 16, y), (x + 10, y), 3)
    pygame.draw.polygon(surface, color, [(x + 16, y), (x + 6, y - 7), (x + 6, y + 7)])


def draw_rows(surface, rect, rows, top, height):
    """Lignes 'nom a gauche, valeur a droite' (avec une precision grise facultative)."""
    for i, (label, text, note) in enumerate(rows):
        y = rect.y + top + i * height
        pygame.draw.line(surface, (58, 48, 98), (rect.x + 20, y), (rect.right - 20, y), 1)
        middle = y + height // 2
        theme.draw_text(surface, label, 17, theme.TEXT_DIM, anchor="midleft",
                        pos=(rect.x + 20, middle))
        value = theme.draw_text(surface, text, 19, theme.TEXT, bold=True, anchor="midright",
                                pos=(rect.right - 20, middle))
        if note:
            left = value.left if value is not None else rect.right - 60
            theme.draw_text(surface, note, 14, theme.TEXT_DIM, anchor="midright",
                            pos=(left - 10, middle))


# Couleur de chaque rang (comme sur l'ecran de resultats)
GRADE_COLORS = {
    "S": theme.PERFECT,
    "A": theme.VALID,
    "B": theme.ACCENT_BLUE,
    "C": theme.WARNING,
    "D": theme.INVALID,
}


def days_text(count):
    return f"{count} jour{plural(count)}"


def plural(count):
    return "s" if count > 1 else ""


def shorten(text, limit=TITLE_MAX):
    """Coupe les titres trop longs pour qu'ils tiennent dans la ligne."""
    text = text or ""
    return text if len(text) <= limit else text[: limit - 3] + "..."
