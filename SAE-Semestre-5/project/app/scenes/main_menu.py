import math

import pygame

from app import audio
from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from app.ui.widgets import Button

ENTRIES = (
    ("Solo", "song_select", "right"),
    ("Multijoueur", "mp_setup", "down"),
    ("Generer un niveau", "generate", "up"),
    ("Statistiques", "stats", "up_left"),
    ("Parametres", "settings", "left"),
    ("Quitter", None, None),
)


class MainMenuScene(Scene):
    pos = (0, 0)

    def __init__(self, manager):
        super().__init__(manager)
        self.index = 0
        self.time = 0.0
        self.buttons = [
            Button(label, WIDTH // 2, 230 + i * 64, arrow=arrow)
            for i, (label, _, arrow) in enumerate(ENTRIES)
        ]

    def activate(self, index):
        audio.play_sfx("click")
        target = ENTRIES[index][1]
        if target is None:
            self.manager.running = False
            return
        if target == "mp_setup":
            self.manager.mp.error = ""
        if target == "generate":
            self.manager.scenes["generate"].open_for("main_menu")
        self.manager.go(target)

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_w, pygame.K_z):
                self.index = (self.index - 1) % len(ENTRIES)
            elif event.key in (pygame.K_DOWN, pygame.K_s):
                self.index = (self.index + 1) % len(ENTRIES)
            elif event.key == pygame.K_RETURN:
                self.activate(self.index)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i, button in enumerate(self.buttons):
                if button.hit(event.pos):
                    self.index = i
                    self.activate(i)
                    break

    def update(self, dt):
        self.time += dt
        for i, button in enumerate(self.buttons):
            button.update(dt, selected=(i == self.index))

    def draw(self, surface):
        bob = math.sin(self.time * 1.6) * 4
        theme.draw_title(surface, "BEATFORGE", 110 + bob, size=84)
        theme.draw_text(surface, "Jeu de rythme - 4 pistes", 22, theme.TEXT_DIM,
                        pos=(WIDTH // 2, 190), shadow=True)
        for button in self.buttons:
            button.draw(surface)
        theme.draw_text(surface, "Haut/Bas : choisir | Entree : valider | souris",
                        18, theme.TEXT_DIM, pos=(WIDTH // 2, HEIGHT - 35))
