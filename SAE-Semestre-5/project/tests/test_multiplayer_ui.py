import unittest
from types import SimpleNamespace

import pygame

from app.scenes.multiplayer import MultiplayerSetupScene
from app.ui import theme


class MultiplayerSetupInputTests(unittest.TestCase):
    def setUp(self):
        pygame.font.init()
        state = SimpleNamespace(
            mp_name="Joueur",
            mp_host="",
            mp_room_code="",
        )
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

    def test_setup_only_has_name_and_room_code_fields(self):
        self.assertEqual(len(self.scene.rects), 2)

    def test_room_code_can_be_entered_with_keyboard(self):
        code_field = self.scene.rects[1]
        self.scene.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN,
                button=1,
                pos=(code_field.x + 16, code_field.centery),
            )
        )
        self.scene.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP,
                button=1,
                pos=(code_field.x + 16, code_field.centery),
            )
        )
        self.scene.handle_event(
            pygame.event.Event(pygame.TEXTINPUT, text="abcz23")
        )

        self.assertEqual(self.state.mp_room_code, "ABCZ23")


if __name__ == "__main__":
    unittest.main()
