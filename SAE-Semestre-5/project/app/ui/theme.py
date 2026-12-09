"""Theme visuel de BeatForge : couleurs, polices, fond anime, panneaux.

Seul l'aspect graphique est gere ici : aucune logique de jeu.
"""

import math
import random

import numpy as np
import pygame

from utils.mathutil import clamp, lerp

WIDTH = 1000
HEIGHT = 700

TEXT = (255, 255, 255)
TEXT_DIM = (190, 182, 228)
PANEL = (14, 9, 36)
ACCENT = (255, 64, 196)
ACCENT_BLUE = (64, 212, 255)
VALID = (88, 240, 150)
INVALID = (255, 84, 112)
WARNING = (255, 208, 92)
PERFECT = (255, 226, 72)

BG_MARGIN = 300

# Polices modernes disponibles sous Windows, avec repli sur arial.
FONT_NAMES = "bahnschrift,segoeui,trebuchetms,arial"

_fonts = {}
_background = None
_bg_orbs = None
_bg_particles = None
_bg_grid = None
_bg_grid_layer = None
_title_cache = {}
_shine_cache = {}
_glow_cache = {}


# --------------------------------------------------------------------------
# Outils
# --------------------------------------------------------------------------

def mix(a, b, t):
    t = clamp(t, 0.0, 1.0)
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def scale_color(color, factor):
    return tuple(int(clamp(c * factor, 0, 255)) for c in color[:3])


def optimize(surface):
    """Convertit une surface au format de l'ecran (blits beaucoup plus rapides)."""
    try:
        if surface.get_flags() & pygame.SRCALPHA:
            return surface.convert_alpha()
        return surface.convert()
    except pygame.error:
        return surface


def get_font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        _fonts[key] = pygame.font.SysFont(FONT_NAMES, size, bold=bold)
    return _fonts[key]


def make_glow_sprite(radius, color, power=2.0, strength=1.0):
    """Halo radial (surface RGB sur fond noir, a blitter en BLEND_ADD)."""
    key = (radius, tuple(color), power, strength)
    sprite = _glow_cache.get(key)
    if sprite is not None:
        return sprite
    size = max(2, int(radius * 2))
    axis = np.linspace(-1.0, 1.0, size)
    dist = np.sqrt(axis[:, None] ** 2 + axis[None, :] ** 2)
    alpha = np.clip(1.0 - dist, 0.0, 1.0) ** power * strength
    array = np.zeros((size, size, 3), dtype=np.float32)
    for channel in range(3):
        array[:, :, channel] = alpha * color[channel]
    sprite = optimize(pygame.surfarray.make_surface(np.clip(array, 0, 255).astype(np.uint8)))
    _glow_cache[key] = sprite
    return sprite


def make_alpha_glow(radius, color, power=2.0, max_alpha=255):
    """Halo radial avec transparence (fonctionne sur n'importe quelle surface)."""
    key = ("a", radius, tuple(color), power, max_alpha)
    sprite = _glow_cache.get(key)
    if sprite is not None:
        return sprite
    size = max(2, int(radius * 2))
    axis = np.linspace(-1.0, 1.0, size)
    dist = np.sqrt(axis[:, None] ** 2 + axis[None, :] ** 2)
    alpha = (np.clip(1.0 - dist, 0.0, 1.0) ** power * max_alpha).astype(np.uint8)
    sprite = pygame.Surface((size, size), pygame.SRCALPHA)
    sprite.fill((*color[:3], 255))
    pixels = pygame.surfarray.pixels_alpha(sprite)
    pixels[:, :] = alpha
    del pixels
    _glow_cache[key] = sprite
    return sprite


_add_glow_cache = {}


