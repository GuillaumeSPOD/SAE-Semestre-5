"""Rendu de la piste (scene, routes, recepteurs, notes).
"""

import math
import random

import numpy as np
import pygame

from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT, TEXT, get_font
from utils.mathutil import clamp, lerp

NB_LANES = 4
HORIZON_Y = 150
VANISHING_X = WIDTH // 2
ROAD_BOTTOM_WIDTH = 760
ROAD_TOP_WIDTH = 220
HIT_LINE_Y = HEIGHT - 120
ROAD_BOTTOM_Y = HIT_LINE_Y + 70
NOTE_WIDTH_RATIO = 0.82
NOTE_MAX_DEPTH = 34

LANE_COLORS = [
    (255, 72, 112),
    (82, 240, 140),
    (56, 214, 255),
    (186, 96, 255),
]
PERFECT_COLOR = (255, 226, 72)
SKY_COLOR = (8, 5, 22)
GROUND_COLOR = (24, 8, 42)
LINE_COLOR = (150, 140, 210)
NOTE_BORDER_COLOR = (230, 245, 255)
MISSED_NOTE_COLOR = (70, 58, 86)

# duree d'affichage du flash "perfect" (doit correspondre a PERFECT_VISIBLE_MS)
PERFECT_FLASH_MS = 200

_cache = {}


# --------------------------------------------------------------------------
# Geometrie (inchangee)
# --------------------------------------------------------------------------

def get_road_width(y):
    t = clamp((y - HORIZON_Y) / (ROAD_BOTTOM_Y - HORIZON_Y), 0, 1)
    return lerp(ROAD_TOP_WIDTH, ROAD_BOTTOM_WIDTH, t)


def lane_x(lane, y):
    road_width = get_road_width(y)
    lane_width = road_width / NB_LANES
    left = VANISHING_X - road_width / 2
    return left + lane_width * (lane + 0.5)


def note_y(progress):
    progress = clamp(progress, 0.0, 1.0)
    return lerp(HORIZON_Y + 5, HIT_LINE_Y, progress ** 2.2)


def _road_width_unclamped(y):
    t = (y - HORIZON_Y) / (ROAD_BOTTOM_Y - HORIZON_Y)
    return lerp(ROAD_TOP_WIDTH, ROAD_BOTTOM_WIDTH, t)


def _lane_edge_x(i, y):
    """Abscisse de la i-eme separation (0..NB_LANES) a la hauteur y."""
    width = _road_width_unclamped(y)
    return VANISHING_X - width / 2 + width * i / NB_LANES


# --------------------------------------------------------------------------
# Construction des calques fixes (mis en cache)
# --------------------------------------------------------------------------

def _vertical_alpha_mask(width, height, top_alpha, bottom_alpha, power=1.0):
    mask = pygame.Surface((width, height), pygame.SRCALPHA)
    for y in range(height):
        t = (y / max(1, height - 1)) ** power
        a = int(lerp(top_alpha, bottom_alpha, t))
        pygame.draw.line(mask, (255, 255, 255, a), (0, y), (width, y))
    return mask


def _vertical_gradient(width, height, stops):
    """stops : liste de (position 0..1, couleur)."""
    surf = pygame.Surface((width, height))
    positions = [s[0] for s in stops]
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(np.interp(t, positions, [s[1][c] for s in stops]))
                      for c in range(3))
        pygame.draw.line(surf, color, (0, y), (width, y))
    return surf


def _build_sky():
    sky = _vertical_gradient(WIDTH, HORIZON_Y + 2, [
        (0.0, (5, 3, 18)), (0.55, (28, 8, 58)), (1.0, (92, 18, 108)),
    ])
    rng = random.Random(3)
    for _ in range(90):
        x = rng.randrange(WIDTH)
        y = rng.randrange(HORIZON_Y - 10)
        v = rng.randint(70, 200)
        sky.set_at((x, y), (v, v, min(255, v + 40)))
    return sky


def _build_ground():
    h = HEIGHT - HORIZON_Y
    ground = _vertical_gradient(WIDTH, h, [
        (0.0, (40, 10, 66)), (0.25, (20, 7, 40)), (1.0, (7, 4, 18)),
    ])
    # lignes fuyantes laterales (sol facon synthwave)
    for i in list(range(-16, -2)) + list(range(3, 17)):
        top = (_lane_edge_x(2 + i, HORIZON_Y), 0)
        bottom = (_lane_edge_x(2 + i, HEIGHT + 200), h + 200)
        pygame.draw.line(ground, (58, 20, 92), top, bottom, 1)
    haze = _vertical_alpha_mask(WIDTH, 120, 210, 0, power=0.7)
    haze.fill((60, 16, 92), special_flags=pygame.BLEND_RGB_MULT)
    ground.blit(haze, (0, 0))
    return ground


