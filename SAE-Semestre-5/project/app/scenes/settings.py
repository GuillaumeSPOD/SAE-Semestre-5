import pygame

from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from app.ui.widgets import Slider
from gameplay.track import LANE_COLORS

ROW_W = 580
ROW_H = 42
ROW_Y0 = 135
ROW_STEP = 50
ROW_COUNT = 9
IDX_VOLUME = 0
IDX_RESET = 5
IDX_HOLD = 6
IDX_SHOW = 7
IDX_BACK = 8


class SettingsScene(Scene):
    pos = (-1, 0)

    def __init__(self, manager):
        super().__init__(manager)
        self.index = 0
        self.waiting = None
        self.glow = [0.0] * ROW_COUNT
        x = WIDTH // 2 - ROW_W // 2
        self.row_x = x
        self.slider = Slider(
            (x + 250, ROW_Y0 + ROW_H // 2 - 6, 240, 12), 0, 100,
            int(self.state.music_volume * 100),
        )

    def row_rect(self, i):
        return pygame.Rect(self.row_x, ROW_Y0 + i * ROW_STEP, ROW_W, ROW_H)

    def on_enter(self):
        self.index = 0
        self.waiting = None
        self.slider.value = int(round(self.state.music_volume * 100))

    def on_exit(self):
        self.slider.dragging = False

    def toggle(self, index):
        if index == IDX_HOLD:
            self.state.hold_to_reset = not self.state.hold_to_reset
        else:
            self.state.show_key_below_row = not self.state.show_key_below_row
        self.state.save()

    def activate(self, index):
        if 1 <= index <= 4:
            self.waiting = index - 1
        elif index == IDX_RESET:
            self.waiting = 4
        elif index in (IDX_HOLD, IDX_SHOW):
            self.toggle(index)
        elif index == IDX_BACK:
            self.manager.go("main_menu")

    def handle_event(self, event):
        if self.waiting is not None:
            if event.type == pygame.KEYDOWN:
                if event.key != pygame.K_ESCAPE:
                    self.state.assign_keybind(self.waiting, event.key)
                self.waiting = None
            return

        if self.slider.handle_event(event):
            self.state.set_volume(self.slider.value / 100.0)
            self.index = IDX_VOLUME
            return

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.manager.go("main_menu")
            elif event.key == pygame.K_UP:
                self.index = (self.index - 1) % ROW_COUNT
            elif event.key == pygame.K_DOWN:
                self.index = (self.index + 1) % ROW_COUNT
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                direction = -1 if event.key == pygame.K_LEFT else 1
                if self.index == IDX_VOLUME:
                    self.state.set_volume(self.state.music_volume + direction * 0.1)
                    self.slider.value = int(round(self.state.music_volume * 100))
                elif self.index in (IDX_HOLD, IDX_SHOW):
                    self.toggle(self.index)
            elif event.key == pygame.K_RETURN:
                self.activate(self.index)

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i in range(ROW_COUNT):
                if self.row_rect(i).collidepoint(event.pos):
                    self.index = i
                    if i != IDX_VOLUME:
                        self.activate(i)
                    break

    def update(self, dt):
        mouse = pygame.mouse.get_pos()
        for i in range(ROW_COUNT):
            hovered = self.waiting is None and self.row_rect(i).collidepoint(mouse)
            target = 1.0 if (hovered or i == self.index) else 0.0
            self.glow[i] += (target - self.glow[i]) * min(1.0, dt * 12.0)

    def draw(self, surface):
        theme.draw_title(surface, "PARAMETRES", 70, size=56)

        for i in range(ROW_COUNT):
            rect = self.row_rect(i)
            color = theme.ACCENT
            if 1 <= i <= 4:
                color = LANE_COLORS[i - 1]
            theme.draw_panel(surface, rect, color, self.glow[i])

        left = lambda r: (r.x + 18, r.centery)
        right = lambda r: (r.right - 18, r.centery)

        r = self.row_rect(IDX_VOLUME)
        theme.draw_text(surface, "Volume", 20, anchor="midleft", pos=left(r))
        self.slider.draw(surface)
        theme.draw_text(surface, f"{self.slider.value} %", 18, theme.TEXT_DIM,
                        anchor="midright", pos=right(r))

        for lane in range(4):
            r = self.row_rect(1 + lane)
            theme.draw_text(surface, f"Colonne {lane + 1}", 20,
                            LANE_COLORS[lane], anchor="midleft", pos=left(r))
            theme.draw_text(surface, self.state.lane_keys[lane].upper(), 24,
                            anchor="midright", pos=right(r), bold=True)

        r = self.row_rect(IDX_RESET)
        theme.draw_text(surface, "Recommencer", 20, anchor="midleft", pos=left(r))
        theme.draw_text(surface, self.state.reset_key.upper(), 24, theme.WARNING,
                        anchor="midright", pos=right(r), bold=True)

        for idx, label, value in (
            (IDX_HOLD, "Maintenir pour recommencer", self.state.hold_to_reset),
            (IDX_SHOW, "Afficher les touches sous les pistes", self.state.show_key_below_row),
        ):
            r = self.row_rect(idx)
            theme.draw_text(surface, label, 20, anchor="midleft", pos=left(r))
            theme.draw_text(surface, "ON" if value else "OFF", 22,
                            theme.VALID if value else theme.INVALID,
                            anchor="midright", pos=right(r), bold=True)

        r = self.row_rect(IDX_BACK)
        theme.draw_text(surface, "Retour", 22, anchor="center", pos=r.center)

        theme.draw_text(surface, "Haut/Bas : choisir | Entree : modifier | Echap : retour",
                        18, theme.TEXT_DIM, pos=(WIDTH // 2, HEIGHT - 30))

        if self.waiting is not None:
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((5, 0, 20, 200))
            surface.blit(overlay, (0, 0))
            theme.draw_text(surface, "Appuyez sur une touche", 38, theme.PERFECT,
                            bold=True, pos=(WIDTH // 2, HEIGHT // 2 - 20))
            theme.draw_text(surface, "Echap pour annuler", 20, theme.TEXT_DIM,
                            pos=(WIDTH // 2, HEIGHT // 2 + 30))
