import pygame

from app.ui import theme
from utils.mathutil import clamp


def _draw_arrow(surface, cx, cy, direction, color, size=7):
    if direction == "right":
        points = [(cx - size, cy - size), (cx + size, cy), (cx - size, cy + size)]
    elif direction == "left":
        points = [(cx + size, cy - size), (cx - size, cy), (cx + size, cy + size)]
    elif direction == "down":
        points = [(cx - size, cy - size), (cx + size, cy - size), (cx, cy + size)]
    else:
        points = [(cx - size, cy + size), (cx + size, cy + size), (cx, cy - size)]
    pygame.draw.polygon(surface, color, points)


class Button:
    def __init__(self, label, center_x, y, width=340, height=56,
                 color=theme.ACCENT, arrow=None):
        self.label = label
        self.rect = pygame.Rect(0, 0, width, height)
        self.rect.centerx = center_x
        self.rect.y = y
        self.color = color
        self.arrow = arrow
        self.glow = 0.0
        self.enabled = True

    def update(self, dt, selected=False):
        hovered = self.enabled and self.rect.collidepoint(pygame.mouse.get_pos())
        target = 1.0 if (hovered or selected) else 0.0
        self.glow += (target - self.glow) * min(1.0, dt * 12.0)

    def hit(self, pos):
        return self.enabled and self.rect.collidepoint(pos)

    def draw(self, surface):
        color = self.color if self.enabled else (110, 100, 130)
        theme.draw_panel(surface, self.rect, color, self.glow)
        theme.draw_text(
            surface, self.label, 26,
            theme.TEXT if self.enabled else (150, 140, 170),
            anchor="center", pos=self.rect.center,
        )
        if self.arrow:
            _draw_arrow(surface, self.rect.right - 28, self.rect.centery,
                        self.arrow, color)


class Slider:
    def __init__(self, rect, minimum, maximum, value, color=theme.ACCENT_BLUE):
        self.rect = pygame.Rect(rect)
        self.minimum = minimum
        self.maximum = maximum
        self.value = value
        self.color = color
        self.dragging = False

    def _set_from_x(self, x):
        ratio = clamp((x - self.rect.x) / max(1, self.rect.w), 0.0, 1.0)
        self.value = int(round(self.minimum + ratio * (self.maximum - self.minimum)))

    def handle_event(self, event):
        """Retourne True si la valeur a change."""
        hit_rect = self.rect.inflate(16, 28)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if hit_rect.collidepoint(event.pos):
                self.dragging = True
                old = self.value
                self._set_from_x(event.pos[0])
                return self.value != old
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.dragging = False
        elif event.type == pygame.MOUSEMOTION and self.dragging:
            old = self.value
            self._set_from_x(event.pos[0])
            return self.value != old
        return False

    def draw(self, surface):
        track = self.rect
        pygame.draw.rect(surface, (15, 5, 40), track, border_radius=6)
        span = max(1, self.maximum - self.minimum)
        ratio = (self.value - self.minimum) / span
        fill = pygame.Rect(track.x, track.y, int(track.w * ratio), track.h)
        if fill.w > 0:
            pygame.draw.rect(surface, self.color, fill, border_radius=6)
        pygame.draw.rect(surface, theme.TEXT, track, 1, border_radius=6)
        knob = pygame.Rect(0, 0, 16, track.h + 12)
        knob.center = (track.x + int(track.w * ratio), track.centery)
        theme.draw_glow_rect(surface, knob, self.color, 1.0, radius=6)
        pygame.draw.rect(surface, theme.TEXT, knob, border_radius=6)
