import pygame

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
