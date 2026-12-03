
import pygame
import json
import math
from pathlib import Path

# ============================================================
# CONFIGURATION
# ============================================================

WIDTH = 1000
HEIGHT = 720
FPS = 60

BASE_DIR = Path(__file__).resolve().parent
SETTINGS_FILE = BASE_DIR / "settings.json"

AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac"}

STATE_MAIN_MENU = "main_menu"
STATE_SETTINGS = "settings"
STATE_LEVEL_SELECT = "level_select"
STATE_PLAYING = "playing"
STATE_RESULTS = "results"

LANE_COUNT = 4

VANISHING_X = WIDTH // 2
NOTE_SPAWN_Y = 100
HIT_LINE_Y = HEIGHT - 150

TRACK_TOP_WIDTH = 260
TRACK_BOTTOM_WIDTH = 760

NOTE_BOTTOM_HEIGHT = 30

NOTE_TRAVEL_MS = 2000

PERFECT_WINDOW_MS = 1000 / FPS
HIT_WINDOW_MS = 120

PERFECT_VISIBLE_MS = 200

END_LEVEL_DELAY_MS = 2500

RESET_HOLD_MS = 2000

ERROR_AUDIO_MS = 100

LANE_COLORS = [
    (230, 60, 60),
    (70, 220, 90),
    (40, 220, 230),
    (180, 70, 230),
]

PERFECT_COLOR = (255, 230, 50)
BACKGROUND = (15, 18, 28)
PANEL = (30, 34, 48)
TEXT = (245, 245, 250)
TEXT_DIM = (170, 175, 190)
WHITE = (255, 255, 255)
MISS_COLOR = (240, 80, 80)
GOOD_COLOR = (90, 230, 120)

DEFAULT_SETTINGS = {
    "column_1": "q",
    "column_2": "s",
    "column_3": "d",
    "column_4": "f",
    "reset": "r",
    "hold_to_reset": True,
    "show_key_below_row": True,
}


# ============================================================
# INITIALISATION PYGAME
# ============================================================

pygame.mixer.pre_init(44100, -16, 2, 512)
pygame.init()

screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Rhythm Game - 4 Lanes")
clock = pygame.time.Clock()

font_small = pygame.font.SysFont("arial", 18)
font = pygame.font.SysFont("arial", 24)
font_big = pygame.font.SysFont("arial", 40, bold=True)
font_title = pygame.font.SysFont("arial", 58, bold=True)

AUDIO_AVAILABLE = pygame.mixer.get_init() is not None


# ============================================================
# PARAMETRES
# ============================================================

def load_settings():
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            merged = DEFAULT_SETTINGS.copy()
            merged.update(data)
            return merged
        except Exception:
            pass

    save_settings(DEFAULT_SETTINGS.copy())
    return DEFAULT_SETTINGS.copy()


def save_settings(data):
    SETTINGS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


settings = load_settings()


def keycode_from_setting(name):
    key_name = settings[name]
    return pygame.key.key_code(key_name)


def key_name_from_code(code):
    return pygame.key.name(code)


# ============================================================
# OUTILS UI
# ============================================================

def clamp(v, a, b):
    return max(a, min(b, v))


def lerp(a, b, t):
    return a + (b - a) * t