def add_glow(surface, center, w, h, color, intensity, levels=6):
    """Halo elliptique additif, mis en cache par taille et intensite.
    A utiliser sur une surface opaque (rendu du jeu)."""
    level = int(round(clamp(intensity, 0.0, 1.0) * levels))
    if level <= 0:
        return
    w = max(8, int(w) // 8 * 8)
    h = max(8, int(h) // 8 * 8)
    color = tuple(color[:3])
    key = (w, h, color, level, levels)
    sprite = _add_glow_cache.get(key)
    if sprite is None:
        if len(_add_glow_cache) > 1500:
            _add_glow_cache.clear()
        base = make_glow_sprite(48, scale_color(color, level / levels), 2.0)
        sprite = optimize(pygame.transform.smoothscale(base, (w, h)))
        _add_glow_cache[key] = sprite
    surface.blit(sprite, (int(center[0] - w // 2), int(center[1] - h // 2)),
                 special_flags=pygame.BLEND_ADD)


def blur_surface(surface, factor=4):
    """Flou rapide : reduction puis agrandissement lisse."""
    w, h = surface.get_size()
    small = pygame.transform.smoothscale(
        surface, (max(1, w // factor), max(1, h // factor)))
    return pygame.transform.smoothscale(small, (w, h))


# --------------------------------------------------------------------------
# Fond anime des menus
# --------------------------------------------------------------------------

def _build_background():
    width = WIDTH + 2 * BG_MARGIN
    height = HEIGHT + 2 * BG_MARGIN
    sw, sh = 120, 90
    xs = np.linspace(0.0, 1.0, sw)[:, None]
    ys = np.linspace(0.0, 1.0, sh)[None, :]
    t = np.clip((1.0 - xs) * 0.3 + ys * 0.7, 0.0, 1.0)
    stops = [(6, 5, 22), (20, 8, 52), (46, 10, 78)]
    array = np.zeros((sw, sh, 3), dtype=np.float32)
    for channel in range(3):
        array[:, :, channel] = np.interp(
            t, [0.0, 0.55, 1.0], [stop[channel] for stop in stops]
        )
    small = pygame.surfarray.make_surface(array.astype(np.uint8))
    return optimize(pygame.transform.smoothscale(small, (width, height)))


def _build_orbs():
    return [
        # sprite, centre x, centre y, amplitude x, amplitude y, vitesse, phase
        (make_glow_sprite(320, (120, 20, 110), 2.2), 180, 160, 120, 60, 0.13, 0.0),
        (make_glow_sprite(360, (20, 70, 140), 2.2), 840, 520, 140, 80, 0.10, 2.1),
        (make_glow_sprite(260, (90, 30, 150), 2.4), 520, 330, 200, 110, 0.08, 4.2),
    ]


def _build_particles():
    rng = random.Random(7)
    particles = []
    for _ in range(70):
        particles.append((
            rng.uniform(0, WIDTH), rng.uniform(0, HEIGHT),
            rng.uniform(-6, 6), rng.uniform(8, 26),
            rng.uniform(0.6, 2.4), rng.uniform(0, math.tau),
            rng.choice([ACCENT, ACCENT_BLUE, (200, 160, 255)]),
            rng.uniform(0.2, 0.6),
        ))
    return particles


GRID_TOP = 470


def _build_grid():
    """Lignes fuyantes (statiques) du sol facon synthwave."""
    h = HEIGHT - GRID_TOP
    layer = pygame.Surface((WIDTH, h))
    layer.fill((0, 0, 0))
    vx, vy = WIDTH / 2, -260
    for i in range(-14, 15):
        x_far = WIDTH / 2 + i * 60
        # point a l'horizon (y=0) et extrapolation vers le bas
        x_bottom = vx + (x_far - vx) * (h - vy) / (0 - vy)
        pygame.draw.line(layer, (34, 12, 52), (x_far, 0), (x_bottom, h), 1)
    # fondu vers l'horizon
    fade = pygame.Surface((WIDTH, h))
    for y in range(h):
        v = int(255 * clamp(y / (h * 0.7), 0.0, 1.0))
        pygame.draw.line(fade, (v, v, v), (0, y), (WIDTH, y))
    layer.blit(fade, (0, 0), special_flags=pygame.BLEND_MULT)
    return optimize(layer)


def draw_background(surface, off_x=0.0, off_y=0.0):
    global _background, _bg_orbs, _bg_particles, _bg_grid, _bg_grid_layer
    if _background is None:
        _background = _build_background()
        _bg_orbs = _build_orbs()
        _bg_particles = _build_particles()
        _bg_grid = _build_grid()
        _bg_grid_layer = pygame.Surface(_bg_grid.get_size())
    off_x = clamp(off_x, -BG_MARGIN, BG_MARGIN)
    off_y = clamp(off_y, -BG_MARGIN, BG_MARGIN)
    surface.blit(_background, (-BG_MARGIN - off_x, -BG_MARGIN - off_y))

    t = pygame.time.get_ticks() / 1000.0

    # Halos de couleur qui derivent lentement
    for sprite, cx, cy, ax, ay, speed, phase in _bg_orbs:
        r = sprite.get_width() // 2
        x = cx + math.sin(t * speed * math.tau + phase) * ax - off_x * 0.4
        y = cy + math.cos(t * speed * 0.8 * math.tau + phase) * ay - off_y * 0.4
        surface.blit(sprite, (int(x - r), int(y - r)), special_flags=pygame.BLEND_ADD)

    # Sol quadrille qui defile
    layer = _bg_grid_layer
    layer.blit(_bg_grid, (0, 0))
    h = layer.get_height()
    scroll = (t * 0.35) % 1.0
    for i in range(10):
        p = (i + scroll) / 10.0
        y = h * p ** 2.0
        bright = clamp(p * 1.4, 0.0, 1.0)
        color = (int(70 * bright), int(22 * bright), int(96 * bright))
        pygame.draw.line(layer, color, (0, int(y)), (WIDTH, int(y)), 1)
    surface.blit(layer, (0, GRID_TOP), special_flags=pygame.BLEND_ADD)

    # Particules lumineuses qui montent
    for x0, y0, vx, vy, size, phase, color, depth in _bg_particles:
        x = (x0 + vx * t - off_x * depth) % (WIDTH + 20) - 10
        y = (y0 - vy * t - off_y * depth) % (HEIGHT + 20) - 10
        twinkle = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 2.2 + phase))
        pygame.draw.circle(surface, scale_color(color, twinkle * 0.75),
                           (int(x), int(y)), max(1, int(size)))


# --------------------------------------------------------------------------
# Textes
# --------------------------------------------------------------------------

def draw_text(surface, text, size, color=TEXT, bold=False,
              anchor="center", pos=(0, 0), shadow=False):
    font = get_font(size, bold)
    if shadow:
        shade = font.render(text, True, (8, 4, 28))
        shade.set_alpha(170)
        rect = shade.get_rect(**{anchor: (pos[0] + 2, pos[1] + 3)})
        surface.blit(shade, rect)
    image = font.render(text, True, color)
    rect = image.get_rect(**{anchor: pos})
    surface.blit(image, rect)
    return rect


def _gradient_strip(width, height, colors):
    strip = pygame.Surface((max(1, width), max(1, height)), pygame.SRCALPHA)
    n = len(colors) - 1
    for x in range(width):
        t = x / max(1, width - 1) * n
        i = min(n - 1, int(t))
        c = mix(colors[i], colors[i + 1], t - i)
        pygame.draw.line(strip, (*c, 255), (x, 0), (x, height))
    return strip


def render_gradient_text(text, size, colors=(ACCENT, (170, 110, 255), ACCENT_BLUE)):
    font = get_font(size, True)
    base = font.render(text, True, (255, 255, 255))
    w, h = base.get_size()
    grad = _gradient_strip(w, h, colors)
    base.blit(grad, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return base


def _title_assets(text, size):
    key = (text, size)
    assets = _title_cache.get(key)
    if assets is not None:
        return assets
    fill = render_gradient_text(text, size)
    w, h = fill.get_size()
    pad = max(12, size // 2)
    glow = pygame.Surface((w + 2 * pad, h + 2 * pad), pygame.SRCALPHA)
    glow.blit(fill, (pad, pad))
    glow = blur_surface(glow, 6)
    shade = get_font(size, True).render(text, True, (6, 2, 24))
    shade.set_alpha(160)
    assets = (fill, glow, shade, pad)
    _title_cache[key] = assets
    return assets


def _shine_band(height):
    band = _shine_cache.get(height)
    if band is None:
        width = max(20, height // 2)
        band = pygame.Surface((width, height))
        for x in range(width):
            v = int(110 * math.sin(math.pi * x / (width - 1)) ** 2)
            pygame.draw.line(band, (v, v, v), (x, 0), (x, height))
        _shine_cache[height] = band
    return band


def draw_title(surface, text, center_y, size=72):
    fill, glow, shade, pad = _title_assets(text, size)
    t = pygame.time.get_ticks() / 1000.0
    w, h = fill.get_size()
    x = WIDTH // 2 - w // 2
    y = int(center_y - h // 2)

    glow.set_alpha(int(150 + 70 * math.sin(t * 2.0)))
    surface.blit(glow, (x - pad, y - pad))
    surface.blit(shade, (x + 3, y + 5))

    # Reflet lumineux qui balaie le titre de temps en temps
    cycle = (t % 4.0) / 4.0
    if cycle < 0.35:
        band = _shine_band(h)
        bx = int(lerp(-band.get_width(), w, cycle / 0.35))
        shiny = fill.copy()
        shiny.blit(band, (bx, 0), special_flags=pygame.BLEND_RGB_ADD)
        surface.blit(shiny, (x, y))
    else:
        surface.blit(fill, (x, y))


# --------------------------------------------------------------------------
# Panneaux / boutons
# --------------------------------------------------------------------------

def draw_glow_rect(surface, rect, color, intensity, radius=12, width=2):
    intensity = clamp(intensity, 0.0, 1.0)
    pad = 14
    tmp = pygame.Surface((rect.w + 2 * pad, rect.h + 2 * pad), pygame.SRCALPHA)
    if intensity > 0.01:
        for i in range(pad, 0, -2):
            alpha = int(intensity * 70 * (1 - i / pad) ** 1.5)
            glow_rect = pygame.Rect(pad - i, pad - i, rect.w + 2 * i, rect.h + 2 * i)
            pygame.draw.rect(tmp, (*color, alpha), glow_rect, 3,
                             border_radius=radius + i)
    pygame.draw.rect(tmp, (*color, int(120 + 135 * intensity)),
                     (pad, pad, rect.w, rect.h), width, border_radius=radius)
    surface.blit(tmp, (rect.x - pad, rect.y - pad))


def draw_panel(surface, rect, color=ACCENT, intensity=0.3, alpha=190):
    """Panneau 'verre' : fond sombre translucide, reflet, liseré lumineux."""
    intensity = clamp(intensity, 0.0, 1.0)
    rect = pygame.Rect(rect)
    radius = 14
    tmp = pygame.Surface(rect.size, pygame.SRCALPHA)
    fill = mix(PANEL, color, 0.10 + 0.22 * intensity)
    pygame.draw.rect(tmp, (*fill, alpha), tmp.get_rect(), border_radius=radius)

    # reflet en haut du panneau
    sheen = pygame.Rect(2, 2, rect.w - 4, max(1, rect.h // 2 - 2))
    pygame.draw.rect(tmp, (255, 255, 255, int(10 + 14 * intensity)), sheen,
                     border_top_left_radius=radius - 2,
                     border_top_right_radius=radius - 2)

    # barre d'accent a gauche quand l'element est actif
    if intensity > 0.02 and rect.h > 20:
        bar_h = int((rect.h - 18) * intensity)
        bar = pygame.Rect(6, rect.h // 2 - bar_h // 2, 4, bar_h)
        pygame.draw.rect(tmp, (*color, int(255 * intensity)), bar, border_radius=2)
    surface.blit(tmp, rect.topleft)

    border = mix(scale_color(color, 0.55), mix(color, (255, 255, 255), 0.35), intensity)
    draw_glow_rect(surface, rect, border, intensity, radius=radius,
                   width=2 if intensity > 0.3 else 1)
