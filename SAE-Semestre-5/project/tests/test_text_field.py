"""Tests du champ de saisie (app/ui/widgets.py, TextField).

Lancement : python -m unittest tests.test_text_field  (depuis la racine du projet)
"""

import importlib.util
import unittest
from types import SimpleNamespace

HAS_PYGAME = importlib.util.find_spec("pygame") is not None


@unittest.skipUnless(HAS_PYGAME, "pygame n'est pas installe")
class TextFieldTest(unittest.TestCase):
    def setUp(self) -> None:
        import pygame

        from app.ui.widgets import TextField

        self.pygame = pygame
        self.field = TextField((0, 0, 300, 40), "Titre", max_length=10)

    def type(self, text):
        self.field.handle_event(SimpleNamespace(type=self.pygame.TEXTINPUT, text=text))

    def key(self, key, mod=0):
        return self.field.handle_event(SimpleNamespace(type=self.pygame.KEYDOWN, key=key, mod=mod))

    def test_typing_and_backspace(self) -> None:
        self.type("abc")
        self.key(self.pygame.K_BACKSPACE)
        self.assertEqual(self.field.value, "ab")
        self.assertEqual(self.field.caret, 2)

    def test_insert_in_the_middle(self) -> None:
        self.field.set_value("ac")
        self.key(self.pygame.K_LEFT)
        self.type("b")
        self.assertEqual(self.field.value, "abc")

    def test_ctrl_a_then_type_replaces_everything(self) -> None:
        self.field.set_value("ancien")
        self.key(self.pygame.K_a, self.pygame.KMOD_CTRL)
        self.type("neuf")
        self.assertEqual(self.field.value, "neuf")

    def test_shift_selection_and_delete(self) -> None:
        self.field.set_value("abcdef")
        self.key(self.pygame.K_HOME)
        self.key(self.pygame.K_RIGHT, self.pygame.KMOD_SHIFT)
        self.key(self.pygame.K_RIGHT, self.pygame.KMOD_SHIFT)
        self.key(self.pygame.K_DELETE)
        self.assertEqual(self.field.value, "cdef")

    def test_max_length(self) -> None:
        self.type("0123456789ABC")
        self.assertEqual(self.field.value, "0123456789")

    def test_other_keys_are_not_used(self) -> None:
        # Haut/Bas/Echap restent pour l'ecran (changer d'element, revenir).
        self.assertFalse(self.key(self.pygame.K_UP))
        self.assertFalse(self.key(self.pygame.K_ESCAPE))

    def test_disabled_field_ignores_typing(self) -> None:
        self.field.enabled = False
        self.type("abc")
        self.assertEqual(self.field.value, "")


if __name__ == "__main__":
    unittest.main()