def _build_lanes():
    layer = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    top_y, bottom_y = HORIZON_Y, ROAD_BOTTOM_Y
    for lane in range(NB_LANES):
        base = LANE_COLORS[lane]
        polygon = [
            (_lane_edge_x(lane, top_y), top_y), (_lane_edge_x(lane + 1, top_y), top_y),
            (_lane_edge_x(lane + 1, bottom_y), bottom_y), (_lane_edge_x(lane, bottom_y), bottom_y),
        ]
        fill = theme.mix((10, 6, 24), base, 0.16)
        pygame.draw.polygon(layer, (*fill, 235), polygon)
        # bande centrale legerement plus claire
        mid = [
            (lerp(polygon[0][0], polygon[1][0], 0.35), top_y),
            (lerp(polygon[0][0], polygon[1][0], 0.65), top_y),
            (lerp(polygon[3][0], polygon[2][0], 0.65), bottom_y),
            (lerp(polygon[3][0], polygon[2][0], 0.35), bottom_y),
        ]
        pygame.draw.polygon(layer, (*theme.mix(fill, base, 0.12), 235), mid)

    # separateurs interieurs
    for i in range(1, NB_LANES):
        pygame.draw.line(layer, (*LINE_COLOR, 150),
                         (_lane_edge_x(i, top_y), top_y),
                         (_lane_edge_x(i, bottom_y), bottom_y), 1)

    # bords exterieurs neon avec halo
    edges = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    left_color = theme.ACCENT
    right_color = theme.ACCENT_BLUE
    pygame.draw.line(edges, (*left_color, 255),
                     (_lane_edge_x(0, top_y), top_y),
                     (_lane_edge_x(0, bottom_y), bottom_y), 3)
    pygame.draw.line(edges, (*right_color, 255),
                     (_lane_edge_x(NB_LANES, top_y), top_y),
                     (_lane_edge_x(NB_LANES, bottom_y), bottom_y), 3)
    glow = theme.blur_surface(edges, 5)
    layer.blit(glow, (0, 0))
    layer.blit(glow, (0, 0))
    layer.blit(edges, (0, 0))

    # fondu vers l'horizon
    fade = _vertical_alpha_mask(WIDTH, bottom_y - top_y + 4, 40, 255, power=0.6)
    layer.blit(fade, (0, top_y - 2), special_flags=pygame.BLEND_RGBA_MULT)
    return layer


def _build_beam(lane):
    """Faisceau lumineux qui remonte la piste quand on appuie."""
    top_y = HIT_LINE_Y - 330
    bottom_y = HIT_LINE_Y
    x_left = int(_lane_edge_x(lane, bottom_y)) - 2
    x_right = int(_lane_edge_x(lane + 1, bottom_y)) + 2
    w, h = x_right - x_left, bottom_y - top_y
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    color = theme.mix(LANE_COLORS[lane], (255, 255, 255), 0.25)
    polygon = [
        (_lane_edge_x(lane, top_y) - x_left, 0),
        (_lane_edge_x(lane + 1, top_y) - x_left, 0),
        (_lane_edge_x(lane + 1, bottom_y) - x_left, h),
        (_lane_edge_x(lane, bottom_y) - x_left, h),
    ]
    pygame.draw.polygon(surf, (*color, 255), polygon)
    surf.blit(_vertical_alpha_mask(w, h, 0, 150, power=1.8), (0, 0),
              special_flags=pygame.BLEND_RGBA_MULT)
    return surf, (x_left, top_y)


def _build_sun(radius=88):
    size = radius * 2
    ys = np.linspace(0.0, 1.0, size)
    axis = np.linspace(-1.0, 1.0, size)
    dist = np.sqrt(axis[:, None] ** 2 + axis[None, :] ** 2)
    top = np.array((255, 222, 120), dtype=np.float32)
    bottom = np.array((255, 48, 150), dtype=np.float32)
    rgb = np.zeros((size, size, 3), dtype=np.float32)
    for c in range(3):
        rgb[:, :, c] = top[c] + (bottom[c] - top[c]) * ys[None, :]
    alpha = np.clip((1.0 - dist) * radius * 0.8, 0.0, 1.0)
    # bandes horizontales dans la partie basse
    rows = ys[None, :].repeat(size, axis=0)
    stripes = np.ones_like(rows)
    for k in range(7):
        start = 0.32 + k * 0.1
        thickness = 0.012 + k * 0.006
        stripes[(rows > start) & (rows < start + thickness)] = 0.0
    alpha = alpha * stripes
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    pixels = pygame.surfarray.pixels3d(surf)
    pixels[:, :, :] = np.clip(rgb, 0, 255).astype(np.uint8)
    del pixels
    pa = pygame.surfarray.pixels_alpha(surf)
    pa[:, :] = (alpha * 255).astype(np.uint8)
    del pa
    return surf


