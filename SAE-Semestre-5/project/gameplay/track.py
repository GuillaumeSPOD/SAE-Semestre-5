import pygame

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
    (230, 60, 60),
    (70, 220, 90),
    (40, 220, 230),
    (180, 70, 230),
]
PERFECT_COLOR = (255, 230, 50)
SKY_COLOR = (20, 25, 40)
GROUND_COLOR = (45, 50, 60)
LINE_COLOR = (180, 180, 190)
NOTE_BORDER_COLOR = (190, 235, 255)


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


def draw_background(surface):
    surface.fill(SKY_COLOR)
    pygame.draw.rect(surface, GROUND_COLOR, (0, HORIZON_Y, WIDTH, HEIGHT - HORIZON_Y))


def draw_roads(surface, lane_keys, show_keys):
    bottom_left_x = VANISHING_X - ROAD_BOTTOM_WIDTH / 2
    top_left_x = VANISHING_X - ROAD_TOP_WIDTH / 2
    bottom_lane_width = ROAD_BOTTOM_WIDTH / NB_LANES
    top_lane_width = ROAD_TOP_WIDTH / NB_LANES

    for lane in range(NB_LANES):
        x1_bottom = bottom_left_x + lane * bottom_lane_width
        x2_bottom = x1_bottom + bottom_lane_width
        x1_top = top_left_x + lane * top_lane_width
        x2_top = x1_top + top_lane_width
        base = LANE_COLORS[lane]
        color = tuple(max(18, c // 5) for c in base)
        polygon = [
            (x1_top, HORIZON_Y), (x2_top, HORIZON_Y),
            (x2_bottom, ROAD_BOTTOM_Y), (x1_bottom, ROAD_BOTTOM_Y),
        ]
        pygame.draw.polygon(surface, color, polygon)
        pygame.draw.polygon(surface, base, polygon, 2)

    for i in range(NB_LANES + 1):
        pygame.draw.line(
            surface, LINE_COLOR,
            (top_left_x + i * top_lane_width, HORIZON_Y),
            (bottom_left_x + i * bottom_lane_width, ROAD_BOTTOM_Y), 2,
        )

    hit_width = get_road_width(HIT_LINE_Y)
    hit_left = VANISHING_X - hit_width / 2
    pygame.draw.line(surface, TEXT, (hit_left, HIT_LINE_Y),
                     (hit_left + hit_width, HIT_LINE_Y), 6)

    lane_width = hit_width / NB_LANES
    font_big = get_font(38, True)
    for lane in range(NB_LANES):
        rect = pygame.Rect(
            int(hit_left + lane * lane_width + 7), int(HIT_LINE_Y - 12),
            max(1, int(lane_width - 14)), 24,
        )
        pygame.draw.rect(surface, LANE_COLORS[lane], rect, border_radius=5)
        pygame.draw.rect(surface, TEXT, rect, 2, border_radius=5)
        if show_keys:
            key_surface = font_big.render(lane_keys[lane].upper(), True, LANE_COLORS[lane])
            surface.blit(
                key_surface,
                key_surface.get_rect(center=(rect.centerx, min(HEIGHT - 35, HIT_LINE_Y + 55))),
            )


def draw_depth_lines(surface):
    for i in range(15):
        t = (i / 15) ** 2.3
        y = lerp(HORIZON_Y + 15, HEIGHT, t)
        width = get_road_width(y)
        left = VANISHING_X - width / 2
        right = VANISHING_X + width / 2
        pygame.draw.line(surface, (100, 105, 115), (left, y), (right, y), 1)


def draw_note(surface, note, progress, now):
    if note["perfect"]:
        if now >= note["perfect_until"]:
            return
        y = HIT_LINE_Y
        color = PERFECT_COLOR
    else:
        if note["judged"]:
            return
        if progress < 0 or progress > 1.15:
            return
        y = note_y(progress)
        color = LANE_COLORS[note["lane"]]

    visible = clamp((y - HORIZON_Y) / max(1, HIT_LINE_Y - HORIZON_Y), 0.0, 1.0)
    depth = lerp(4, NOTE_MAX_DEPTH, visible ** 1.5)
    y_back = y - depth / 2
    y_front = y + depth / 2

    back_width = get_road_width(y_back) / NB_LANES * NOTE_WIDTH_RATIO
    front_width = get_road_width(y_front) / NB_LANES * NOTE_WIDTH_RATIO
    back_x = lane_x(note["lane"], y_back)
    front_x = lane_x(note["lane"], y_front)

    polygon = [
        (back_x - back_width / 2, y_back), (back_x + back_width / 2, y_back),
        (front_x + front_width / 2, y_front), (front_x - front_width / 2, y_front),
    ]
    pygame.draw.polygon(surface, color, polygon)
    pygame.draw.polygon(surface, NOTE_BORDER_COLOR, polygon, 2)
