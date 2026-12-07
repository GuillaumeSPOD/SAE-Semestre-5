import pygame

from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH
from app.ui.widgets import Button


class ResultsScene(Scene):
    pos = None

    def __init__(self, manager):
        super().__init__(manager)
        cx = WIDTH // 2
        self.b_replay = Button("Rejouer", cx, 500)
        self.b_menu = Button("Menu principal", cx, 570)
        self.b_quit = Button("Quitter la partie", cx, 570)

    def on_enter(self):
        mp = self.manager.mp
        if mp.active and mp.session is not None and not mp.finish_sent:
            score = self.manager.scenes["gameplay"].score
            mp.session.send("finish", score.value(), score.accuracy(), score.max_combo)
            mp.finish_sent = True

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
        if self.manager.mp.active:
            self.b_quit.update(dt, True)
        else:
            self.b_replay.update(dt, True)
            self.b_menu.update(dt)

    def draw(self, surface):
        mp = self.manager.mp
        level = self.state.current_level or {}
        theme.draw_title(surface, "NIVEAU TERMINE", 80, size=56)
        theme.draw_text(surface, str(level.get("name", "")), 24, theme.TEXT_DIM,
                        pos=(WIDTH // 2, 145))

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
            theme.draw_text(surface, f"Score : {score.value()}", 44, bold=True,
                            pos=(WIDTH // 2, 225), shadow=True)
            theme.draw_text(surface, f"Notes touchees : {score.hits}", 24, pos=(WIDTH // 2, 290))
            theme.draw_text(surface, f"Perfect : {score.perfect}", 24, theme.PERFECT,
                            pos=(WIDTH // 2, 330))
            theme.draw_text(surface, f"Combo max : {score.max_combo}", 24, pos=(WIDTH // 2, 370))
            theme.draw_text(surface, f"Notes ratees : {score.miss}", 24, theme.INVALID,
                            pos=(WIDTH // 2, 410))
            self.b_replay.draw(surface)
            self.b_menu.draw(surface)
