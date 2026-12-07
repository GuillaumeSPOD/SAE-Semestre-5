import pygame
import math
import json
import os
import queue
import sqlite3
import numpy as np
from pathlib import Path

from network.session import (
    GameSession,
    adapt_level_for_main,
    score_dodge_run,
)


# ============================================================
# CONFIGURATION GÉNÉRALE
# ============================================================

WIDTH = 1000
HEIGHT = 700
FPS = 60

NB_LANES = 4

# Gameplay rythme 4 pistes
NOTE_TRAVEL_BEATS = 4.0
NOTE_WIDTH_RATIO = 0.82
NOTE_MAX_DEPTH = 34

# Fenêtres de jugement
PERFECT_WINDOW_MS = 1000.0 / FPS
HIT_WINDOW_MS = 120.0
PERFECT_VISIBLE_MS = 200
AUDIO_MISTAKE_MS = 100

LANE_COLORS = [
    (230, 60, 60),    # rouge
    (70, 220, 90),    # vert
    (40, 220, 230),   # cyan
    (180, 70, 230),   # violet
]
PERFECT_COLOR = (255, 230, 50)

# Temps attendu après la fin du JSON avant
# l'écran des résultats.
END_LEVEL_DELAY = 3.0

# Temps pendant lequel R doit être maintenu.
RESET_HOLD_TIME = 2.0


# ============================================================
# TYPES DE FICHIERS AUDIO ACCEPTÉS (j'en connais pas plus)
# ============================================================

AUDIO_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".ogg",
    ".flac"
}


# ============================================================
# CHEMIN DU PROGRAMME
# ============================================================

BASE_DIR = Path(__file__).resolve().parent


# ============================================================
# INITIALISATION PYGAME
# ============================================================

pygame.init()

screen = pygame.display.set_mode(
    (WIDTH, HEIGHT)
)

pygame.display.set_caption(
    "BeatForge"
)

clock = pygame.time.Clock()


# ============================================================
# INITIALISATION AUDIO
# ============================================================

AUDIO_AVAILABLE = True

try:
    pygame.mixer.init()

except pygame.error as error:

    print(
        "[AUDIO] Impossible d'initialiser le son :",
        error
    )

    AUDIO_AVAILABLE = False


# ============================================================
# POLICES
# ============================================================

font_small = pygame.font.SysFont(
    "arial",
    18
)

font = pygame.font.SysFont(
    "arial",
    24
)

font_big = pygame.font.SysFont(
    "arial",
    38,
    bold=True
)

font_title = pygame.font.SysFont(
    "arial",
    62,
    bold=True
)


# ============================================================
# COULEURS
# ============================================================

BACKGROUND_COLOR = (16, 19, 30)

SKY_COLOR = (20, 25, 40)
GROUND_COLOR = (45, 50, 60)

ROAD_COLOR_1 = (55, 60, 70)
ROAD_COLOR_2 = (65, 70, 80)

LINE_COLOR = (180, 180, 190)

PLAYER_COLOR = (255, 80, 80)
PLAYER_BORDER_COLOR = (255, 220, 220)

SHADOW_COLOR = (25, 25, 30)

NOTE_COLOR = (80, 190, 255)
NOTE_BORDER_COLOR = (190, 235, 255)

HIT_NOTE_COLOR = (255, 70, 70)

TEXT_COLOR = (255, 255, 255)
TEXT_SECONDARY = (180, 185, 200)

BUTTON_COLOR = (55, 60, 80)
BUTTON_HOVER_COLOR = (80, 90, 120)

VALID_COLOR = (90, 220, 120)
INVALID_COLOR = (230, 80, 80)

WARNING_COLOR = (255, 200, 80)


# ============================================================
# PERSPECTIVE
# ============================================================

HORIZON_Y = 150

VANISHING_X = WIDTH // 2

ROAD_BOTTOM_WIDTH = 760
ROAD_TOP_WIDTH = 220

HIT_LINE_Y = HEIGHT - 120
ROAD_BOTTOM_Y = HIT_LINE_Y + 70

PLAYER_BASE_Y = HIT_LINE_Y

# ============================================================
# VISUALISEUR AUDIO
# ============================================================

VISUALIZER_BAR_COUNT = 48

VISUALIZER_MAX_HEIGHT = 150

VISUALIZER_MIN_HEIGHT = 4

VISUALIZER_WIDTH = 900

VISUALIZER_BASE_Y = HORIZON_Y

VISUALIZER_SMOOTHING = 0.20

# ============================================================
# ÉTATS DU PROGRAMME
# ============================================================

STATE_MAIN_MENU = "main_menu"
STATE_MULTIPLAYER_SETUP = "multiplayer_setup"
STATE_MULTIPLAYER_CONNECTING = "multiplayer_connecting"
STATE_MULTIPLAYER_ROOMS = "multiplayer_rooms"
STATE_MULTIPLAYER_LOBBY = "multiplayer_lobby"
STATE_LEVEL_SELECT = "level_select"
STATE_SONG_SELECT = "song_select"
STATE_SETTINGS = "settings"
STATE_IMPORTING = "importing"
STATE_PLAYING = "playing"
STATE_RESULTS = "results"

game_state = STATE_MAIN_MENU


# ============================================================
# VARIABLES DU MENU
# ============================================================

main_menu_index = 0

MAIN_MENU_OPTIONS = [
    "Jouer",
    "Multijoueur",
    "Importer un WAV",
    "Paramètres",
    "Quitter"
]
multiplayer_host = os.environ.get("GAME_SERVER_HOST", "10.1.136.50")
multiplayer_name = os.environ.get("PLAYER_NAME", "Joueur")
multiplayer_field = 0
multiplayer_error = ""
multiplayer_session = None
multiplayer_rooms = []
multiplayer_room_index = 0
multiplayer_players = {}
multiplayer_local_player_id = None
multiplayer_results = []
multiplayer_active = False
multiplayer_finish_sent = False
multiplayer_music_started = False
multiplayer_combo = 0
multiplayer_max_combo = 0
multiplayer_last_score_sent = 0

levels = []

selected_level_index = 0
stored_songs = []
selected_song_index = 0
selected_difficulty_index = 1
DIFFICULTY_PRESETS = (20, 40, 60, 80)
DIFFICULTY_LABELS = ("Facile", "Normal", "Difficile", "Expert")
settings_index = 0
music_volume = 0.7
selected_difficulty = 40

# Contrôles de jeu configurables
lane_key_names = ["q", "s", "d", "f"]
reset_key_name = "r"
hold_to_reset = True
show_key_below_row = True
waiting_for_keybind = None

level_select_message = ""
import_message = ""
active_import = None
database_connection = None


# ============================================================
# VARIABLES DU NIVEAU
# ============================================================

current_level = None
notes = []
average_bpm = 120.0
note_travel_ms = 2000
level_duration_ms = 0
game_start_ticks = 0

# Score rythme
notes_hit = 0
perfect_count = 0
miss_count = 0
combo = 0
max_combo = 0
# Conservé pour compatibilité avec quelques parties de l'ancien code.
damage_count = 0

last_judgement_text = ""
last_judgement_until = 0
audio_mistake_until = 0

level_finished = False
level_end_wait_start = None

visualizer_available = False
visualizer_samples = []
visualizer_bars = [
    0.0
    for _ in range(VISUALIZER_BAR_COUNT)
]

# Reset
r_hold_start = None
r_hold_progress = 0.0

# ============================================================
# OUTILS
# ============================================================

def clamp(value, minimum, maximum):
    return max(
        minimum,
        min(maximum, value)
    )


def lerp(a, b, t):
    return a + (b - a) * t


def settings_file_path():
    return Path.home() / ".beatforge" / "settings.json"


def load_app_settings():

    global music_volume
    global selected_difficulty
    global selected_difficulty_index
    global lane_key_names
    global reset_key_name
    global hold_to_reset
    global show_key_below_row

    path = settings_file_path()
    if not path.is_file():
        return

    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            raise ValueError("Le fichier de parametres doit contenir un objet JSON.")

        volume = settings.get("music_volume", music_volume)
        difficulty = settings.get("difficulty", selected_difficulty)

        if (
            isinstance(volume, (int, float))
            and not isinstance(volume, bool)
            and math.isfinite(volume)
        ):
            music_volume = clamp(float(volume), 0.0, 1.0)

        if isinstance(difficulty, int) and difficulty in DIFFICULTY_PRESETS:
            selected_difficulty = difficulty
            selected_difficulty_index = DIFFICULTY_PRESETS.index(difficulty)

        loaded_keys = settings.get("lane_keys", lane_key_names)
        if (
            isinstance(loaded_keys, list)
            and len(loaded_keys) == 4
            and all(isinstance(key, str) and key for key in loaded_keys)
        ):
            # Valide également les noms auprès de pygame.
            for key in loaded_keys:
                pygame.key.key_code(key)
            lane_key_names = loaded_keys[:]

        loaded_reset = settings.get("reset_key", reset_key_name)
        if isinstance(loaded_reset, str) and loaded_reset:
            pygame.key.key_code(loaded_reset)
            reset_key_name = loaded_reset

        hold_to_reset = bool(settings.get("hold_to_reset", hold_to_reset))
        show_key_below_row = bool(
            settings.get("show_key_below_row", show_key_below_row)
        )

    except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
        print(f"[PARAMETRES] Impossible de lire {path}: {error}")