def _build_vignette():
    w, h = WIDTH, HEIGHT
    xs = np.linspace(-1.0, 1.0, w)
    ys = np.linspace(-1.0, 1.0, h)
    d = np.sqrt((xs[:, None] * 1.0) ** 2 + (ys[None, :] * 1.1) ** 2)
    alpha = np.clip((d - 0.75) / 0.75, 0.0, 1.0) ** 1.6
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    surf.fill((0, 0, 0, 255))
    pa = pygame.surfarray.pixels_alpha(surf)
    pa[:, :] = (alpha * 255).astype(np.uint8)
    del pa
    return surf


def _get(name, builder, *args):
    key = (name,) + args
    value = _cache.get(key)
    if value is None:
        value = builder(*args)
        if isinstance(value, tuple):
            value = (theme.optimize(value[0]),) + value[1:]
        else:
            value = theme.optimize(value)
        _cache[key] = value
    return value


def get_vignette():
    return _get("vignette", _build_vignette)


# --------------------------------------------------------------------------
# Dessin
# --------------------------------------------------------------------------

def draw_background(surface, amplitude=0.0):
    """Ciel degrade, etoiles et soleil synthwave qui pulse avec la musique."""
    surface.blit(_get("sky", _build_sky), (0, 0))
    theme.add_glow(surface, (VANISHING_X, HORIZON_Y), 620, 220,
                   (120, 30, 110), 0.55 + 0.45 * amplitude)
    sun = _get("sun", _build_sun)
    scale = 1.0 + 0.07 * amplitude
    size = int(sun.get_width() * scale)
    image = pygame.transform.smoothscale(sun, (size, size))
    surface.blit(image, (VANISHING_X - size // 2, HORIZON_Y + 4 - size // 2))


def draw_ground(surface, amplitude=0.0):
    surface.blit(_get("ground", _build_ground), (0, HORIZON_Y))
    # ligne d'horizon lumineuse
    theme.add_glow(surface, (VANISHING_X, HORIZON_Y), WIDTH * 1.2, 40,
                   (255, 80, 200), 0.35 + 0.5 * amplitude)
    pygame.draw.line(surface, (255, 150, 230), (0, HORIZON_Y), (WIDTH, HORIZON_Y), 1)


def _scroll_positions(song_time, beat_ms, travel_ms):
    if beat_ms <= 0 or travel_ms <= 0:
        return
    step = beat_ms / 2.0
    first = math.floor((song_time - travel_ms * 0.2) / step)
    last = math.ceil((song_time + travel_ms) / step)
    for k in range(first, last + 1):
        p = 1.0 - (k * step - song_time) / travel_ms
        if p < 0.0 or p > 1.18:
            continue
        y = HORIZON_Y + 5 + (HIT_LINE_Y - HORIZON_Y - 5) * p ** 2.2
        if y >= HEIGHT:
            continue
        yield k, p, y


def draw_scroll_lines(surface, song_time, beat_ms, travel_ms):
    """Lignes du sol qui avancent en rythme avec la musique (sur toute la largeur)."""
    for k, p, y in _scroll_positions(song_time, beat_ms, travel_ms):
        b = clamp(p * 1.3, 0.0, 1.0)
        strong = k % 2 == 0
        color = (int((110 if strong else 55) * b), int((30 if strong else 16) * b),
                 int((150 if strong else 80) * b))
        pygame.draw.line(surface, color, (0, int(y)), (WIDTH, int(y)), 2 if strong and p > 0.6 else 1)


def draw_road_lines(surface, song_time, beat_ms, travel_ms, pulse=0.0):
    """Les memes lignes, plus visibles sur la route."""
    for k, p, y in _scroll_positions(song_time, beat_ms, travel_ms):
        if k % 2:
            continue
        b = clamp(p * 1.1, 0.0, 1.0) * (0.45 + 0.35 * pulse)
        width = _road_width_unclamped(y)
        left = VANISHING_X - width / 2
        color = (int(170 * b), int(150 * b), int(255 * b))
        pygame.draw.line(surface, color, (int(left), int(y)), (int(left + width), int(y)), 1)


def draw_roads(surface, lane_keys, show_keys, lane_glow=None, held=None, pulse=0.0,
               scroll=None):
    if lane_glow is None:
        lane_glow = [0.0] * NB_LANES
    if held is None:
        held = [False] * NB_LANES

    surface.blit(_get("lanes", _build_lanes), (0, 0))
    if scroll is not None:
        draw_road_lines(surface, *scroll, pulse=pulse)

    # faisceaux des pistes appuyees
    for lane in range(NB_LANES):
        g = max(lane_glow[lane], 0.55 if held[lane] else 0.0)
        if g <= 0.02:
            continue
        beam, pos = _get("beam", _build_beam, lane)
        beam.set_alpha(int(255 * clamp(g, 0.0, 1.0)))
        surface.blit(beam, pos)

    # ligne de frappe lumineuse, pulse sur le temps
    hit_width = get_road_width(HIT_LINE_Y)
    hit_left = VANISHING_X - hit_width / 2
    level = 0.35 + 0.65 * pulse
    theme.add_glow(surface, (VANISHING_X, HIT_LINE_Y), ROAD_BOTTOM_WIDTH + 60, 46,
                   (230, 120, 220), level)
    pygame.draw.line(surface, (255, 235, 255), (hit_left, HIT_LINE_Y),
                     (hit_left + hit_width, HIT_LINE_Y), 3)

    lane_width = hit_width / NB_LANES
    font_key = get_font(30, True)
    for lane in range(NB_LANES):
        color = LANE_COLORS[lane]
        g = clamp(max(lane_glow[lane], 0.7 if held[lane] else 0.0), 0.0, 1.0)
        cx = hit_left + lane_width * (lane + 0.5)
        w = lane_width - 18
        h = 24
        squash = 1.0 - 0.08 * (1.0 if held[lane] else 0.0)
        rect = pygame.Rect(0, 0, int(w * (1.0 + 0.06 * g)), int(h * squash))
        rect.center = (int(cx), int(HIT_LINE_Y))

        if g > 0.02:
            theme.add_glow(surface, rect.center, w * 1.6, 90, color, g)
        fill = theme.mix(theme.scale_color(color, 0.25), color, 0.15 + 0.85 * g)
        pygame.draw.rect(surface, fill, rect, border_radius=8)
        shine = pygame.Rect(rect.x + 4, rect.y + 3, rect.w - 8, max(2, rect.h // 3))
        pygame.draw.rect(surface, theme.mix(fill, (255, 255, 255), 0.35), shine,
                         border_radius=6)
        border = theme.mix(color, (255, 255, 255), 0.35 + 0.65 * g)
        pygame.draw.rect(surface, border, rect, 2, border_radius=8)

        if show_keys:
            label = lane_keys[lane].upper()
            key_color = (255, 255, 255) if held[lane] else color
            key_surface = font_key.render(label, True, key_color)
            key_pos = (int(cx), min(HEIGHT - 35, HIT_LINE_Y + 55))
            if held[lane]:
                theme.add_glow(surface, key_pos, 70, 50, color, 0.6)
            surface.blit(key_surface, key_surface.get_rect(center=key_pos))


def draw_depth_lines(surface):
    """Conserve pour compatibilite : lignes fixes (non utilisees en jeu)."""
    for i in range(15):
        t = (i / 15) ** 2.3
        y = lerp(HORIZON_Y + 15, HEIGHT, t)
        width = get_road_width(y)
        left = VANISHING_X - width / 2
        pygame.draw.line(surface, (60, 40, 90), (left, y), (left + width, y), 1)


def _note_polygon(lane, y, depth_scale=1.0):
    visible = clamp((y - HORIZON_Y) / max(1, HIT_LINE_Y - HORIZON_Y), 0.0, 1.0)
    depth = lerp(4, NOTE_MAX_DEPTH, visible ** 1.5) * depth_scale
    y_back = y - depth / 2
    y_front = y + depth / 2
    back_width = get_road_width(y_back) / NB_LANES * NOTE_WIDTH_RATIO
    front_width = get_road_width(y_front) / NB_LANES * NOTE_WIDTH_RATIO
    back_x = lane_x(lane, y_back)
    front_x = lane_x(lane, y_front)
    polygon = [
        (back_x - back_width / 2, y_back), (back_x + back_width / 2, y_back),
        (front_x + front_width / 2, y_front), (front_x - front_width / 2, y_front),
    ]
    return polygon, visible, front_width, depth


def draw_note(surface, note, progress, now):
    lane = note["lane"]
    if note["perfect"]:
        remaining = note["perfect_until"] - now
        if remaining <= 0:
            return
        t = clamp(1.0 - remaining / PERFECT_FLASH_MS, 0.0, 1.0)
        cx = lane_x(lane, HIT_LINE_Y)
        polygon, _, front_width, _ = _note_polygon(lane, HIT_LINE_Y, 1.0 + 0.8 * t)
        theme.add_glow(surface, (cx, HIT_LINE_Y), front_width * (1.8 + t),
                       90 + 60 * t, PERFECT_COLOR, 1.0 - t)
        grow = 1.0 + 0.5 * t
        scaled = [(cx + (x - cx) * grow, HIT_LINE_Y + (y - HIT_LINE_Y) * grow)
                  for x, y in polygon]
        color = theme.scale_color(PERFECT_COLOR, 1.0 - 0.7 * t)
        pygame.draw.polygon(surface, color, scaled, max(1, int(3 - 2 * t)))
        return

    if progress < 0 or progress > 1.15:
        return

    if note["judged"]:
        if not note.get("missed"):
            return
        # note ratee : elle continue sa course, eteinte
        y = HIT_LINE_Y + (progress - 1.0) * 260 if progress > 1.0 else note_y(progress)
        polygon, _, _, _ = _note_polygon(lane, y)
        pygame.draw.polygon(surface, MISSED_NOTE_COLOR, polygon)
        pygame.draw.polygon(surface, (130, 70, 100), polygon, 1)
        return

    y = note_y(progress) if progress <= 1.0 else HIT_LINE_Y + (progress - 1.0) * 260
    color = LANE_COLORS[lane]
    polygon, visible, front_width, depth = _note_polygon(lane, y)
    cx = lane_x(lane, y)

    # halo
    theme.add_glow(surface, (cx, y), front_width * 1.7, depth * 3.2 + 10,
                   color, 0.25 + 0.55 * visible)

    # corps de la note
    body = theme.scale_color(color, 0.82)
    pygame.draw.polygon(surface, body, polygon)

    # face superieure plus claire (effet relief)
    (bl, br, fr, fl) = polygon
    k = 0.5
    top_face = [
        (bl[0] + 3, bl[1] + 1), (br[0] - 3, br[1] + 1),
        (lerp(br[0], fr[0], k) - 3, lerp(br[1], fr[1], k)),
        (lerp(bl[0], fl[0], k) + 3, lerp(bl[1], fl[1], k)),
    ]
    if depth > 8:
        pygame.draw.polygon(surface, theme.mix(color, (255, 255, 255), 0.45), top_face)

    pygame.draw.polygon(surface, theme.mix(color, NOTE_BORDER_COLOR, 0.65), polygon, 2)
    # arete avant tres lumineuse
    pygame.draw.line(surface, (255, 255, 255), fl, fr, 2)


def _progress_y(p):
    return note_y(p) if p <= 1.0 else HIT_LINE_Y + (p - 1.0) * 260


def draw_hold(surface, note, song_time, travel_ms):
    if not note["long"]:
        return
    failed = note["missed"] or note["hold_failed"]
    if note["judged"] and not note["holding"] and not failed:
        return
    head = 1.0 - (note["time_ms"] - song_time) / travel_ms
    tail = head - note["duration_ms"] / travel_ms
    if note["holding"]:
        head = min(head, 1.0)
    if head <= 0 or tail > 1.15:
        return
    y_head = _progress_y(head)
    y_tail = _progress_y(max(tail, 0.0))
    if y_head <= y_tail:
        return
    lane = note["lane"]
    color = MISSED_NOTE_COLOR if failed else LANE_COLORS[lane]
    x_head, x_tail = lane_x(lane, y_head), lane_x(lane, y_tail)
    w_head = get_road_width(y_head) / NB_LANES * 0.22
    w_tail = get_road_width(y_tail) / NB_LANES * 0.22
    polygon = [(x_tail - w_tail, y_tail), (x_tail + w_tail, y_tail),
               (x_head + w_head, y_head), (x_head - w_head, y_head)]
    pygame.draw.polygon(surface, theme.scale_color(color, 0.6), polygon)
    pygame.draw.polygon(surface, theme.mix(color, (255, 255, 255), 0.5), polygon, 2)
    if tail >= 0:
        pygame.draw.line(surface, (255, 255, 255), (x_tail - w_tail * 1.8, y_tail),
                         (x_tail + w_tail * 1.8, y_tail), 5)