def centered_text(text, used_font, y, color=TEXT):
    surf = used_font.render(text, True, color)
    rect = surf.get_rect(center=(WIDTH // 2, y))
    screen.blit(surf, rect)


def draw_button(text, rect, selected=False):
    mouse_hover = rect.collidepoint(pygame.mouse.get_pos())
    bg = (75, 85, 120) if selected or mouse_hover else (50, 56, 80)
    pygame.draw.rect(screen, bg, rect, border_radius=10)
    pygame.draw.rect(screen, (130, 140, 180), rect, 2, border_radius=10)
    surf = font.render(text, True, TEXT)
    screen.blit(surf, surf.get_rect(center=rect.center))


# ============================================================
# VALIDATION DES NIVEAUX
# ============================================================

def validate_level_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return False, None, f"JSON invalide : {e}"

    if "average_bpm" not in data:
        return False, None, "average_bpm manquant"

    try:
        bpm = float(data["average_bpm"])
        if bpm <= 0:
            raise ValueError
    except Exception:
        return False, None, "average_bpm invalide"

    if "notes" not in data or not isinstance(data["notes"], list):
        return False, None, "notes manquant ou invalide"

    columns = int(data.get("columns", 4))
    if columns != 4:
        return False, None, "le niveau doit avoir exactement 4 colonnes"

    for i, note in enumerate(data["notes"]):
        if not isinstance(note, dict):
            return False, None, f"note {i} invalide"

        if "column" not in note or "time_ms" not in note:
            return False, None, f"note {i}: column/time_ms manquant"

        try:
            col = int(note["column"])
            time_ms = float(note["time_ms"])
        except Exception:
            return False, None, f"note {i}: valeur invalide"

        if not 0 <= col <= 3:
            return False, None, f"note {i}: colonne hors limites"

        if time_ms < 0:
            return False, None, f"note {i}: time_ms négatif"

    return True, data, ""


def scan_levels():
    result = []

    for folder in sorted(BASE_DIR.iterdir(), key=lambda p: p.name.lower()):
        if not folder.is_dir():
            continue
        if folder.name.startswith(".") or folder.name == "__pycache__":
            continue

        json_files = [
            p for p in folder.iterdir()
            if p.is_file() and p.suffix.lower() == ".json"
        ]

        info = {
            "name": folder.name,
            "folder": folder,
            "valid": False,
            "reason": "",
            "data": None,
            "json_path": None,
            "audio_path": None,
            "audio_warning": "",
        }

        if len(json_files) == 0:
            info["reason"] = "aucun JSON"
            result.append(info)
            continue

        if len(json_files) > 1:
            info["reason"] = f"{len(json_files)} JSON"
            result.append(info)
            continue

        valid, data, reason = validate_level_json(json_files[0])
        if not valid:
            info["reason"] = reason
            result.append(info)
            continue

        info["json_path"] = json_files[0]
        info["data"] = data
        info["valid"] = True

        audio_files = [
            p for p in folder.iterdir()
            if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
        ]

        if len(audio_files) == 1:
            info["audio_path"] = audio_files[0]
        elif len(audio_files) == 0:
            info["audio_warning"] = "sans musique"
        else:
            info["audio_warning"] = f"{len(audio_files)} audios -> sans musique"

        result.append(info)

    return result


# ============================================================
# ETAT
# ============================================================

game_state = STATE_MAIN_MENU

main_menu_index = 0
settings_index = 0
level_index = 0
results_index = 0

levels = []
current_level = None

waiting_for_binding = None

notes = []

game_start_ticks = 0
music_started = False

level_duration_ms = 0
level_end_started = False
level_end_ticks = 0

notes_hit = 0
perfect_count = 0
miss_count = 0
combo = 0
max_combo = 0

last_judgement_text = ""
last_judgement_until = 0

reset_hold_start = None
reset_hold_progress = 0.0

audio_error_until = 0


# ============================================================
# NIVEAU
# ============================================================

def prepare_notes(data):
    prepared = []

    for raw in data["notes"]:
        prepared.append({
            "id": raw.get("id", len(prepared)),
            "lane": int(raw["column"]),
            "time_ms": float(raw["time_ms"]),
            "duration_ms": float(raw.get("duration_ms", 0)),
            "judged": False,
            "missed": False,
            "perfect": False,
            "perfect_until": 0,
        })

    prepared.sort(key=lambda n: n["time_ms"])
    return prepared


def calculate_level_duration(data):
    try:
        d = float(data.get("duration_ms", 0))
        if d > 0:
            return d
    except Exception:
        pass

    last = 0
    for n in data["notes"]:
        last = max(
            last,
            float(n.get("time_ms", 0)) + float(n.get("duration_ms", 0))
        )
    return last + 1000


def stop_music():
    if AUDIO_AVAILABLE:
        pygame.mixer.music.stop()


def play_level_music():
    if current_level is None:
        return

    audio_path = current_level.get("audio_path")

    print()
    print("========== DEBUG AUDIO ==========")
    print("Niveau :", current_level.get("name"))
    print("Chemin audio :", audio_path)
    print("Audio disponible :", AUDIO_AVAILABLE)

    if audio_path is None:
        print("[AUDIO] Aucun fichier audio détecté.")
        print("=================================")
        return

    print("Extension :", audio_path.suffix.lower())
    print("Existe :", audio_path.exists())
    print("Chemin complet :", audio_path.resolve())

    if not AUDIO_AVAILABLE:
        print("[AUDIO] pygame.mixer n'est pas disponible.")
        print("=================================")
        return

    try:
        pygame.mixer.music.stop()
        try:
            pygame.mixer.music.unload()
        except pygame.error:
            pass

        print("[AUDIO] Chargement...")
        pygame.mixer.music.load(str(audio_path.resolve()))
        print("[AUDIO] Chargement réussi.")

        pygame.mixer.music.set_volume(1.0)
        pygame.mixer.music.play()

        print("[AUDIO] Lecture demandée.")
        print("[AUDIO] get_busy() :", pygame.mixer.music.get_busy())

    except Exception as error:
        print("[ERREUR AUDIO]")
        print(type(error).__name__)
        print(error)

    print("=================================")
    print()


def start_level(level):
    global current_level
    current_level = level
    reset_level()


def reset_level():
    global notes
    global game_start_ticks
    global music_started
    global level_duration_ms
    global level_end_started, level_end_ticks
    global notes_hit, perfect_count, miss_count
    global combo, max_combo
    global last_judgement_text, last_judgement_until
    global reset_hold_start, reset_hold_progress
    global audio_error_until
    global game_state

    stop_music()

    notes = prepare_notes(current_level["data"])
    level_duration_ms = calculate_level_duration(current_level["data"])

    notes_hit = 0
    perfect_count = 0
    miss_count = 0
    combo = 0
    max_combo = 0

    last_judgement_text = ""
    last_judgement_until = 0

    level_end_started = False
    level_end_ticks = 0

    music_started = False

    reset_hold_start = None
    reset_hold_progress = 0.0

    audio_error_until = 0

    game_start_ticks = pygame.time.get_ticks()

    game_state = STATE_PLAYING


def get_song_time_ms():
    elapsed = pygame.time.get_ticks() - game_start_ticks
    return elapsed - NOTE_TRAVEL_MS


def update_music_start():
    global music_started

    if music_started:
        return

    if get_song_time_ms() >= 0:
        play_level_music()
        music_started = True


# ============================================================
#  AUDIO ERREUR
# ============================================================

def trigger_audio_mistake():
    """
    Pygame n'a pas de filtre low-pass temps réel intégré.
    On simule ici un effet "muffled" très court en réduisant
    fortement le volume pendant 0.1 sec.
    """
    global audio_error_until

    if not music_started:
        return

    if current_level is None or current_level.get("audio_path") is None:
        return

    audio_error_until = pygame.time.get_ticks() + ERROR_AUDIO_MS

    try:
        pygame.mixer.music.set_volume(0.18)
    except pygame.error:
        pass


def update_audio_mistake():
    global audio_error_until

    if audio_error_until == 0:
        return

    if pygame.time.get_ticks() >= audio_error_until:
        try:
            pygame.mixer.music.set_volume(1.0)
        except pygame.error:
            pass

        audio_error_until = 0


# ============================================================
# SCORE
# ============================================================

def current_score():
    return notes_hit * max_combo + perfect_count


def break_combo():
    global combo
    combo = 0


def show_judgement(text, duration_ms=350):
    global last_judgement_text, last_judgement_until
    last_judgement_text = text
    last_judgement_until = pygame.time.get_ticks() + duration_ms


# ============================================================
#  NOTES
# ============================================================

def handle_lane_press(lane):
    global notes_hit, perfect_count, combo, max_combo

    current_time = get_song_time_ms()

    candidates = [
        n for n in notes
        if n["lane"] == lane and not n["judged"]
    ]

    if not candidates:
        break_combo()
        trigger_audio_mistake()
        show_judgement("MISS")
        return

    # On prend la prochaine note temporelle de cette lane.
    note = min(candidates, key=lambda n: n["time_ms"])
    diff = current_time - note["time_ms"]

    # Trop tôt ou trop tard
    if abs(diff) > HIT_WINDOW_MS:
        break_combo()
        trigger_audio_mistake()
        show_judgement("MISS")
        return

    note["judged"] = True
    notes_hit += 1
    combo += 1
    max_combo = max(max_combo, combo)

    if abs(diff) <= PERFECT_WINDOW_MS:
        perfect_count += 1
        note["perfect"] = True
        note["perfect_until"] = pygame.time.get_ticks() + PERFECT_VISIBLE_MS
        show_judgement("PERFECT!", PERFECT_VISIBLE_MS)
    else:
        show_judgement("HIT")


def update_missed_notes():
    global miss_count

    current_time = get_song_time_ms()

    for note in notes:
        if note["judged"]:
            continue

        if current_time > note["time_ms"] + HIT_WINDOW_MS:
            note["judged"] = True
            note["missed"] = True
            miss_count += 1
            break_combo()
            trigger_audio_mistake()
            show_judgement("MISS")


# ============================================================
# RESET
# ============================================================

def update_reset():
    global reset_hold_start, reset_hold_progress

    reset_key = keycode_from_setting("reset")

    if not settings["hold_to_reset"]:
        reset_hold_start = None
        reset_hold_progress = 0.0
        return False

    keys = pygame.key.get_pressed()

    if keys[reset_key]:
        if reset_hold_start is None:
            reset_hold_start = pygame.time.get_ticks()

        elapsed = pygame.time.get_ticks() - reset_hold_start
        reset_hold_progress = clamp(elapsed / RESET_HOLD_MS, 0.0, 1.0)

        if elapsed >= RESET_HOLD_MS:
            reset_level()
            return True

    else:
        reset_hold_start = None
        reset_hold_progress = 0.0

    return False


# ============================================================
# FIN DE NIVEAU
# ============================================================

def update_level_end():
    global level_end_started, level_end_ticks, game_state

    if not level_end_started:
        if get_song_time_ms() >= level_duration_ms:
            level_end_started = True
            level_end_ticks = pygame.time.get_ticks()
            stop_music()

    else:
        if pygame.time.get_ticks() - level_end_ticks >= END_LEVEL_DELAY_MS:
            game_state = STATE_RESULTS



# ============================================================
# PERSPECTIVE
# ============================================================

def perspective_progress_from_y(y):
    """
    0 = fond / horizon
    1 = ligne de frappe
    """
    if HIT_LINE_Y == NOTE_SPAWN_Y:
        return 1.0

    return clamp(
        (y - NOTE_SPAWN_Y) / (HIT_LINE_Y - NOTE_SPAWN_Y),
        0.0,
        1.0
    )


def track_width_at_y(y):
    """
    Largeur totale des 4 pistes à une hauteur donnée.
    La piste s'élargit en se rapprochant du joueur.
    """
    t = perspective_progress_from_y(y)

    t = t ** 1.35

    return lerp(
        TRACK_TOP_WIDTH,
        TRACK_BOTTOM_WIDTH,
        t
    )


def track_left_at_y(y):
    return VANISHING_X - track_width_at_y(y) / 2


def lane_bounds_at_y(lane, y):
    """
    Renvoie le bord gauche et droit d'une lane à la hauteur y.
    """
    width = track_width_at_y(y)
    lane_width = width / LANE_COUNT
    left = track_left_at_y(y) + lane * lane_width
    right = left + lane_width
    return left, right


def lane_center_at_y(lane, y):
    left, right = lane_bounds_at_y(lane, y)
    return (left + right) / 2


def note_height_at_y(y):
    """
    Les notes sont très fines au fond et épaisses au premier plan.
    """
    t = perspective_progress_from_y(y)
    return lerp(5, NOTE_BOTTOM_HEIGHT, t ** 1.4)


# ============================================================
# DESSIN DU GAMEPLAY
# ============================================================

def note_y(note):
    song_time = get_song_time_ms()

    remaining = note["time_ms"] - song_time
    progress = 1.0 - remaining / NOTE_TRAVEL_MS

    # Perspective : mouvement visuel lent au fond puis plus rapide près du joueur.
    visual_progress = clamp(progress, 0.0, 1.0) ** 2.0

    y = lerp(
        NOTE_SPAWN_Y,
        HIT_LINE_Y,
        visual_progress
    )

    return y, progress


def draw_playfield():
    screen.fill(BACKGROUND)
    pygame.draw.rect(
        screen,
        (22, 25, 36),
        (0, NOTE_SPAWN_Y, WIDTH, HEIGHT - NOTE_SPAWN_Y)
    )
    top_y = NOTE_SPAWN_Y
    bottom_y = HIT_LINE_Y + 75

    for lane in range(LANE_COUNT):
        top_left, top_right = lane_bounds_at_y(lane, top_y)
        bottom_left, bottom_right = lane_bounds_at_y(lane, bottom_y)

        dark = tuple(max(0, c // 5) for c in LANE_COLORS[lane])

        polygon = [
            (int(top_left), top_y),
            (int(top_right), top_y),
            (int(bottom_right), bottom_y),
            (int(bottom_left), bottom_y),
        ]

        pygame.draw.polygon(screen, dark, polygon)
        pygame.draw.polygon(screen, LANE_COLORS[lane], polygon, 2)

    for i in range(LANE_COUNT + 1):
        top_width = track_width_at_y(top_y)
        bottom_width = track_width_at_y(bottom_y)

        top_x = VANISHING_X - top_width / 2 + i * (top_width / LANE_COUNT)
        bottom_x = VANISHING_X - bottom_width / 2 + i * (bottom_width / LANE_COUNT)

        pygame.draw.line(
            screen,
            (170, 175, 195),
            (int(top_x), top_y),
            (int(bottom_x), bottom_y),
            2
        )
    for i in range(12):
        t = i / 11
        perspective_t = t ** 2.2

        y = lerp(
            NOTE_SPAWN_Y + 10,
            HIT_LINE_Y,
            perspective_t
        )

        width = track_width_at_y(y)

        pygame.draw.line(
            screen,
            (65, 70, 90),
            (int(VANISHING_X - width / 2), int(y)),
            (int(VANISHING_X + width / 2), int(y)),
            1
        )
    hit_width = track_width_at_y(HIT_LINE_Y)

    pygame.draw.line(
        screen,
        WHITE,
        (
            int(VANISHING_X - hit_width / 2),
            HIT_LINE_Y
        ),
        (
            int(VANISHING_X + hit_width / 2),
            HIT_LINE_Y
        ),
        6
    )
    for lane in range(LANE_COUNT):
        left, right = lane_bounds_at_y(lane, HIT_LINE_Y)

        pad = 7

        hit_rect = pygame.Rect(
            int(left + pad),
            HIT_LINE_Y - 12,
            max(1, int(right - left - pad * 2)),
            24
        )

        pygame.draw.rect(
            screen,
            LANE_COLORS[lane],
            hit_rect,
            border_radius=5
        )

        pygame.draw.rect(
            screen,
            WHITE,
            hit_rect,
            2,
            border_radius=5
        )
    if settings["show_key_below_row"]:
        label_y = HIT_LINE_Y + 58

        for lane in range(LANE_COUNT):
            key = pygame.key.name(
                keycode_from_setting(f"column_{lane + 1}")
            ).upper()

            x = lane_center_at_y(lane, HIT_LINE_Y + 50)

            surf = font_big.render(
                key,
                True,
                LANE_COLORS[lane]
            )

            screen.blit(
                surf,
                surf.get_rect(
                    center=(int(x), label_y)
                )
            )


def draw_notes():
    now = pygame.time.get_ticks()

    for note in notes:
        if note["perfect"]:
            if now < note["perfect_until"]:
                left, right = lane_bounds_at_y(
                    note["lane"],
                    HIT_LINE_Y
                )

                pad = max(4, int((right - left) * 0.08))

                nr = pygame.Rect(
                    int(left + pad),
                    int(HIT_LINE_Y - NOTE_BOTTOM_HEIGHT / 2),
                    max(1, int(right - left - pad * 2)),
                    NOTE_BOTTOM_HEIGHT
                )

                pygame.draw.rect(
                    screen,
                    PERFECT_COLOR,
                    nr,
                    border_radius=6
                )

                pygame.draw.rect(
                    screen,
                    WHITE,
                    nr,
                    2,
                    border_radius=6
                )

            continue

        if note["judged"]:
            continue

        y, progress = note_y(note)

        if progress < 0 or progress > 1.15:
            continue

        draw_y = clamp(
            y,
            NOTE_SPAWN_Y,
            HIT_LINE_Y + 40
        )

        left, right = lane_bounds_at_y(
            note["lane"],
            draw_y
        )

        lane_width = right - left
        pad = max(2, lane_width * 0.08)

        note_height = note_height_at_y(draw_y)

        back_y = draw_y - note_height / 2
        front_y = draw_y + note_height / 2

        back_left, back_right = lane_bounds_at_y(
            note["lane"],
            back_y
        )

        front_left, front_right = lane_bounds_at_y(
            note["lane"],
            front_y
        )

        back_pad = max(2, (back_right - back_left) * 0.08)
        front_pad = max(2, (front_right - front_left) * 0.08)

        polygon = [
            (
                int(back_left + back_pad),
                int(back_y)
            ),
            (
                int(back_right - back_pad),
                int(back_y)
            ),
            (
                int(front_right - front_pad),
                int(front_y)
            ),
            (
                int(front_left + front_pad),
                int(front_y)
            ),
        ]

        pygame.draw.polygon(
            screen,
            LANE_COLORS[note["lane"]],
            polygon
        )

        pygame.draw.polygon(
            screen,
            WHITE,
            polygon,
            2
        )


def draw_hud():
    score_surf = font_big.render(f"Score : {current_score()}", True, TEXT)
    screen.blit(score_surf, (20, 20))

    combo_surf = font_big.render(f"Combo x{combo}", True, TEXT)
    screen.blit(combo_surf, (WIDTH - combo_surf.get_width() - 20, 20))

    stats = font_small.render(
        f"Hits {notes_hit}   Perfect {perfect_count}   Miss {miss_count}   Max combo {max_combo}",
        True,
        TEXT_DIM
    )
    screen.blit(stats, (20, 70))

    if pygame.time.get_ticks() < last_judgement_until:
        color = PERFECT_COLOR if last_judgement_text == "PERFECT!" else (
            MISS_COLOR if last_judgement_text == "MISS" else GOOD_COLOR
        )
        centered_text(last_judgement_text, font_big, HEIGHT // 2 - 60, color)

    if get_song_time_ms() < 0:
        seconds = abs(get_song_time_ms()) / 1000
        centered_text(f"Préparation... {seconds:.1f}", font, 42, TEXT_DIM)

    reset_label = pygame.key.name(keycode_from_setting("reset")).upper()

    if settings["hold_to_reset"]:
        msg = f"Maintenir {reset_label} 2 sec pour reset"
    else:
        msg = f"{reset_label} pour reset"

    surf = font_small.render(msg, True, TEXT_DIM)
    screen.blit(surf, (WIDTH - surf.get_width() - 20, HEIGHT - 30))

    if reset_hold_progress > 0:
        w = 220
        x = WIDTH - w - 20
        y = HEIGHT - 55

        pygame.draw.rect(screen, (45, 45, 60), (x, y, w, 12), border_radius=5)
        pygame.draw.rect(
            screen,
            PERFECT_COLOR,
            (x, y, int(w * reset_hold_progress), 12),
            border_radius=5
        )


# ============================================================
# MENUS
# ============================================================

def draw_main_menu():
    screen.fill(BACKGROUND)
    centered_text("RHYTHM GAME", font_title, 110)
    centered_text("4 lanes", font, 175, TEXT_DIM)

    rects = [
        pygame.Rect(WIDTH//2 - 170, 280, 340, 62),
        pygame.Rect(WIDTH//2 - 170, 365, 340, 62),
        pygame.Rect(WIDTH//2 - 170, 450, 340, 62),
    ]
    labels = ["Jouer", "Paramètres", "Quitter"]

    for i, (rect, label) in enumerate(zip(rects, labels)):
        draw_button(label, rect, i == main_menu_index)

    return rects


def draw_settings():
    screen.fill(BACKGROUND)
    centered_text("PARAMÈTRES", font_title, 70)

    labels = [
        ("Colonne 1", "column_1"),
        ("Colonne 2", "column_2"),
        ("Colonne 3", "column_3"),
        ("Colonne 4", "column_4"),
        ("Reset", "reset"),
    ]

    y = 150
    rects = []

    for i, (label, key) in enumerate(labels):
        row = pygame.Rect(220, y, 560, 50)
        selected = settings_index == i
        pygame.draw.rect(screen, (55, 62, 88) if selected else PANEL, row, border_radius=8)

        left = font.render(label, True, TEXT)
        screen.blit(left, (row.x + 15, row.y + 11))

        key_text = settings[key].upper()
        right = font.render(key_text, True, PERFECT_COLOR)
        screen.blit(right, (row.right - right.get_width() - 20, row.y + 11))

        rects.append(row)
        y += 58

    bool_items = [
        ("Hold to reset", "hold_to_reset"),
        ("Show key below row", "show_key_below_row"),
    ]

    for j, (label, key) in enumerate(bool_items):
        idx = len(labels) + j
        row = pygame.Rect(220, y, 560, 50)
        selected = settings_index == idx
        pygame.draw.rect(screen, (55, 62, 88) if selected else PANEL, row, border_radius=8)

        left = font.render(label, True, TEXT)
        screen.blit(left, (row.x + 15, row.y + 11))

        value = "ON" if settings[key] else "OFF"
        right = font.render(value, True, GOOD_COLOR if settings[key] else MISS_COLOR)
        screen.blit(right, (row.right - right.get_width() - 20, row.y + 11))

        rects.append(row)
        y += 58

    back_rect = pygame.Rect(WIDTH//2 - 170, 610, 340, 54)
    draw_button("Retour", back_rect, settings_index == 7)
    rects.append(back_rect)

    if waiting_for_binding is not None:
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 190))
        screen.blit(overlay, (0, 0))
        centered_text("APPUYEZ SUR UNE TOUCHE", font_big, HEIGHT // 2, PERFECT_COLOR)
        centered_text("Échap pour annuler", font_small, HEIGHT // 2 + 55, TEXT_DIM)

    return rects


def draw_level_select():
    screen.fill(BACKGROUND)
    centered_text("CHOISIR UNE MUSIQUE", font_title, 60)

    rects = []
    y = 130

    if not levels:
        centered_text("Aucun dossier de niveau trouvé.", font, HEIGHT//2, MISS_COLOR)
        centered_text("Crée un dossier à côté de main.py avec un JSON.", font_small, HEIGHT//2+40, TEXT_DIM)
        return rects

    start = max(0, level_index - 4)
    end = min(len(levels), start + 8)

    for i in range(start, end):
        level = levels[i]
        rect = pygame.Rect(130, y, 740, 58)
        selected = i == level_index

        pygame.draw.rect(screen, (65, 74, 105) if selected else PANEL, rect, border_radius=8)

        name = font.render(level["name"], True, TEXT)
        screen.blit(name, (rect.x + 14, rect.y + 7))

        if not level["valid"]:
            status = "BLOQUÉ - " + level["reason"]
            color = MISS_COLOR
        elif level["audio_path"] is None:
            status = "Jouable - " + level["audio_warning"]
            color = PERFECT_COLOR
        else:
            status = "Jouable"
            color = GOOD_COLOR

        st = font_small.render(status, True, color)
        screen.blit(st, (rect.x + 14, rect.y + 34))

        rects.append((i, rect))
        y += 65

    centered_text("Entrée : jouer   Échap : retour", font_small, HEIGHT - 28, TEXT_DIM)
    return rects


def draw_results():
    screen.fill(BACKGROUND)
    centered_text("NIVEAU TERMINÉ", font_title, 95)

    centered_text(f"Score : {current_score()}", font_big, 220)
    centered_text(f"Notes touchées : {notes_hit}", font, 290)
    centered_text(f"Perfect : {perfect_count}", font, 330)
    centered_text(f"Combo max : {max_combo}", font, 370)
    centered_text(f"Miss : {miss_count}", font, 410)

    replay = pygame.Rect(WIDTH//2 - 170, 500, 340, 58)
    menu = pygame.Rect(WIDTH//2 - 170, 575, 340, 58)

    draw_button("Rejouer", replay, results_index == 0)
    draw_button("Menu principal", menu, results_index == 1)

    return replay, menu


# ============================================================
# BOUCLE PRINCIPALE
# ============================================================

running = True

while running:
    events = pygame.event.get()

    for event in events:
        if event.type == pygame.QUIT:
            running = False
            continue

        # ----------------------------------------------------
        # MAIN MENU
        # ----------------------------------------------------
        if game_state == STATE_MAIN_MENU:
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_UP, pygame.K_z, pygame.K_w):
                    main_menu_index = (main_menu_index - 1) % 3

                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    main_menu_index = (main_menu_index + 1) % 3

                elif event.key == pygame.K_RETURN:
                    if main_menu_index == 0:
                        levels = scan_levels()
                        level_index = 0
                        game_state = STATE_LEVEL_SELECT

                    elif main_menu_index == 1:
                        settings_index = 0
                        game_state = STATE_SETTINGS

                    else:
                        running = False

        # ----------------------------------------------------
        # SETTINGS
        # ----------------------------------------------------
        elif game_state == STATE_SETTINGS:
            if waiting_for_binding is not None:
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        waiting_for_binding = None
                    else:
                        settings[waiting_for_binding] = pygame.key.name(event.key)
                        save_settings(settings)
                        waiting_for_binding = None
                continue

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    game_state = STATE_MAIN_MENU

                elif event.key == pygame.K_UP:
                    settings_index = (settings_index - 1) % 8

                elif event.key == pygame.K_DOWN:
                    settings_index = (settings_index + 1) % 8

                elif event.key == pygame.K_RETURN:
                    if 0 <= settings_index <= 4:
                        waiting_for_binding = [
                            "column_1",
                            "column_2",
                            "column_3",
                            "column_4",
                            "reset",
                        ][settings_index]

                    elif settings_index == 5:
                        settings["hold_to_reset"] = not settings["hold_to_reset"]
                        save_settings(settings)

                    elif settings_index == 6:
                        settings["show_key_below_row"] = not settings["show_key_below_row"]
                        save_settings(settings)

                    elif settings_index == 7:
                        game_state = STATE_MAIN_MENU

        # ----------------------------------------------------
        # LEVEL SELECT
        # ----------------------------------------------------
        elif game_state == STATE_LEVEL_SELECT:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    game_state = STATE_MAIN_MENU

                elif event.key == pygame.K_UP and levels:
                    level_index = (level_index - 1) % len(levels)

                elif event.key == pygame.K_DOWN and levels:
                    level_index = (level_index + 1) % len(levels)

                elif event.key == pygame.K_RETURN and levels:
                    selected = levels[level_index]
                    if selected["valid"]:
                        start_level(selected)

        # ----------------------------------------------------
        # PLAYING
        # ----------------------------------------------------
        elif game_state == STATE_PLAYING:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    stop_music()
                    game_state = STATE_MAIN_MENU
                    continue

                # Reset immédiat si hold_to_reset == False
                if not settings["hold_to_reset"] and event.key == keycode_from_setting("reset"):
                    reset_level()
                    continue

                lane_keys = [
                    keycode_from_setting("column_1"),
                    keycode_from_setting("column_2"),
                    keycode_from_setting("column_3"),
                    keycode_from_setting("column_4"),
                ]

                for lane, keycode in enumerate(lane_keys):
                    if event.key == keycode:
                        handle_lane_press(lane)
                        break

        # ----------------------------------------------------
        # RESULTS
        # ----------------------------------------------------
        elif game_state == STATE_RESULTS:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_UP:
                    results_index = (results_index - 1) % 2
                elif event.key == pygame.K_DOWN:
                    results_index = (results_index + 1) % 2
                elif event.key == pygame.K_ESCAPE:
                    game_state = STATE_MAIN_MENU
                elif event.key == pygame.K_RETURN:
                    if results_index == 0:
                        reset_level()
                    else:
                        game_state = STATE_MAIN_MENU

    # ========================================================
    # UPDATE GAME
    # ========================================================
    if game_state == STATE_PLAYING:
        update_music_start()
        update_audio_mistake()

        reset_done = update_reset()

        if not reset_done:
            update_missed_notes()
            update_level_end()

    # ========================================================
    # DRAW
    # ========================================================
    if game_state == STATE_MAIN_MENU:
        rects = draw_main_menu()

        for event in events:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for i, rect in enumerate(rects):
                    if rect.collidepoint(event.pos):
                        main_menu_index = i
                        if i == 0:
                            levels = scan_levels()
                            level_index = 0
                            game_state = STATE_LEVEL_SELECT
                        elif i == 1:
                            settings_index = 0
                            game_state = STATE_SETTINGS
                        else:
                            running = False

    elif game_state == STATE_SETTINGS:
        rects = draw_settings()

        if waiting_for_binding is None:
            for event in events:
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    for i, rect in enumerate(rects):
                        if rect.collidepoint(event.pos):
                            settings_index = i

                            if 0 <= i <= 4:
                                waiting_for_binding = [
                                    "column_1",
                                    "column_2",
                                    "column_3",
                                    "column_4",
                                    "reset",
                                ][i]

                            elif i == 5:
                                settings["hold_to_reset"] = not settings["hold_to_reset"]
                                save_settings(settings)

                            elif i == 6:
                                settings["show_key_below_row"] = not settings["show_key_below_row"]
                                save_settings(settings)

                            elif i == 7:
                                game_state = STATE_MAIN_MENU
                            break

    elif game_state == STATE_LEVEL_SELECT:
        rects = draw_level_select()

        for event in events:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for i, rect in rects:
                    if rect.collidepoint(event.pos):
                        level_index = i
                        if levels[i]["valid"]:
                            start_level(levels[i])
                        break

    elif game_state == STATE_PLAYING:
        draw_playfield()
        draw_notes()
        draw_hud()

        if level_end_started:
            centered_text("Fin du morceau...", font_big, HEIGHT // 2 + 10, TEXT_DIM)

    elif game_state == STATE_RESULTS:
        replay_rect, menu_rect = draw_results()

        for event in events:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if replay_rect.collidepoint(event.pos):
                    reset_level()
                elif menu_rect.collidepoint(event.pos):
                    game_state = STATE_MAIN_MENU

    pygame.display.flip()
    clock.tick(FPS)

stop_music()
pygame.quit()
