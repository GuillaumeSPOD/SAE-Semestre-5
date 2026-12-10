import unittest
from types import SimpleNamespace

import pygame

from app.scenes.multiplayer import MultiplayerSetupScene
from app.ui import theme


class MultiplayerSetupInputTests(unittest.TestCase):
    def setUp(self):
        pygame.font.init()
        state = SimpleNamespace(mp_name="Joueur", mp_room_code="")
        multiplayer = SimpleNamespace(error="", selected_room=None)
        manager = SimpleNamespace(
            state=state,
            mp=multiplayer,
            scenes={},
            go=lambda *args: None,
        )
        self.scene = MultiplayerSetupScene(manager)
        self.state = state

    def test_mouse_drag_selects_name_and_replaces_it(self):
        inner_x = self.scene.rects[0].x + 16
        font = theme.get_font(24)
        start = pygame.event.Event(
            pygame.MOUSEBUTTONDOWN,
            button=1,
            pos=(inner_x, self.scene.rects[0].centery),
        )
        drag = pygame.event.Event(
            pygame.MOUSEMOTION,
            pos=(inner_x + font.size("Joueur")[0] + 8,
                 self.scene.rects[0].centery),
            rel=(0, 0),
            buttons=(1, 0, 0),
        )
        release = pygame.event.Event(
            pygame.MOUSEBUTTONUP,
            button=1,
            pos=drag.pos,
        )
        self.scene.handle_event(start)
        self.scene.handle_event(drag)
        self.scene.handle_event(release)
        self.scene.handle_event(
            pygame.event.Event(pygame.TEXTINPUT, text="Alice")
        )

        self.assertEqual(self.state.mp_name, "Alice")

    def test_ctrl_a_replaces_name_without_retyping_backspaces(self):
        self.scene.handle_event(
            pygame.event.Event(
                pygame.KEYDOWN,
                key=pygame.K_a,
                mod=pygame.KMOD_CTRL,
            )
        )
        self.scene.handle_event(
            pygame.event.Event(pygame.TEXTINPUT, text="Alice")
        )

        self.assertEqual(self.state.mp_name, "Alice")


if __name__ == "__main__":
    unittest.main()
