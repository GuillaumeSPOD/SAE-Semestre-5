import pygame
from pathlib import Path
AVAILABLE = False


def init():
    global AVAILABLE
    try:
        pygame.mixer.init()
        AVAILABLE = True
    except pygame.error as error:
        print("[AUDIO] Impossible d'initialiser le son :", error)
        AVAILABLE = False


def ready():
    return AVAILABLE and pygame.mixer.get_init() is not None


def set_volume(value):
    if ready():
        pygame.mixer.music.set_volume(value)


def stop():
    if ready():
        pygame.mixer.music.stop()


def play(path, volume):
    if path is None or not ready():
        return
    try:
        pygame.mixer.music.stop()
        pygame.mixer.music.unload()
    except pygame.error:
        pass
    try:
        pygame.mixer.music.load(str(path.resolve()))
        pygame.mixer.music.set_volume(volume)
        pygame.mixer.music.play()
    except pygame.error as error:
        print("[AUDIO] Erreur de lecture :", error)


SFX_DIR = Path(__file__).resolve().parent.parent / "sfx"
SFX = {}
SFX_VOLUME = 0.3


def set_sfx_volume(value):
    global SFX_VOLUME
    SFX_VOLUME = value


def play_sfx(name, loops=0):
    if not ready():
        return
    try:
        if name not in SFX:
            SFX[name] = pygame.mixer.Sound(str(SFX_DIR / f"{name}.wav"))
        SFX[name].set_volume(SFX_VOLUME)
        SFX[name].play(loops=loops)
    except (pygame.error, FileNotFoundError) as error:
        print("[AUDIO] Effet impossible :", error)


def stop_sfx(name):
    if name in SFX:
        SFX[name].stop()