def save_app_settings():

    path = settings_file_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({
                "music_volume": music_volume,
                "difficulty": selected_difficulty,
                "lane_keys": lane_key_names,
                "reset_key": reset_key_name,
                "hold_to_reset": hold_to_reset,
                "show_key_below_row": show_key_below_row,
            }, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as error:
        print(f"[PARAMETRES] Impossible d'enregistrer {path}: {error}")


def set_music_volume(value):

    global music_volume

    music_volume = clamp(float(value), 0.0, 1.0)
    if AUDIO_AVAILABLE and pygame.mixer.get_init():
        pygame.mixer.music.set_volume(music_volume)
    save_app_settings()


def set_selected_difficulty(index):

    global selected_difficulty
    global selected_difficulty_index

    selected_difficulty_index = index % len(DIFFICULTY_PRESETS)
    selected_difficulty = DIFFICULTY_PRESETS[selected_difficulty_index]
    save_app_settings()


def lane_key_code(lane):
    return pygame.key.key_code(lane_key_names[lane])


def reset_key_code():
    return pygame.key.key_code(reset_key_name)


def assign_keybind(binding_index, key_code):
    """Assigne une touche. Les doublons sont autorisés volontairement."""
    global reset_key_name

    name = pygame.key.name(key_code)
    if binding_index < 4:
        lane_key_names[binding_index] = name
    else:
        reset_key_name = name
    save_app_settings()


def ensure_database_connection():

    global database_connection

    if database_connection is None:
        from data import db

        database_connection = db.connect()
    return database_connection


def scan_stored_songs():

    from config import SONGS_DIR
    from data import repo

    connection = ensure_database_connection()
    songs = repo.list_songs(connection)
    for song in songs:
        song["audio_path"] = SONGS_DIR / song["filename"]
        song["levels"] = repo.list_levels(connection, song["id"])
        song["audio_supported"] = (
            song["audio_path"].is_file()
            and song["audio_path"].suffix.lower() == ".wav"
        )
        song["available_difficulties"] = sorted({
            level["difficulty"] for level in song["levels"]
        })
    return songs


def open_song_library():

    global game_state
    global selected_song_index
    global stored_songs

    # La bibliothèque "Jouer" utilise uniquement la base SQLite
    # et les fichiers gérés par la version équipe.
    #
    # On ne retombe plus sur scan_levels() / les dossiers locaux :
    # l'import WAV et la base de données restent la source de vérité.
    try:
        stored_songs = scan_stored_songs()

        if stored_songs:
            selected_song_index = min(
                selected_song_index,
                len(stored_songs) - 1,
            )
        else:
            selected_song_index = 0

        game_state = STATE_SONG_SELECT

    except (OSError, sqlite3.Error) as error:
        print(f"[BIBLIOTHEQUE] Impossible de lire la base : {error}")
        stored_songs = []
        selected_song_index = 0
        game_state = STATE_SONG_SELECT


def draw_centered_text(
    text,
    used_font,
    y,
    color=TEXT_COLOR
):

    surface = used_font.render(
        text,
        True,
        color
    )

    x = (
        WIDTH // 2
        - surface.get_width() // 2
    )

    screen.blit(
        surface,
        (x, y)
    )


# ============================================================
# BOUTON
# ============================================================

def draw_button(
    text,
    center_x,
    y,
    width=300,
    height=60,
    selected=False
):

    rect = pygame.Rect(
        0,
        0,
        width,
        height
    )

    rect.centerx = center_x
    rect.y = y

    mouse_pos = pygame.mouse.get_pos()

    hovered = rect.collidepoint(
        mouse_pos
    )

    if hovered or selected:
        color = BUTTON_HOVER_COLOR
    else:
        color = BUTTON_COLOR

    pygame.draw.rect(
        screen,
        color,
        rect,
        border_radius=10
    )

    pygame.draw.rect(
        screen,
        (130, 140, 175),
        rect,
        2,
        border_radius=10
    )

    text_surface = font.render(
        text,
        True,
        TEXT_COLOR
    )

    text_rect = text_surface.get_rect(
        center=rect.center
    )

    screen.blit(
        text_surface,
        text_rect
    )

    return rect


# ============================================================
# VALIDATION JSON
# ============================================================

def validate_json(json_path):

    try:
        with open(json_path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except Exception as error:
        return False, None, f"JSON invalide : {error}"

    if "average_bpm" not in data:
        return False, None, "average_bpm manquant"

    try:
        bpm = float(data["average_bpm"])
    except (TypeError, ValueError):
        return False, None, "average_bpm invalide"

    if bpm <= 0:
        return False, None, "average_bpm doit être > 0"

    if "notes" not in data or not isinstance(data["notes"], list):
        return False, None, "notes doit être une liste"

    try:
        columns = int(data.get("columns", 4))
    except (TypeError, ValueError):
        return False, None, "columns invalide"

    if columns != 4:
        return False, None, "Le gameplay nécessite exactement 4 colonnes"

    for index, note in enumerate(data["notes"]):
        if not isinstance(note, dict):
            return False, None, f"note {index} invalide"

        if "time_ms" not in note:
            return False, None, f"time_ms manquant note {index}"

        if "column" not in note:
            return False, None, f"column manquant note {index}"

        try:
            time_ms = float(note["time_ms"])
            column = int(note["column"])
        except (ValueError, TypeError):
            return False, None, f"note {index} contient une valeur invalide"

        if time_ms < 0:
            return False, None, f"time_ms négatif note {index}"

        if not 0 <= column < 4:
            return False, None, f"column hors limites note {index}"

    return True, data, ""


# ============================================================
# RECHERCHE DES NIVEAUX
# ============================================================
# ============================================================
# RECHERCHE DES NIVEAUX
# ============================================================

def scan_levels():

    found_levels = []

    for item in BASE_DIR.iterdir():

        if not item.is_dir():
            continue

        # Ignore certains dossiers inutiles.
        if item.name.startswith("."):
            continue

        if item.name == "__pycache__":
            continue

        level_info = {

            "name": item.name,

            "folder": item,

            "valid": False,

            "reason": "",

            "json_path": None,

            "audio_path": None,

            "audio_warning": "",

            "data": None
        }

        # ----------------------------------------------------
        # JSON
        # ----------------------------------------------------

        json_files = [

            file

            for file in item.iterdir()

            if (
                file.is_file()
                and
                file.suffix.lower() == ".json"
            )
        ]

        if len(json_files) == 0:

            level_info["reason"] = (
                "Aucun fichier JSON"
            )

            found_levels.append(
                level_info
            )

            continue

        if len(json_files) > 1:

            level_info["reason"] = (
                f"{len(json_files)} fichiers JSON"
            )

            found_levels.append(
                level_info
            )

            continue

        json_path = json_files[0]

        valid, data, error = validate_json(
            json_path
        )

        if not valid:

            level_info["reason"] = error

            found_levels.append(
                level_info
            )

            continue

        level_info["json_path"] = (
            json_path
        )

        level_info["data"] = data

        # ----------------------------------------------------
        # AUDIO
        # ----------------------------------------------------

        audio_files = [

            file

            for file in item.iterdir()

            if (
                file.is_file()
                and
                file.suffix.lower()
                in AUDIO_EXTENSIONS
            )
        ]

        if len(audio_files) == 1:

            level_info["audio_path"] = (
                audio_files[0]
            )

        elif len(audio_files) == 0:

            level_info["audio_warning"] = (
                "Aucun fichier audio - jeu sans musique"
            )

        else:

            level_info["audio_warning"] = (
                f"{len(audio_files)} fichiers audio - jeu sans musique"
            )

        # ----------------------------------------------------
        # NIVEAU VALIDE
        # ----------------------------------------------------

        level_info["valid"] = True

        found_levels.append(
            level_info
        )

    # Ordre alphabétique
    found_levels.sort(
        key=lambda x: x["name"].lower()
    )

    return found_levels


def import_wav_from_dialog():

    global active_import
    global database_connection
    global game_state
    global import_message

    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError as error:
        import_message = (
            "Boite de selection indisponible. "
            "Installe tkinter (python3-tk sous Ubuntu)."
        )
        print(f"[IMPORT] {error}")
        game_state = STATE_IMPORTING
        return

    try:
        dialog_root = tk.Tk()
        dialog_root.withdraw()
        dialog_root.attributes("-topmost", True)
        try:
            audio_path = filedialog.askopenfilename(
                title="Choisir un fichier WAV",
                filetypes=[("Fichiers WAV", "*.wav")],
            )
        finally:
            dialog_root.destroy()
    except (OSError, RuntimeError, tk.TclError) as error:
        import_message = (
            "Boite de selection indisponible. "
            "Installe tkinter (python3-tk sous Ubuntu)."
        )
        print(f"[IMPORT] {error}")
        game_state = STATE_IMPORTING
        return

    if not audio_path:
        return

    try:
        from utils.importer import SongImport

        connection = ensure_database_connection()
        active_import = SongImport(
            connection,
            audio_path,
            selected_difficulty,
        )
        import_message = active_import.message
        game_state = STATE_IMPORTING
    except (ImportError, OSError, sqlite3.Error, ValueError) as error:
        active_import = None
        import_message = f"Import impossible : {error}"
        game_state = STATE_IMPORTING


def start_imported_level(level_id):

    from utils.importer import load_generated_level

    start_level(
        load_generated_level(ensure_database_connection(), level_id)
    )


def start_selected_song(song):

    global active_import
    global game_state
    global import_message

    audio_path = song["audio_path"]
    if not song["audio_supported"]:
        active_import = None
        import_message = (
            f"Fichier WAV introuvable ou format non pris en charge : {audio_path}"
        )
        game_state = STATE_IMPORTING
        return

    try:
        from utils.importer import SongImport

        active_import = SongImport(
            ensure_database_connection(),
            audio_path,
            selected_difficulty,
        )
        import_message = (
            f"{song['title']} - difficulte {selected_difficulty}: "
            f"{active_import.message}"
        )
        game_state = STATE_IMPORTING
    except (OSError, sqlite3.Error, ValueError) as error:
        active_import = None
        import_message = f"Impossible de charger la musique : {error}"
        game_state = STATE_IMPORTING


def update_audio_import():

    global active_import
    global game_state
    global import_message

    if active_import is None:
        return

    try:
        status = active_import.update()
        import_message = active_import.message
        if status == active_import.DONE:
            level_id = active_import.level_id
            active_import = None
            start_imported_level(level_id)
        elif status == active_import.ERROR:
            active_import = None
    except (OSError, sqlite3.Error, ValueError) as error:
        active_import = None
        import_message = f"Impossible de charger le niveau : {error}"
        game_state = STATE_IMPORTING


# ============================================================
# PRÉPARATION DU NIVEAU - 4 COLONNES DIRECTES
# ============================================================

def prepare_notes(data):

    prepared = []

    for raw_note in data["notes"]:
        prepared.append({
            "id": raw_note.get("id", len(prepared)),
            "lane": int(raw_note.get("column", 0)),
            "time_ms": float(raw_note.get("time_ms", 0)),
            "duration_ms": float(raw_note.get("duration_ms", 0)),
            "judged": False,
            "missed": False,
            "perfect": False,
            "perfect_until": 0,
        })

    prepared.sort(key=lambda note: note["time_ms"])
    return prepared


# ============================================================
# DURÉE DU NIVEAU
# ============================================================
# ============================================================
# DURÉE DU NIVEAU
# ============================================================

def calculate_level_duration(data):

    # --------------------------------------------------------
    # On privilégie duration_ms global du JSON.
    # --------------------------------------------------------

    if "duration_ms" in data:

        try:

            duration = float(
                data["duration_ms"]
            )

            if duration > 0:
                return duration

        except (
            ValueError,
            TypeError
        ):
            pass

    # --------------------------------------------------------
    # Sinon dernière note.
    # --------------------------------------------------------

    max_time = 0

    for note in data["notes"]:

        time_ms = float(
            note.get(
                "time_ms",
                0
            )
        )

        duration_ms = float(
            note.get(
                "duration_ms",
                0
            )
        )

        end = (
            time_ms
            + duration_ms
        )

        if end > max_time:
            max_time = end

    return max_time


# ============================================================
# MUSIQUE
# ============================================================

def stop_music():

    if not AUDIO_AVAILABLE:
        return

    pygame.mixer.music.stop()


def play_level_music():

    if current_level is None:
        print("[AUDIO] Aucun niveau chargé.")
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
        pygame.mixer.music.unload()

    except pygame.error:
        pass

    try:
        print("[AUDIO] Chargement...")

        pygame.mixer.music.load(
            str(audio_path.resolve())
        )

        print("[AUDIO] Chargement réussi.")

        pygame.mixer.music.set_volume(music_volume)

        pygame.mixer.music.play()

        print("[AUDIO] Lecture demandée.")

        # Vérification immédiate
        print(
            "[AUDIO] get_busy() :",
            pygame.mixer.music.get_busy()
        )

    except Exception as error:

        print()
        print("[ERREUR AUDIO]")
        print(type(error).__name__)
        print(error)

    print("=================================")
    print()


# ============================================================
# DÉMARRAGE / RESET NIVEAU
# ============================================================

def start_level(level):

    global current_level

    current_level = level

    reset_level()


def reset_level(
    *,
    start_delay_ms=0,
    start_audio=True,
    scheduled_start_ticks=None,
    prepare_visualizer=True,
):

    global notes
    global average_bpm
    global note_travel_ms
    global level_duration_ms
    global notes_hit
    global perfect_count
    global miss_count
    global combo
    global max_combo
    global damage_count
    global last_judgement_text
    global last_judgement_until
    global audio_mistake_until
    global game_start_ticks
    global level_finished
    global level_end_wait_start
    global r_hold_start
    global r_hold_progress
    global game_state
    global multiplayer_music_started
    global multiplayer_combo
    global multiplayer_max_combo
    global multiplayer_finish_sent

    stop_music()

    data = current_level["data"]

    average_bpm = float(data["average_bpm"])
    beat_duration = 60.0 / average_bpm
    note_travel_ms = beat_duration * NOTE_TRAVEL_BEATS * 1000.0

    notes = prepare_notes(data)
    level_duration_ms = calculate_level_duration(data)

    notes_hit = 0
    perfect_count = 0
    miss_count = 0
    combo = 0
    max_combo = 0
    damage_count = 0
    multiplayer_combo = 0
    multiplayer_max_combo = 0
    multiplayer_finish_sent = False

    last_judgement_text = ""
    last_judgement_until = 0
    audio_mistake_until = 0

    level_finished = False
    level_end_wait_start = None

    r_hold_start = None
    r_hold_progress = 0.0

    if prepare_visualizer:
        prepare_audio_visualizer(current_level["audio_path"])

    # La musique ne démarre plus immédiatement : on laisse d'abord les notes
    # parcourir la piste. game_start_ticks représente l'instant t=0 de la musique.
    multiplayer_music_started = False

    if scheduled_start_ticks is not None:
        game_start_ticks = scheduled_start_ticks
    else:
        game_start_ticks = (
            pygame.time.get_ticks()
            + int(note_travel_ms)
            + int(start_delay_ms)
        )

    game_state = STATE_PLAYING

    print()
    print("=" * 60)
    print("NIVEAU :", current_level["name"])
    print("BPM :", average_bpm)
    print("Notes :", len(notes))
    print("Durée :", level_duration_ms / 1000, "secondes")
    print("Pré-roll :", note_travel_ms / 1000, "secondes")
    if current_level["audio_path"]:
        print("Musique :", current_level["audio_path"].name)
    else:
        print("Musique : aucune")
    print("=" * 60)


# ============================================================
# TEMPS DU NIVEAU
# ============================================================
# ============================================================
# TEMPS DU NIVEAU
# ============================================================

def get_song_time_ms():

    return (
        pygame.time.get_ticks()
        - game_start_ticks
    )


# ============================================================
# PERSPECTIVE
# ============================================================

def get_road_width(y):

    t = (

        (y - HORIZON_Y)

        /

        (
            ROAD_BOTTOM_Y
            - HORIZON_Y
        )

    )

    t = clamp(
        t,
        0,
        1
    )

    return lerp(
        ROAD_TOP_WIDTH,
        ROAD_BOTTOM_WIDTH,
        t
    )


def get_road_left(y):

    return (
        VANISHING_X
        - get_road_width(y) / 2
    )


def lane_x(
    lane,
    y
):

    road_width = (
        get_road_width(y)
    )

    lane_width = (
        road_width
        / NB_LANES
    )

    left = get_road_left(y)

    return (
        left
        + lane_width
        * (lane + 0.5)
    )


# ============================================================
# FOND DU JEU
# ============================================================

def draw_background():

    screen.fill(
        SKY_COLOR
    )

    pygame.draw.rect(
        screen,
        GROUND_COLOR,
        (
            0,
            HORIZON_Y,
            WIDTH,
            HEIGHT - HORIZON_Y
        )
    )


# ============================================================
# ROUTES
# ============================================================

def draw_roads():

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
        color = tuple(max(18, component // 5) for component in base)

        polygon = [
            (x1_top, HORIZON_Y),
            (x2_top, HORIZON_Y),
            (x2_bottom, ROAD_BOTTOM_Y),
            (x1_bottom, ROAD_BOTTOM_Y),
        ]

        pygame.draw.polygon(screen, color, polygon)
        pygame.draw.polygon(screen, base, polygon, 2)

    for i in range(NB_LANES + 1):
        bottom_x = bottom_left_x + i * bottom_lane_width
        top_x = top_left_x + i * top_lane_width
        pygame.draw.line(
            screen,
            LINE_COLOR,
            (top_x, HORIZON_Y),
            (bottom_x, ROAD_BOTTOM_Y),
            2,
        )

    # Ligne de frappe et pads colorés.
    hit_width = get_road_width(HIT_LINE_Y)
    hit_left = VANISHING_X - hit_width / 2
    pygame.draw.line(
        screen,
        TEXT_COLOR,
        (hit_left, HIT_LINE_Y),
        (hit_left + hit_width, HIT_LINE_Y),
        6,
    )

    lane_width = hit_width / NB_LANES
    for lane in range(NB_LANES):
        rect = pygame.Rect(
            int(hit_left + lane * lane_width + 7),
            int(HIT_LINE_Y - 12),
            max(1, int(lane_width - 14)),
            24,
        )
        pygame.draw.rect(screen, LANE_COLORS[lane], rect, border_radius=5)
        pygame.draw.rect(screen, TEXT_COLOR, rect, 2, border_radius=5)

        if show_key_below_row:
            key_surface = font_big.render(
                lane_key_names[lane].upper(),
                True,
                LANE_COLORS[lane],
            )
            screen.blit(
                key_surface,
                key_surface.get_rect(
                    center=(rect.centerx, min(HEIGHT - 35, HIT_LINE_Y + 55))
                ),
            )


# ============================================================
# LIGNES DE PROFONDEUR
# ============================================================
# ============================================================
# LIGNES DE PROFONDEUR
# ============================================================

def draw_depth_lines():

    for i in range(15):

        t = i / 15

        t = t ** 2.3

        y = lerp(
            HORIZON_Y + 15,
            HEIGHT,
            t
        )

        width = (
            get_road_width(y)
        )

        left = (
            VANISHING_X
            - width / 2
        )

        right = (
            VANISHING_X
            + width / 2
        )

        pygame.draw.line(
            screen,
            (100, 105, 115),
            (left, y),
            (right, y),
            1
        )


# ============================================================
# NOTES / JUGEMENT RYTHMIQUE
# ============================================================

def get_note_progress(note, song_time):
    remaining = note["time_ms"] - song_time
    return 1.0 - remaining / note_travel_ms


def get_note_y(progress):
    progress = clamp(progress, 0.0, 1.0)
    visual_progress = progress ** 2.2
    return lerp(HORIZON_Y + 5, HIT_LINE_Y, visual_progress)


def draw_note(note, progress):

    now = pygame.time.get_ticks()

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
        y = get_note_y(progress)
        color = LANE_COLORS[note["lane"]]

    road_width = get_road_width(y)
    lane_width = road_width / NB_LANES
    center_x = lane_x(note["lane"], y)
    note_width = lane_width * NOTE_WIDTH_RATIO

    visible_progress = clamp(
        (y - HORIZON_Y) / max(1, HIT_LINE_Y - HORIZON_Y),
        0.0,
        1.0,
    )
    depth = lerp(4, NOTE_MAX_DEPTH, visible_progress ** 1.5)
    y_back = y - depth / 2
    y_front = y + depth / 2

    back_width = get_road_width(y_back) / NB_LANES * NOTE_WIDTH_RATIO
    front_width = get_road_width(y_front) / NB_LANES * NOTE_WIDTH_RATIO
    back_x = lane_x(note["lane"], y_back)
    front_x = lane_x(note["lane"], y_front)

    polygon = [
        (back_x - back_width / 2, y_back),
        (back_x + back_width / 2, y_back),
        (front_x + front_width / 2, y_front),
        (front_x - front_width / 2, y_front),
    ]

    pygame.draw.polygon(screen, color, polygon)
    pygame.draw.polygon(screen, NOTE_BORDER_COLOR, polygon, 2)


def rhythm_score():
    return notes_hit * max_combo + perfect_count


def rhythm_accuracy():
    judged = notes_hit + miss_count
    if judged <= 0:
        return 0.0
    return notes_hit / judged


def break_combo():
    global combo
    global multiplayer_combo
    combo = 0
    multiplayer_combo = 0


def show_judgement(text, duration_ms=350):
    global last_judgement_text
    global last_judgement_until
    last_judgement_text = text
    last_judgement_until = pygame.time.get_ticks() + duration_ms


def trigger_audio_mistake():
    global audio_mistake_until

    if not multiplayer_music_started:
        return
    if current_level is None or current_level.get("audio_path") is None:
        return

    audio_mistake_until = pygame.time.get_ticks() + AUDIO_MISTAKE_MS
    if AUDIO_AVAILABLE and pygame.mixer.get_init():
        pygame.mixer.music.set_volume(music_volume * 0.18)


def update_audio_mistake():
    global audio_mistake_until

    if audio_mistake_until and pygame.time.get_ticks() >= audio_mistake_until:
        if AUDIO_AVAILABLE and pygame.mixer.get_init():
            pygame.mixer.music.set_volume(music_volume)
        audio_mistake_until = 0


def register_miss(note=None, text="MISS"):
    global miss_count
    global damage_count

    if note is not None:
        if note["judged"]:
            return
        note["judged"] = True
        note["missed"] = True
        miss_count += 1
        damage_count = miss_count

    break_combo()
    trigger_audio_mistake()
    show_judgement(text)


def handle_lane_press(lane):
    global notes_hit
    global perfect_count
    global combo
    global max_combo
    global multiplayer_combo
    global multiplayer_max_combo

    current_time = get_song_time_ms()

    # Avant t=0 les touches peuvent être pressées, mais elles comptent quand même
    # comme un mauvais timing si une note est déjà proche.
    candidates = [
        note for note in notes
        if note["lane"] == lane and not note["judged"]
    ]

    if not candidates:
        register_miss(None, "MISS")
        return

    note = min(candidates, key=lambda item: item["time_ms"])
    difference = current_time - note["time_ms"]

    if difference < -HIT_WINDOW_MS:
        register_miss(None, "TROP TOT")
        return

    if difference > HIT_WINDOW_MS:
        register_miss(note, "TROP TARD")
        return

    note["judged"] = True
    notes_hit += 1
    combo += 1
    max_combo = max(max_combo, combo)
    multiplayer_combo = combo
    multiplayer_max_combo = max(multiplayer_max_combo, max_combo)

    if abs(difference) <= PERFECT_WINDOW_MS:
        perfect_count += 1
        note["perfect"] = True
        note["perfect_until"] = pygame.time.get_ticks() + PERFECT_VISIBLE_MS
        show_judgement("PERFECT!", PERFECT_VISIBLE_MS)
    else:
        show_judgement("HIT")


def update_missed_notes():
    current_time = get_song_time_ms()

    for note in notes:
        if note["judged"]:
            continue
        if current_time > note["time_ms"] + HIT_WINDOW_MS:
            register_miss(note, "MISS")


def update_and_draw_notes():
    song_time = get_song_time_ms()
    for note in notes:
        progress = get_note_progress(note, song_time)
        draw_note(note, progress)


# ============================================================
# VISUALISEUR DE NOTES
# ============================================================
# ============================================================
# VISUALISEUR DE NOTES
# ============================================================
def prepare_audio_visualizer(audio_path):

    global visualizer_available
    global visualizer_samples
    global visualizer_bars

    visualizer_available = False
    visualizer_samples = []

    visualizer_bars = [
        0.0
        for _ in range(
            VISUALIZER_BAR_COUNT
        )
    ]

    if audio_path is None:
        return

    if not AUDIO_AVAILABLE:
        return

    print()
    print(
        "[VISUALIZER] Analyse :",
        audio_path.name
    )

    try:

        # ----------------------------------------------------
        # CHARGEMENT DU FICHIER AUDIO
        # ----------------------------------------------------

        sound = pygame.mixer.Sound(
            str(audio_path.resolve())
        )

        samples = pygame.sndarray.array(
            sound
        )

        # ----------------------------------------------------
        # STÉRÉO -> MONO
        # ----------------------------------------------------

        if len(samples.shape) > 1:

            samples = samples.astype(
                np.float32
            )

            samples = np.mean(
                samples,
                axis=1
            )

        else:

            samples = samples.astype(
                np.float32
            )

        # ----------------------------------------------------
        # NORMALISATION
        # ----------------------------------------------------

        max_value = np.max(
            np.abs(samples)
        )

        if max_value > 0:

            samples /= max_value

        # ----------------------------------------------------
        # FRÉQUENCE AUDIO
        # ----------------------------------------------------

        mixer_info = (
            pygame.mixer.get_init()
        )

        if mixer_info is None:

            print(
                "[VISUALIZER] Mixer non initialisé."
            )

            return

        sample_rate = mixer_info[0]

        # ----------------------------------------------------
        # On calcule une valeur toutes les 25 ms.
        #
        # Ce n'est PAS une valeur par frame :
        # on précalcule le fichier une seule fois.
        # ----------------------------------------------------

        window_ms = 25

        samples_per_window = int(
            sample_rate
            * window_ms
            / 1000
        )

        if samples_per_window <= 0:
            return

        amplitudes = []

        for start in range(
            0,
            len(samples),
            samples_per_window
        ):

            chunk = samples[
                start:
                start + samples_per_window
            ]

            if len(chunk) == 0:
                continue

            # RMS = puissance moyenne du son.
            rms = np.sqrt(
                np.mean(
                    chunk * chunk
                )
            )

            amplitudes.append(
                float(rms)
            )

        if not amplitudes:
            return

        # ----------------------------------------------------
        # Renforcement visuel
        # ----------------------------------------------------

        max_amplitude = max(
            amplitudes
        )

        if max_amplitude > 0:

            amplitudes = [

                min(
                    1.0,
                    amplitude
                    / max_amplitude
                )

                for amplitude
                in amplitudes

            ]

        visualizer_samples = amplitudes

        visualizer_available = True

        print(
            "[VISUALIZER] OK -",
            len(amplitudes),
            "échantillons visuels"
        )

    except Exception as error:

        print(
            "[VISUALIZER] Impossible d'analyser l'audio :"
        )

        print(error)

        visualizer_available = False


def get_current_audio_amplitude():

    if not visualizer_available:
        return 0.0

    if not visualizer_samples:
        return 0.0

    current_ms = (
        get_song_time_ms()
    )

    # prepare_audio_visualizer crée
    # une mesure toutes les 25 ms.
    index = int(
        current_ms / 25
    )

    index = clamp(
        index,
        0,
        len(visualizer_samples) - 1
    )

    return visualizer_samples[
        int(index)
    ]


def draw_audio_visualizer():

    global visualizer_bars

    if not visualizer_available:
        return

    if level_finished:
        return

    amplitude = (
        get_current_audio_amplitude()
    )

    # --------------------------------------------------------
    # DIMENSIONS
    # --------------------------------------------------------

    total_width = (
        VISUALIZER_WIDTH
    )

    bar_space = (
        total_width
        / VISUALIZER_BAR_COUNT
    )

    bar_width = (
        bar_space * 0.65
    )

    start_x = (
        WIDTH / 2
        - total_width / 2
    )

    # --------------------------------------------------------
    # CHAQUE BARRE
    # --------------------------------------------------------

    for i in range(
        VISUALIZER_BAR_COUNT
    ):

        # ----------------------------------------------------
        # On donne un comportement légèrement différent
        # à chaque barre.
        #
        # Elles réagissent toutes à la vraie amplitude,
        # mais pas exactement pareil.
        # ----------------------------------------------------

        wave = (
            math.sin(
                i * 0.75
                +
                get_song_time_ms()
                * 0.008
            )
            * 0.25
            + 0.75
        )

        # Les barres centrales réagissent un peu plus.
        distance_center = abs(
            i
            - VISUALIZER_BAR_COUNT / 2
        )

        center_factor = (

            1.0

            - (
                distance_center
                /
                (VISUALIZER_BAR_COUNT / 2)
            )
            * 0.25

        )

        target = (
            amplitude
            * wave
            * center_factor
        )

        # ----------------------------------------------------
        # LISSAGE
        # ----------------------------------------------------

        visualizer_bars[i] += (

            target
            - visualizer_bars[i]

        ) * VISUALIZER_SMOOTHING

        value = visualizer_bars[i]

        height = lerp(
            VISUALIZER_MIN_HEIGHT,
            VISUALIZER_MAX_HEIGHT,
            value
        )

        x = (
            start_x
            + i * bar_space
        )

        y = (
            VISUALIZER_BASE_Y
            - height
        )

        rect = pygame.Rect(
            int(x),
            int(y),
            max(
                1,
                int(bar_width)
            ),
            int(height)
        )

        # ----------------------------------------------------
        # Couleur dynamique
        # ----------------------------------------------------

        intensity = int(
            100
            + value * 155
        )

        color = (
            50,
            min(
                255,
                intensity
            ),
            255
        )

        pygame.draw.rect(
            screen,
            color,
            rect,
            border_radius=3
        )


# ============================================================
# R MAINTENU
# ============================================================

def update_reset_hold():

    global r_hold_start
    global r_hold_progress

    if not hold_to_reset:
        r_hold_start = None
        r_hold_progress = 0.0
        return False

    keys = pygame.key.get_pressed()
    key_code = reset_key_code()

    if keys[key_code]:
        if r_hold_start is None:
            r_hold_start = pygame.time.get_ticks()

        elapsed = (pygame.time.get_ticks() - r_hold_start) / 1000.0
        r_hold_progress = clamp(elapsed / RESET_HOLD_TIME, 0.0, 1.0)

        if elapsed >= RESET_HOLD_TIME:
            print("[RESET] Niveau recommencé")
            reset_level()
            return True
    else:
        r_hold_start = None
        r_hold_progress = 0.0

    return False


# ============================================================
# AFFICHAGE RESET
# ============================================================
# ============================================================
# AFFICHAGE RESET
# ============================================================

def draw_reset_indicator():

    key_label = reset_key_name.upper()

    if not hold_to_reset:
        text = font_small.render(
            f"{key_label} : recommencer",
            True,
            TEXT_SECONDARY,
        )
        screen.blit(
            text,
            (WIDTH - text.get_width() - 20, HEIGHT - 35),
        )
        return

    if r_hold_progress <= 0:
        text = font_small.render(
            f"Maintenir {key_label} 2 sec pour recommencer",
            True,
            TEXT_SECONDARY,
        )
        screen.blit(
            text,
            (WIDTH - text.get_width() - 20, HEIGHT - 35),
        )
        return

    width = 240
    height = 18
    x = WIDTH - width - 20
    y = HEIGHT - 50

    background = pygame.Rect(x, y, width, height)
    progress = pygame.Rect(x, y, width * r_hold_progress, height)

    pygame.draw.rect(screen, (40, 40, 50), background, border_radius=5)
    pygame.draw.rect(screen, PERFECT_COLOR, progress, border_radius=5)

    text = font_small.render("Recommencer...", True, TEXT_COLOR)
    screen.blit(text, (x, y - 25))


# ============================================================
# FIN DU NIVEAU
# ============================================================
# ============================================================
# FIN DU NIVEAU
# ============================================================

def update_level_end():

    global level_finished
    global level_end_wait_start
    global game_state

    song_time = (
        get_song_time_ms()
    )

    if not level_finished:

        if (
            song_time
            >= level_duration_ms
        ):

            level_finished = True

            level_end_wait_start = (
                pygame.time.get_ticks()
            )

            stop_music()

            print(
                "[LEVEL] Fin du JSON"
            )

    else:

        elapsed = (

            pygame.time.get_ticks()
            - level_end_wait_start

        ) / 1000

        if elapsed >= END_LEVEL_DELAY:

            game_state = (
                STATE_RESULTS
            )


# ============================================================
# HUD
# ============================================================

def draw_game_hud():

    score_surface = font_big.render(
        f"Score : {rhythm_score()}",
        True,
        TEXT_COLOR,
    )
    screen.blit(score_surface, (20, 20))

    combo_surface = font_big.render(
        f"Combo x{combo}",
        True,
        TEXT_COLOR,
    )
    screen.blit(
        combo_surface,
        (WIDTH - combo_surface.get_width() - 20, 20),
    )

    time_seconds = get_song_time_ms() / 1000.0
    duration_seconds = level_duration_ms / 1000.0

    info = font_small.render(
        f"{max(0, time_seconds):.1f} / {duration_seconds:.1f} sec"
        f"   |   {average_bpm:.2f} BPM"
        f"   |   Hits {notes_hit}   Perfect {perfect_count}   Miss {miss_count}"
        f"   |   Combo max {max_combo}",
        True,
        TEXT_SECONDARY,
    )
    screen.blit(info, (20, 70))

    if get_song_time_ms() < 0:
        draw_centered_text(
            f"Preparation... {abs(get_song_time_ms()) / 1000:.1f}",
            font_small,
            105,
            TEXT_SECONDARY,
        )

    if pygame.time.get_ticks() < last_judgement_until:
        if last_judgement_text == "PERFECT!":
            judgement_color = PERFECT_COLOR
        elif last_judgement_text == "HIT":
            judgement_color = VALID_COLOR
        else:
            judgement_color = INVALID_COLOR

        draw_centered_text(
            last_judgement_text,
            font_big,
            HEIGHT // 2 - 60,
            judgement_color,
        )

    if multiplayer_active:
        ordered_players = sorted(
            multiplayer_players.values(),
            key=lambda player: (player.get("score") or {}).get("score", 0),
            reverse=True,
        )
        for index, player in enumerate(ordered_players[:5]):
            stats = player.get("score") or {}
            line = font_small.render(
                f"{index + 1}. {player['name']} - {stats.get('score', 0)} pts",
                True,
                TEXT_COLOR,
            )
            screen.blit(line, (WIDTH - line.get_width() - 20, 108 + index * 25))
    else:
        draw_reset_indicator()


# ============================================================
# MENU PRINCIPAL
# ============================================================
# ============================================================
# MENU PRINCIPAL
# ============================================================

def draw_main_menu():

    screen.fill(
        BACKGROUND_COLOR
    )

    draw_centered_text(
        "BEATFORGE",
        font_title,
        100
    )

    draw_centered_text(
        "Jeu de rythme - 4 pistes",
        font,
        180,
        TEXT_SECONDARY
    )

    play_rect = draw_button(
        "Jouer",
        WIDTH // 2,
        220,
        selected=(
            main_menu_index == 0
        )
    )

    multiplayer_rect = draw_button(
        "Multijoueur",
        WIDTH // 2,
        285,
        selected=(
            main_menu_index == 1
        )
    )

    import_rect = draw_button(
        "Importer un WAV",
        WIDTH // 2,
        350,
        selected=(
            main_menu_index == 2
        )
    )

    settings_rect = draw_button(
        "Parametres",
        WIDTH // 2,
        415,
        selected=(
            main_menu_index == 3
        )
    )

    quit_rect = draw_button(
        "Quitter",
        WIDTH // 2,
        480,
        selected=(
            main_menu_index == 4
        )
    )

    controls = font_small.render(
        "↑ ↓ / Entrée ou souris",
        True,
        TEXT_SECONDARY
    )

    screen.blit(
        controls,
        (
            WIDTH // 2
            - controls.get_width() // 2,
            565
        )
    )

    return (
        play_rect,
        multiplayer_rect,
        import_rect,
        settings_rect,
        quit_rect
    )


def draw_multiplayer_setup():
    screen.fill(BACKGROUND_COLOR)
    draw_centered_text("Partie multijoueur", font_big, 90)
    draw_centered_text(
        "Tab pour choisir un champ, puis saisissez le texte",
        font_small,
        165,
        TEXT_SECONDARY,
    )

    fields = (
        ("Adresse du serveur", multiplayer_host, 0),
        ("Pseudo", multiplayer_name, 1),
    )
    field_rects = []
    for label, value, index in fields:
        y = 235 + index * 115
        label_surface = font_small.render(label, True, TEXT_SECONDARY)
        screen.blit(label_surface, (240, y - 28))
        rect = pygame.Rect(240, y, 520, 54)
        color = BUTTON_HOVER_COLOR if multiplayer_field == index else BUTTON_COLOR
        pygame.draw.rect(screen, color, rect, border_radius=8)
        pygame.draw.rect(screen, (130, 140, 175), rect, 2, border_radius=8)
        value_surface = font.render(value, True, TEXT_COLOR)
        screen.blit(value_surface, (rect.x + 14, rect.y + 13))
        field_rects.append(rect)

    draw_centered_text(
        "Entree pour se connecter | Echap pour revenir",
        font_small,
        505,
        TEXT_SECONDARY,
    )
    if multiplayer_error:
        draw_centered_text(multiplayer_error, font_small, 555, INVALID_COLOR)
    return field_rects


def launch_multiplayer():
    global game_state
    global multiplayer_error
    global multiplayer_session
    global multiplayer_rooms
    global multiplayer_room_index

    host = multiplayer_host.strip()
    name = multiplayer_name.strip()
    if not host:
        multiplayer_error = "Saisissez l'adresse du serveur."
        return
    if not name or len(name) > 24:
        multiplayer_error = "Le pseudo doit contenir 1 a 24 caracteres."
        return

    stop_music()
    pygame.key.stop_text_input()
    try:
        from config import TCP_PORT

        multiplayer_session = GameSession(host, name, TCP_PORT)
        multiplayer_session.start()
        multiplayer_rooms = []
        multiplayer_room_index = 0
        game_state = STATE_MULTIPLAYER_CONNECTING
        multiplayer_error = ""
    except (ImportError, OSError, ValueError) as error:
        multiplayer_error = f"Impossible de lancer le multijoueur : {error}"
        game_state = STATE_MULTIPLAYER_SETUP


def leave_multiplayer():
    global game_state
    global multiplayer_session
    global multiplayer_active
    global multiplayer_music_started
    global multiplayer_finish_sent
    global multiplayer_local_player_id
    global multiplayer_results
    global multiplayer_players
    global multiplayer_error

    stop_music()
    if multiplayer_session is not None:
        multiplayer_session.stop()
        multiplayer_session = None
    multiplayer_active = False
    multiplayer_music_started = False
    multiplayer_finish_sent = False
    multiplayer_local_player_id = None
    multiplayer_results = []
    multiplayer_players = {}
    multiplayer_error = ""
    game_state = STATE_MAIN_MENU


def process_multiplayer_messages():
    global game_state
    global multiplayer_session
    global multiplayer_rooms
    global multiplayer_room_index
    global multiplayer_players
    global multiplayer_local_player_id
    global multiplayer_results
    global multiplayer_error
    global multiplayer_active
    global current_level

    if multiplayer_session is None:
        return

    while True:
        try:
            message = multiplayer_session.messages.get_nowait()
        except queue.Empty:
            return

        kind = message["type"]
        if kind == "ROOMS":
            multiplayer_rooms = message["rooms"]
            multiplayer_room_index = min(
                multiplayer_room_index, max(0, len(multiplayer_rooms) - 1)
            )
            game_state = STATE_MULTIPLAYER_ROOMS
        elif kind == "CONNECTED":
            multiplayer_local_player_id = message["welcome"]["player_id"]
            multiplayer_players = {
                player["player_id"]: player
                for player in message["players"]
            }
            current_level = adapt_level_for_main(
                message["level"], message["audio_path"]
            )
            prepare_audio_visualizer(current_level["audio_path"])
            game_state = STATE_MULTIPLAYER_LOBBY
        elif kind == "PLAYERS":
            multiplayer_players = {
                player["player_id"]: player
                for player in message["players"]
            }
        elif kind == "START":
            if current_level is None:
                multiplayer_error = "Le serveur a lance la partie sans niveau."
                leave_multiplayer()
                return
            multiplayer_active = True
            scheduled_start_ticks = (
                pygame.time.get_ticks()
                + int(float(message.get("start_in", 2.0)) * 1000)
            )
            reset_level(
                start_audio=False,
                scheduled_start_ticks=scheduled_start_ticks,
                prepare_visualizer=False,
            )
        elif kind in {"SCORE", "FINISH"}:
            player_id = message.get("player_id")
            if player_id:
                player = multiplayer_players.setdefault(
                    player_id,
                    {
                        "player_id": player_id,
                        "name": message.get("name", "Joueur"),
                    },
                )
                player["score"] = {
                    key: message[key]
                    for key in ("score", "accuracy", "max_combo")
                    if key in message
                }
                player["finished"] = kind == "FINISH"
        elif kind == "RESULTS":
            multiplayer_results = message["scores"]
            game_state = STATE_RESULTS
        elif kind in {"NETWORK_ERROR", "DISCONNECTED"}:
            multiplayer_error = message.get("message", "Connexion perdue.")
            if multiplayer_active:
                multiplayer_active = False
                stop_music()
            multiplayer_session.stop()
            multiplayer_session = None
            game_state = STATE_MULTIPLAYER_SETUP
            pygame.key.start_text_input()


def draw_multiplayer_rooms():
    screen.fill(BACKGROUND_COLOR)
    draw_centered_text("Salons multijoueurs", font_big, 90)
    draw_centered_text(
        "Haut/Bas choisir | Entree rejoindre | R actualiser | Echap retour",
        font_small,
        155,
        TEXT_SECONDARY,
    )
    for index, room in enumerate(multiplayer_rooms):
        names = ", ".join(room.get("players", [])) or "aucun joueur"
        line = (
            f"{room['room_id']} - {room['player_count']}/"
            f"{room['max_players']} joueurs - {names}"
        )
        draw_centered_text(
            line,
            font,
            235 + index * 52,
            WARNING_COLOR if index == multiplayer_room_index else TEXT_COLOR,
        )
    if multiplayer_error:
        draw_centered_text(multiplayer_error, font_small, HEIGHT - 70, INVALID_COLOR)


def draw_multiplayer_lobby():
    screen.fill(BACKGROUND_COLOR)
    draw_centered_text("Salon multijoueur", font_big, 90)
    draw_centered_text(
        "Entree : pret | Echap : quitter",
        font_small,
        155,
        TEXT_SECONDARY,
    )
    for index, player in enumerate(multiplayer_players.values()):
        ready = "pret" if player.get("ready") else "en attente"
        draw_centered_text(
            f"{player['name']} - {ready}",
            font,
            235 + index * 48,
            TEXT_COLOR,
        )


def draw_song_select():

    screen.fill(BACKGROUND_COLOR)
    draw_centered_text("Musiques enregistrees", font_big, 35)
    draw_centered_text(
        "Haut/Bas : musique | Gauche/Droite : difficulte | Entree : jouer",
        font_small,
        HEIGHT - 35,
        TEXT_SECONDARY,
    )

    if not stored_songs:
        draw_centered_text(
            "Aucune musique enregistree. Importe un WAV depuis le menu.",
            font,
            HEIGHT // 2,
            WARNING_COLOR,
        )
        return [], None, None, None

    max_visible = 6
    start = max(
        0,
        selected_song_index - max_visible // 2,
    )
    end = min(len(stored_songs), start + max_visible)
    if end - start < max_visible:
        start = max(0, end - max_visible)

    song_rects = []
    y = 110
    for index in range(start, end):
        song = stored_songs[index]
        rect = pygame.Rect(90, y, 820, 58)
        selected = index == selected_song_index
        color = BUTTON_HOVER_COLOR if selected else BUTTON_COLOR
        pygame.draw.rect(screen, color, rect, border_radius=8)
        pygame.draw.rect(screen, (130, 140, 175), rect, 1, border_radius=8)

        title = font.render(song["title"], True, TEXT_COLOR)
        screen.blit(title, (rect.x + 14, rect.y + 6))
        existing = song["available_difficulties"]
        if not song["audio_supported"]:
            difficulty_status = "WAV indisponible ou format non pris en charge"
            status_color = INVALID_COLOR
        elif selected_difficulty in existing:
            difficulty_status = "Niveau deja genere"
            status_color = VALID_COLOR
        else:
            difficulty_status = "Le niveau sera genere au lancement"
            status_color = WARNING_COLOR
        status = font_small.render(difficulty_status, True, status_color)
        screen.blit(status, (rect.x + 14, rect.y + 33))
        song_rects.append((index, rect))
        y += 68

    selected_song = stored_songs[selected_song_index]
    draw_centered_text(
        f"Difficulte : {DIFFICULTY_LABELS[selected_difficulty_index]} "
        f"({selected_difficulty})",
        font,
        HEIGHT - 155,
    )
    difficulty_minus = draw_button(
        "<",
        WIDTH // 2 - 210,
        HEIGHT - 166,
        55,
        40,
    )
    difficulty_plus = draw_button(
        ">",
        WIDTH // 2 + 210,
        HEIGHT - 166,
        55,
        40,
    )
    draw_centered_text(
        f"Niveaux deja disponibles : "
        f"{', '.join(map(str, selected_song['available_difficulties'])) or 'aucun'}",
        font_small,
        HEIGHT - 78,
        TEXT_SECONDARY,
    )
    return song_rects, selected_song, difficulty_minus, difficulty_plus


def draw_settings():

    screen.fill(BACKGROUND_COLOR)
    draw_centered_text("Parametres", font_title, 52)

    controls = {}
    y_positions = [120, 172, 224, 266, 308, 350, 402, 454, 506, 575]

    # Volume
    selected = settings_index == 0
    color = WARNING_COLOR if selected else TEXT_SECONDARY
    draw_centered_text(
        f"Volume : {int(music_volume * 100)} %",
        font,
        y_positions[0],
        color,
    )
    controls["volume_minus"] = draw_button("-", WIDTH // 2 - 210, y_positions[0] - 18, 55, 42)
    controls["volume_plus"] = draw_button("+", WIDTH // 2 + 210, y_positions[0] - 18, 55, 42)

    # Difficulté
    selected = settings_index == 1
    color = WARNING_COLOR if selected else TEXT_SECONDARY
    draw_centered_text(
        f"Difficulte : {DIFFICULTY_LABELS[selected_difficulty_index]} ({selected_difficulty})",
        font,
        y_positions[1],
        color,
    )
    controls["difficulty_minus"] = draw_button("-", WIDTH // 2 - 210, y_positions[1] - 18, 55, 42)
    controls["difficulty_plus"] = draw_button("+", WIDTH // 2 + 210, y_positions[1] - 18, 55, 42)

    # Touches des 4 pistes
    for lane in range(4):
        index = 2 + lane
        y = y_positions[index]
        rect = pygame.Rect(WIDTH // 2 - 250, y - 17, 500, 38)
        pygame.draw.rect(
            screen,
            BUTTON_HOVER_COLOR if settings_index == index else BUTTON_COLOR,
            rect,
            border_radius=8,
        )
        label = font_small.render(
            f"Colonne {lane + 1}",
            True,
            LANE_COLORS[lane],
        )
        key = font.render(lane_key_names[lane].upper(), True, TEXT_COLOR)
        screen.blit(label, (rect.x + 15, rect.y + 9))
        screen.blit(key, (rect.right - key.get_width() - 18, rect.y + 5))
        controls[f"lane_{lane}"] = rect

    # Reset
    y = y_positions[6]
    rect = pygame.Rect(WIDTH // 2 - 250, y - 17, 500, 38)
    pygame.draw.rect(
        screen,
        BUTTON_HOVER_COLOR if settings_index == 6 else BUTTON_COLOR,
        rect,
        border_radius=8,
    )
    screen.blit(font_small.render("Reset", True, TEXT_COLOR), (rect.x + 15, rect.y + 9))
    key = font.render(reset_key_name.upper(), True, WARNING_COLOR)
    screen.blit(key, (rect.right - key.get_width() - 18, rect.y + 5))
    controls["reset"] = rect

    # Toggles
    toggles = [
        ("Maintenir pour reset", hold_to_reset, 7, "hold"),
        ("Afficher les touches sous les pistes", show_key_below_row, 8, "show_keys"),
    ]
    for label_text, value, index, key_name in toggles:
        y = y_positions[index]
        rect = pygame.Rect(WIDTH // 2 - 250, y - 17, 500, 38)
        pygame.draw.rect(
            screen,
            BUTTON_HOVER_COLOR if settings_index == index else BUTTON_COLOR,
            rect,
            border_radius=8,
        )
        screen.blit(
            font_small.render(label_text, True, TEXT_COLOR),
            (rect.x + 15, rect.y + 9),
        )
        value_surface = font.render(
            "ON" if value else "OFF",
            True,
            VALID_COLOR if value else INVALID_COLOR,
        )
        screen.blit(
            value_surface,
            (rect.right - value_surface.get_width() - 18, rect.y + 5),
        )
        controls[key_name] = rect

    controls["back"] = draw_button(
        "Retour",
        WIDTH // 2,
        y_positions[9] - 15,
        selected=(settings_index == 9),
    )

    if waiting_for_keybind is not None:
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 185))
        screen.blit(overlay, (0, 0))
        draw_centered_text(
            "Appuyez sur une touche",
            font_big,
            HEIGHT // 2 - 20,
            PERFECT_COLOR,
        )
        draw_centered_text(
            "Echap pour annuler",
            font_small,
            HEIGHT // 2 + 35,
            TEXT_SECONDARY,
        )

    draw_centered_text(
        "Haut/Bas : choisir | Entree : modifier | Echap : retour",
        font_small,
        HEIGHT - 25,
        TEXT_SECONDARY,
    )
    return controls


# ============================================================
# MENU SÉLECTION NIVEAU
# ============================================================
# ============================================================
# MENU SÉLECTION NIVEAU
# ============================================================

def draw_level_select():

    screen.fill(
        BACKGROUND_COLOR
    )

    draw_centered_text(
        "Choisir une musique",
        font_big,
        45
    )

    if len(levels) == 0:

        draw_centered_text(
            "Aucun dossier trouvé.",
            font,
            250,
            WARNING_COLOR
        )

        draw_centered_text(
            "Crée un dossier à côté de main.py.",
            font_small,
            295,
            TEXT_SECONDARY
        )

        return []

    # --------------------------------------------------------
    # Fenêtre d'affichage autour de la sélection
    # --------------------------------------------------------

    max_visible = 8

    start = max(
        0,
        selected_level_index
        - max_visible // 2
    )

    end = min(
        len(levels),
        start + max_visible
    )

    if (
        end - start
        < max_visible
    ):

        start = max(
            0,
            end - max_visible
        )

    rects = []

    y = 120

    for index in range(
        start,
        end
    ):

        level = levels[index]

        selected = (
            index
            == selected_level_index
        )

        rect = pygame.Rect(
            150,
            y,
            700,
            60
        )

        mouse_hover = rect.collidepoint(
            pygame.mouse.get_pos()
        )

        if selected or mouse_hover:

            bg_color = (
                BUTTON_HOVER_COLOR
            )

        else:

            bg_color = (
                BUTTON_COLOR
            )

        pygame.draw.rect(
            screen,
            bg_color,
            rect,
            border_radius=8
        )

        # ----------------------------------------------------
        # Nom
        # ----------------------------------------------------

        name_surface = font.render(
            level["name"],
            True,
            TEXT_COLOR
        )

        screen.blit(
            name_surface,
            (
                rect.x + 15,
                rect.y + 7
            )
        )

        # ----------------------------------------------------
        # Statut
        # ----------------------------------------------------

        if not level["valid"]:

            status = (
                "BLOQUÉ - "
                + level["reason"]
            )

            status_color = INVALID_COLOR

        elif level["audio_path"] is None:

            status = (
                "Jouable - sans musique"
            )

            status_color = WARNING_COLOR

        else:

            status = (
                "Jouable"
            )

            status_color = VALID_COLOR

        status_surface = (
            font_small.render(
                status,
                True,
                status_color
            )
        )

        screen.blit(
            status_surface,
            (
                rect.x + 15,
                rect.y + 36
            )
        )

        rects.append(
            (
                index,
                rect
            )
        )

        y += 68

    # --------------------------------------------------------
    # Message
    # --------------------------------------------------------

    if level_select_message:

        message_surface = (
            font_small.render(
                level_select_message,
                True,
                WARNING_COLOR
            )
        )

        screen.blit(
            message_surface,
            (
                WIDTH // 2
                - message_surface.get_width() // 2,
                HEIGHT - 65
            )
        )

    draw_centered_text(
        "↑ ↓ sélectionner | Entrée lancer | Échap retour",
        font_small,
        HEIGHT - 35,
        TEXT_SECONDARY
    )

    return rects


# ============================================================
# ÉCRAN RÉSULTATS
# ============================================================

def draw_results():

    screen.fill(BACKGROUND_COLOR)
    draw_centered_text("Niveau terminé", font_title, 60)
    draw_centered_text(current_level["name"], font, 130, TEXT_SECONDARY)

    if multiplayer_active:
        if multiplayer_results:
            for index, result in enumerate(multiplayer_results):
                draw_centered_text(
                    f"{index + 1}. {result['name']} - "
                    f"{result['score']} pts | "
                    f"{result['accuracy'] * 100:.1f}% | "
                    f"combo {result['max_combo']}",
                    font_small,
                    190 + index * 34,
                    TEXT_COLOR,
                )
        else:
            draw_centered_text(
                "Resultats en attente des autres joueurs...",
                font,
                250,
                TEXT_SECONDARY,
            )
    else:
        draw_centered_text(f"Score : {rhythm_score()}", font_big, 210, TEXT_COLOR)
        draw_centered_text(f"Notes touchees : {notes_hit}", font, 270, TEXT_COLOR)
        draw_centered_text(f"Perfect : {perfect_count}", font, 308, PERFECT_COLOR)
        draw_centered_text(f"Combo max : {max_combo}", font, 346, TEXT_COLOR)
        draw_centered_text(f"Notes ratees : {miss_count}", font, 384, INVALID_COLOR)

    if multiplayer_active:
        replay_rect = draw_button("Quitter la partie", WIDTH // 2, 570)
        menu_rect = pygame.Rect(0, 0, 0, 0)
    else:
        replay_rect = draw_button("Rejouer", WIDTH // 2, 485)
        menu_rect = draw_button("Menu principal", WIDTH // 2, 555)

    return replay_rect, menu_rect


# ============================================================
# BOUCLE PRINCIPALE
# ============================================================
# ============================================================
# BOUCLE PRINCIPALE
# ============================================================

load_app_settings()
if AUDIO_AVAILABLE and pygame.mixer.get_init():
    pygame.mixer.music.set_volume(music_volume)

running = True

while running:

    # --------------------------------------------------------
    # ÉVÉNEMENTS
    # --------------------------------------------------------

    events = pygame.event.get()
    process_multiplayer_messages()

    for event in events:

        if event.type == pygame.QUIT:

            running = False

        # ====================================================
        # MENU PRINCIPAL
        # ====================================================

        if game_state == STATE_MAIN_MENU:

            if (
                event.type
                == pygame.KEYDOWN
            ):

                if event.key in (
                    pygame.K_UP,
                    pygame.K_w,
                    pygame.K_z
                ):

                    main_menu_index -= 1

                    main_menu_index %= (
                        len(
                            MAIN_MENU_OPTIONS
                        )
                    )

                if event.key in (
                    pygame.K_DOWN,
                    pygame.K_s
                ):

                    main_menu_index += 1

                    main_menu_index %= (
                        len(
                            MAIN_MENU_OPTIONS
                        )
                    )

                if event.key == pygame.K_RETURN:

                    if main_menu_index == 0:

                        open_song_library()

                    elif main_menu_index == 1:

                        multiplayer_field = 0
                        multiplayer_error = ""
                        game_state = STATE_MULTIPLAYER_SETUP
                        pygame.key.start_text_input()

                    elif main_menu_index == 2:

                        import_wav_from_dialog()

                    elif main_menu_index == 3:

                        settings_index = 0
                        game_state = STATE_SETTINGS

                    else:

                        running = False

        elif game_state == STATE_MULTIPLAYER_SETUP:

            if event.type == pygame.TEXTINPUT:
                if multiplayer_field == 0:
                    multiplayer_host = (multiplayer_host + event.text)[:255]
                else:
                    multiplayer_name = (multiplayer_name + event.text)[:24]

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    pygame.key.stop_text_input()
                    game_state = STATE_MAIN_MENU
                    multiplayer_error = ""
                elif event.key == pygame.K_TAB:
                    multiplayer_field = 1 - multiplayer_field
                elif event.key == pygame.K_BACKSPACE:
                    if multiplayer_field == 0:
                        multiplayer_host = multiplayer_host[:-1]
                    else:
                        multiplayer_name = multiplayer_name[:-1]
                elif event.key == pygame.K_RETURN:
                    launch_multiplayer()

        elif game_state == STATE_MULTIPLAYER_CONNECTING:

            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                leave_multiplayer()

        elif game_state == STATE_MULTIPLAYER_ROOMS:

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    leave_multiplayer()
                elif event.key == pygame.K_UP and multiplayer_rooms:
                    multiplayer_room_index = (
                        multiplayer_room_index - 1
                    ) % len(multiplayer_rooms)
                elif event.key == pygame.K_DOWN and multiplayer_rooms:
                    multiplayer_room_index = (
                        multiplayer_room_index + 1
                    ) % len(multiplayer_rooms)
                elif event.key == pygame.K_r and multiplayer_session is not None:
                    multiplayer_session.refresh_rooms()
                elif (
                    event.key == pygame.K_RETURN
                    and multiplayer_rooms
                    and multiplayer_session is not None
                ):
                    room = multiplayer_rooms[multiplayer_room_index]
                    multiplayer_session.select_room(room["room_id"])
                    game_state = STATE_MULTIPLAYER_CONNECTING

        elif game_state == STATE_MULTIPLAYER_LOBBY:

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    leave_multiplayer()
                elif event.key == pygame.K_RETURN and multiplayer_session is not None:
                    local_player = multiplayer_players.get(
                        multiplayer_local_player_id or "", {}
                    )
                    if not local_player.get("ready"):
                        multiplayer_session.send("ready")

        # ====================================================
        # SÉLECTION NIVEAU
        # ====================================================

        elif (
            game_state
            ==
            STATE_LEVEL_SELECT
        ):

            if event.type == pygame.KEYDOWN:

                if event.key == pygame.K_ESCAPE:

                    game_state = (
                        STATE_MAIN_MENU
                    )

                elif event.key == pygame.K_UP:

                    if levels:

                        selected_level_index = (

                            selected_level_index
                            - 1

                        ) % len(levels)

                        level_select_message = ""

                elif event.key == pygame.K_DOWN:

                    if levels:

                        selected_level_index = (

                            selected_level_index
                            + 1

                        ) % len(levels)

                        level_select_message = ""

                elif event.key == pygame.K_RETURN:

                    if levels:

                        selected = levels[
                            selected_level_index
                        ]

                        if selected["valid"]:

                            start_level(
                                selected
                            )

                        else:

                            level_select_message = (

                                "Impossible de lancer : "
                                + selected["reason"]

                            )

        elif game_state == STATE_SONG_SELECT:

            if event.type == pygame.KEYDOWN:

                if event.key == pygame.K_ESCAPE:
                    game_state = STATE_MAIN_MENU

                elif event.key == pygame.K_UP and stored_songs:
                    selected_song_index = (
                        selected_song_index - 1
                    ) % len(stored_songs)

                elif event.key == pygame.K_DOWN and stored_songs:
                    selected_song_index = (
                        selected_song_index + 1
                    ) % len(stored_songs)

                elif event.key == pygame.K_LEFT:
                    set_selected_difficulty(selected_difficulty_index - 1)

                elif event.key == pygame.K_RIGHT:
                    set_selected_difficulty(selected_difficulty_index + 1)

                elif event.key == pygame.K_RETURN and stored_songs:
                    start_selected_song(stored_songs[selected_song_index])

        elif game_state == STATE_SETTINGS:

            if waiting_for_keybind is not None:
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        waiting_for_keybind = None
                    else:
                        assign_keybind(waiting_for_keybind, event.key)
                        waiting_for_keybind = None
                continue

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    game_state = STATE_MAIN_MENU

                elif event.key == pygame.K_UP:
                    settings_index = (settings_index - 1) % 10

                elif event.key == pygame.K_DOWN:
                    settings_index = (settings_index + 1) % 10

                elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                    direction = -1 if event.key == pygame.K_LEFT else 1
                    if settings_index == 0:
                        set_music_volume(music_volume + direction * 0.1)
                    elif settings_index == 1:
                        set_selected_difficulty(selected_difficulty_index + direction)
                    elif settings_index == 7:
                        hold_to_reset = not hold_to_reset
                        save_app_settings()
                    elif settings_index == 8:
                        show_key_below_row = not show_key_below_row
                        save_app_settings()

                elif event.key == pygame.K_RETURN:
                    if 2 <= settings_index <= 5:
                        waiting_for_keybind = settings_index - 2
                    elif settings_index == 6:
                        waiting_for_keybind = 4
                    elif settings_index == 7:
                        hold_to_reset = not hold_to_reset
                        save_app_settings()
                    elif settings_index == 8:
                        show_key_below_row = not show_key_below_row
                        save_app_settings()
                    elif settings_index == 9:
                        game_state = STATE_MAIN_MENU

        elif game_state == STATE_IMPORTING:

            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                active_import = None
                game_state = STATE_MAIN_MENU

        # ====================================================
        # EN JEU
        # ====================================================

        elif (
            game_state
            ==
            STATE_PLAYING
        ):

            if event.type == pygame.KEYDOWN:

                if event.key == pygame.K_ESCAPE:
                    if multiplayer_active:
                        leave_multiplayer()
                    else:
                        stop_music()
                        game_state = STATE_MAIN_MENU
                    continue

                # Reset instantané si l'option de maintien est désactivée.
                if (
                    not multiplayer_active
                    and not hold_to_reset
                    and event.key == reset_key_code()
                ):
                    reset_level()
                    continue

                for lane in range(4):
                    if event.key == lane_key_code(lane):
                        handle_lane_press(lane)
                        break

        # ====================================================
        # RÉSULTATS
        # ====================================================

        elif (
            game_state
            ==
            STATE_RESULTS
        ):

            if (
                event.type
                == pygame.KEYDOWN
            ):

                if event.key == pygame.K_RETURN:

                    if multiplayer_active:
                        leave_multiplayer()
                    else:
                        reset_level()

                elif event.key == pygame.K_ESCAPE:

                    if multiplayer_active:
                        leave_multiplayer()
                    else:
                        game_state = STATE_MAIN_MENU

    # ========================================================
    # UPDATE
    # ========================================================

    if game_state == STATE_IMPORTING:

        update_audio_import()

    if game_state == STATE_PLAYING:

        # Démarrage différé de la musique après le pré-roll.
        if not multiplayer_music_started and get_song_time_ms() >= 0:
            play_level_music()
            multiplayer_music_started = True

        update_audio_mistake()
        update_missed_notes()

        reset_happened = False
        if not multiplayer_active:
            reset_happened = update_reset_hold()

        if not reset_happened:
            update_level_end()

        if multiplayer_active and multiplayer_session is not None:
            score = rhythm_score()
            accuracy = rhythm_accuracy()
            now_ticks = pygame.time.get_ticks()
            if (
                get_song_time_ms() >= 0
                and now_ticks - multiplayer_last_score_sent >= 500
            ):
                multiplayer_last_score_sent = now_ticks
                multiplayer_session.send(
                    "send_score",
                    score,
                    accuracy,
                    max_combo,
                )

    if (
        multiplayer_active
        and game_state == STATE_RESULTS
        and not multiplayer_finish_sent
        and multiplayer_session is not None
    ):
        score = rhythm_score()
        accuracy = rhythm_accuracy()
        multiplayer_session.send(
            "finish",
            score,
            accuracy,
            max_combo,
        )
        multiplayer_finish_sent = True

    # ========================================================
    # DRAW
    # ========================================================

    # --------------------------------------------------------
    # MAIN MENU
    # --------------------------------------------------------

    if game_state == STATE_MAIN_MENU:

        (
            play_rect,
            multiplayer_rect,
            import_rect,
            settings_rect,
            quit_rect,
        ) = (
            draw_main_menu()
        )

        # Souris
        for event in events:

            if (
                event.type
                == pygame.MOUSEBUTTONDOWN
                and
                event.button == 1
            ):

                if play_rect.collidepoint(
                    event.pos
                ):

                    open_song_library()

                elif multiplayer_rect.collidepoint(event.pos):
                    multiplayer_field = 0
                    multiplayer_error = ""
                    game_state = STATE_MULTIPLAYER_SETUP
                    pygame.key.start_text_input()

                elif quit_rect.collidepoint(
                    event.pos
                ):

                    running = False

                elif import_rect.collidepoint(
                    event.pos
                ):

                    import_wav_from_dialog()

                elif settings_rect.collidepoint(
                    event.pos
                ):

                    settings_index = 0
                    game_state = STATE_SETTINGS

    elif game_state == STATE_MULTIPLAYER_SETUP:

        multiplayer_field_rects = draw_multiplayer_setup()
        for event in events:
            if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
                continue
            for index, rect in enumerate(multiplayer_field_rects):
                if rect.collidepoint(event.pos):
                    multiplayer_field = index
                    break

    elif game_state == STATE_MULTIPLAYER_CONNECTING:

        screen.fill(BACKGROUND_COLOR)
        draw_centered_text(
            "Connexion aux salons...",
            font_big,
            HEIGHT // 2 - 30,
            TEXT_COLOR,
        )
        draw_centered_text(
            "Echap pour annuler",
            font_small,
            HEIGHT // 2 + 35,
            TEXT_SECONDARY,
        )

    elif game_state == STATE_MULTIPLAYER_ROOMS:

        draw_multiplayer_rooms()

    elif game_state == STATE_MULTIPLAYER_LOBBY:

        draw_multiplayer_lobby()

    elif game_state == STATE_SONG_SELECT:

        song_rects, selected_song, difficulty_minus, difficulty_plus = (
            draw_song_select()
        )
        for event in events:
            if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
                continue
            if difficulty_minus and difficulty_minus.collidepoint(event.pos):
                set_selected_difficulty(selected_difficulty_index - 1)
            elif difficulty_plus and difficulty_plus.collidepoint(event.pos):
                set_selected_difficulty(selected_difficulty_index + 1)
            else:
                for index, rect in song_rects:
                    if rect.collidepoint(event.pos):
                        selected_song_index = index
                        start_selected_song(stored_songs[index])
                        break

    elif game_state == STATE_SETTINGS:

        settings_controls = draw_settings()
        if waiting_for_keybind is None:
            for event in events:
                if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
                    continue

                if settings_controls["volume_minus"].collidepoint(event.pos):
                    set_music_volume(music_volume - 0.1)
                    settings_index = 0
                elif settings_controls["volume_plus"].collidepoint(event.pos):
                    set_music_volume(music_volume + 0.1)
                    settings_index = 0
                elif settings_controls["difficulty_minus"].collidepoint(event.pos):
                    set_selected_difficulty(selected_difficulty_index - 1)
                    settings_index = 1
                elif settings_controls["difficulty_plus"].collidepoint(event.pos):
                    set_selected_difficulty(selected_difficulty_index + 1)
                    settings_index = 1
                else:
                    for lane in range(4):
                        if settings_controls[f"lane_{lane}"].collidepoint(event.pos):
                            settings_index = 2 + lane
                            waiting_for_keybind = lane
                            break
                    else:
                        if settings_controls["reset"].collidepoint(event.pos):
                            settings_index = 6
                            waiting_for_keybind = 4
                        elif settings_controls["hold"].collidepoint(event.pos):
                            settings_index = 7
                            hold_to_reset = not hold_to_reset
                            save_app_settings()
                        elif settings_controls["show_keys"].collidepoint(event.pos):
                            settings_index = 8
                            show_key_below_row = not show_key_below_row
                            save_app_settings()
                        elif settings_controls["back"].collidepoint(event.pos):
                            game_state = STATE_MAIN_MENU

    elif game_state == STATE_IMPORTING:

        screen.fill(BACKGROUND_COLOR)
        draw_centered_text(
            "Preparation de la musique",
            font_big,
            180,
        )
        draw_centered_text(
            import_message,
            font,
            260,
            TEXT_SECONDARY,
        )
        draw_centered_text(
            f"Difficulte du generateur : {selected_difficulty}",
            font_small,
            320,
            TEXT_SECONDARY,
        )
        if active_import is not None:
            draw_centered_text(
                "La generation peut prendre quelques secondes.",
                font_small,
                370,
                TEXT_SECONDARY,
            )
        else:
            draw_centered_text(
                "Echap pour revenir au menu",
                font_small,
                420,
                TEXT_SECONDARY,
            )

    # --------------------------------------------------------
    # LEVEL SELECT
    # --------------------------------------------------------

    elif (
        game_state
        ==
        STATE_LEVEL_SELECT
    ):

        level_rects = (
            draw_level_select()
        )

        for event in events:

            if (
                event.type
                == pygame.MOUSEBUTTONDOWN
                and
                event.button == 1
            ):

                for (
                    index,
                    rect
                ) in level_rects:

                    if rect.collidepoint(
                        event.pos
                    ):

                        selected_level_index = (
                            index
                        )

                        selected = (
                            levels[index]
                        )

                        if selected["valid"]:

                            start_level(
                                selected
                            )

                        else:

                            level_select_message = (

                                "Impossible de lancer : "
                                + selected["reason"]

                            )

                        break

    # --------------------------------------------------------
    # PLAYING
    # --------------------------------------------------------

    elif (
        game_state
        ==
        STATE_PLAYING
    ):

        draw_background()

        draw_audio_visualizer()

        draw_roads()

        draw_depth_lines()

        update_and_draw_notes()

        draw_game_hud()

        if level_finished:

            draw_centered_text(
                "Musique terminée...",
                font_big,
                HEIGHT // 2 - 30,
                TEXT_COLOR
            )

    # --------------------------------------------------------
    # RESULTS
    # --------------------------------------------------------

    elif (
        game_state
        ==
        STATE_RESULTS
    ):

        replay_rect, menu_rect = (
            draw_results()
        )

        for event in events:

            if (
                event.type
                == pygame.MOUSEBUTTONDOWN
                and
                event.button == 1
            ):

                if replay_rect.collidepoint(
                    event.pos
                ):

                    if multiplayer_active:
                        leave_multiplayer()
                    else:
                        reset_level()

                elif menu_rect.collidepoint(
                    event.pos
                ):

                    if multiplayer_active:
                        leave_multiplayer()
                    else:
                        game_state = STATE_MAIN_MENU

    # ========================================================
    # DISPLAY
    # ========================================================

    pygame.display.flip()

    clock.tick(FPS)


# ============================================================
# QUITTER
# ============================================================

stop_music()

if multiplayer_session is not None:
    leave_multiplayer()

if database_connection is not None:
    database_connection.close()

pygame.quit()
