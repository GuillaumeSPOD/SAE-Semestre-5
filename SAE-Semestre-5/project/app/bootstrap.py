import pygame

from app import audio
from app.manager import SceneManager
from app.multiplayer import MultiplayerClient
from app.scenes.gameplay_scene import GameplayScene
from app.scenes.generate import GenerateScene
from app.scenes.main_menu import MainMenuScene
from app.scenes.multiplayer import (
    MultiplayerConnectingScene,
    MultiplayerLobbyScene,
    MultiplayerMusicScene,
    MultiplayerRoomsScene,
    MultiplayerSetupScene,
)
from app.scenes.results import ResultsScene
from app.scenes.settings import SettingsScene
from app.scenes.song_select import SongSelectScene
from app.scenes.stats import StatsScene
from app.state import AppState
from app.ui.theme import WIDTH, HEIGHT

FPS = 60


def build_manager():
    pygame.mixer.pre_init(buffer=512)
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("BeatForge")
    audio.init()

    state = AppState()
    state.load()
    manager = SceneManager(screen, state)
    manager.mp = MultiplayerClient()

    manager.register("main_menu", MainMenuScene(manager))
    manager.register("song_select", SongSelectScene(manager))
    manager.register("generate", GenerateScene(manager))
    manager.register("settings", SettingsScene(manager))
    manager.register("stats", StatsScene(manager))
    manager.register("mp_setup", MultiplayerSetupScene(manager))
    manager.register("mp_connecting", MultiplayerConnectingScene(manager))
    manager.register("mp_music", MultiplayerMusicScene(manager))
    manager.register("mp_rooms", MultiplayerRoomsScene(manager))
    manager.register("mp_lobby", MultiplayerLobbyScene(manager))
    manager.register("gameplay", GameplayScene(manager))
    manager.register("results", ResultsScene(manager))
    manager.start("main_menu")
    return manager


def run():
    manager = build_manager()
    clock = pygame.time.Clock()

    while manager.running:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)
        events = pygame.event.get()
        for event in events:
            if event.type == pygame.QUIT:
                manager.running = False
        manager.mp.poll(manager)
        manager.handle_events(events)
        manager.update(dt)
        manager.draw()
        pygame.display.flip()

    audio.stop()
    manager.mp.reset()
    manager.state.close()
    pygame.quit()
