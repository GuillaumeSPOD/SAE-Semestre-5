import numpy as np
import pygame

from utils.mathutil import clamp

WIDTH = 1000
HEIGHT = 700

TEXT = (255, 255, 255)
TEXT_DIM = (205, 190, 235)
PANEL = (22, 8, 54)
ACCENT = (255, 60, 200)
ACCENT_BLUE = (70, 200, 255)
VALID = (90, 235, 140)
INVALID = (255, 90, 100)
WARNING = (255, 215, 90)
PERFECT = (255, 230, 50)

BG_MARGIN = 300

_fonts = {}
_background = None


def get_font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        _fonts[key] = pygame.font.SysFont("arial", size, bold=bold)
    return _fonts[key]


def _build_background():
    width = WIDTH + 2 * BG_MARGIN
    height = HEIGHT + 2 * BG_MARGIN
    sw, sh = 100, 70
    xs = np.linspace(0.0, 1.0, sw)[:, None]
    ys = np.linspace(0.0, 1.0, sh)[None, :]
    t = ((1.0 - xs) + ys) / 2.0
    stops = [(0, 10, 70), (110, 0, 170), (225, 0, 175)]
    array = np.zeros((sw, sh, 3), dtype=np.float32)
    for channel in range(3):
        array[:, :, channel] = np.interp(
            t, [0.0, 0.5, 1.0], [stop[channel] for stop in stops]
        )
    small = pygame.surfarray.make_surface(array.astype(np.uint8))
    return pygame.transform.smoothscale(small, (width, height))


def draw_background(surface, off_x=0.0, off_y=0.0):
    global _background
    if _background is None:
        _background = _build_background()
    off_x = clamp(off_x, -BG_MARGIN, BG_MARGIN)
    off_y = clamp(off_y, -BG_MARGIN, BG_MARGIN)
    surface.blit(_background, (-BG_MARGIN - off_x, -BG_MARGIN - off_y))


def draw_text(surface, text, size, color=TEXT, bold=False,
              anchor="center", pos=(0, 0), shadow=False):
    font = get_font(size, bold)
    if shadow:
        shade = font.render(text, True, (10, 5, 40))
        rect = shade.get_rect(**{anchor: (pos[0] + 2, pos[1] + 3)})
        surface.blit(shade, rect)
    image = font.render(text, True, color)
    rect = image.get_rect(**{anchor: pos})
    surface.blit(image, rect)
    return rect


def draw_title(surface, text, center_y, size=72):
    font = get_font(size, True)
    base = font.render(text, True, (245, 245, 245))
    outline = font.render(text, True, (190, 10, 120))
    shade = font.render(text, True, (15, 10, 90))
    x = WIDTH // 2 - base.get_width() // 2
    y = int(center_y - base.get_height() // 2)
    surface.blit(shade, (x + 6, y + 8))
    steps = (-3, -2, 0, 2, 3)
    for dx in steps:
        for dy in steps:
            if dx or dy:
                surface.blit(outline, (x + dx, y + dy))
    surface.blit(base, (x, y))


def draw_glow_rect(surface, rect, color, intensity, radius=12, width=2):
    pad = 10
    tmp = pygame.Surface((rect.w + 2 * pad, rect.h + 2 * pad), pygame.SRCALPHA)
    for i in range(pad, 0, -2):
        alpha = int(clamp(intensity, 0.0, 1.0) * 80 * (1 - i / pad))
        glow_rect = pygame.Rect(pad - i, pad - i, rect.w + 2 * i, rect.h + 2 * i)
        pygame.draw.rect(tmp, (*color, alpha), glow_rect, 2,
                         border_radius=radius + i)
    pygame.draw.rect(tmp, (*color, 255), (pad, pad, rect.w, rect.h), width,
                     border_radius=radius)
    surface.blit(tmp, (rect.x - pad, rect.y - pad))


def draw_panel(surface, rect, color=ACCENT, intensity=0.3, alpha=190):
    tmp = pygame.Surface(rect.size, pygame.SRCALPHA)
    fill = tuple(int(PANEL[i] + (color[i] - PANEL[i]) * intensity * 0.3)
                 for i in range(3))
    pygame.draw.rect(tmp, (*fill, alpha), tmp.get_rect(), border_radius=12)
    surface.blit(tmp, rect.topleft)
    border = tuple(int(color[i] + (255 - color[i]) * intensity * 0.5)
                   for i in range(3))
    draw_glow_rect(surface, rect, border, 0.2 + 0.8 * intensity)
