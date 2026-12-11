"""Tests de l'enregistrement des scores solo (utils/scores.py et ecran de resultats).

Lancement : python -m unittest tests.test_scores  (depuis la racine du projet)
"""

import importlib.util
import unittest
from types import SimpleNamespace

from data import db, repo
from utils.scores import grade, save_solo_score

HASH = "a" * 64
HAS_PYGAME = importlib.util.find_spec("pygame") is not None


class FakeScore:
    """Imite gameplay.scoring.Score avec des valeurs choisies."""

    def __init__(self, value, accuracy=0.9, max_combo=10, hits=9, perfect=4, miss=1):
        self._value = value
        self._accuracy = accuracy
        self.max_combo = max_combo
        self.hits = hits
        self.perfect = perfect
        self.miss = miss

    def value(self):
        return self._value

    def accuracy(self):
        return self._accuracy


def make_level_in_db(connection):
    song_id = repo.add_song(connection, HASH, "Test", f"{HASH}.wav", 15000)
    return repo.add_level(connection, song_id, {
        "version": 1, "generator_version": 1, "difficulty": 40,
        "notes": [[100, 0, 0], [600, 1, 0]],
    })


class SaveSoloScoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = db.connect(":memory:")
        self.level_id = make_level_in_db(self.conn)

    def tearDown(self) -> None:
        self.conn.close()

    def test_first_score_is_saved(self) -> None:
        result = save_solo_score(self.conn, self.level_id, FakeScore(500, 0.75, 12))
        self.assertTrue(result["first"])
        self.assertFalse(result["is_record"])
        saved = repo.best_scores(self.conn, self.level_id)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["id"], result["score_id"])
        self.assertEqual(saved[0]["score"], 500)
        self.assertEqual(saved[0]["accuracy"], 0.75)
        self.assertEqual(saved[0]["max_combo"], 12)
        self.assertEqual(saved[0]["mode"], "solo")
        self.assertEqual((saved[0]["hits"], saved[0]["perfect"], saved[0]["miss"]), (9, 4, 1))

    def test_better_score_is_a_record(self) -> None:
        first = save_solo_score(self.conn, self.level_id, FakeScore(500))
        self.assertIsNone(first["previous_best"])
        result = save_solo_score(self.conn, self.level_id, FakeScore(800))
        self.assertTrue(result["is_record"])
        self.assertEqual(result["previous_best"], 500)
        self.assertFalse(result["first"])
        self.assertEqual(result["best"][0]["id"], result["score_id"])

    def test_worse_or_equal_score_is_not_a_record(self) -> None:
        save_solo_score(self.conn, self.level_id, FakeScore(500))
        self.assertFalse(save_solo_score(self.conn, self.level_id, FakeScore(300))["is_record"])
        self.assertFalse(save_solo_score(self.conn, self.level_id, FakeScore(500))["is_record"])

    def test_best_list_is_sorted_and_limited(self) -> None:
        for value in (100, 700, 300, 900, 500, 200):
            result = save_solo_score(self.conn, self.level_id, FakeScore(value))
        self.assertEqual([row["score"] for row in result["best"]], [900, 700, 500, 300, 200])

    def test_zero_score_is_accepted(self) -> None:
        # Partie sans aucune note touchee : precision 0, combo 0.
        result = save_solo_score(self.conn, self.level_id, FakeScore(0, 0.0, 0))
        self.assertEqual(result["best"][0]["score"], 0)


class GradeTest(unittest.TestCase):
    def test_grades(self) -> None:
        self.assertEqual(grade(1.0), "S")
        self.assertEqual(grade(0.95), "S")
        self.assertEqual(grade(0.94), "A")
        self.assertEqual(grade(0.85), "A")
        self.assertEqual(grade(0.70), "B")
        self.assertEqual(grade(0.50), "C")
        self.assertEqual(grade(0.49), "D")
        self.assertEqual(grade(0.0), "D")


@unittest.skipUnless(HAS_PYGAME, "pygame n'est pas installe")
class ResultsSceneTest(unittest.TestCase):
    """L'ecran de resultats enregistre une fois par partie, et seulement en solo."""

    def setUp(self) -> None:
        from app.scenes.results import ResultsScene

        self.conn = db.connect(":memory:")
        self.level_id = make_level_in_db(self.conn)
        self.gameplay = SimpleNamespace(score=FakeScore(500), game_start_ticks=1000)
        state = SimpleNamespace(
            db=lambda: self.conn,
            current_level={"level_id": self.level_id, "name": "Test"},
        )
        self.manager = SimpleNamespace(
            state=state,
            mp=SimpleNamespace(active=False, session=None, finish_sent=False),
            scenes={"gameplay": self.gameplay},
        )
        self.scene = ResultsScene(self.manager)

    def tearDown(self) -> None:
        self.conn.close()

    def count(self):
        return len(repo.best_scores(self.conn, self.level_id, limit=100))

    def test_score_saved_once_per_game(self) -> None:
        self.scene.on_enter()
        self.scene.on_enter()  # ecran reaffiche pour la meme partie
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.scene.score_message, "Premier score !")

    def test_replay_saves_a_new_score(self) -> None:
        self.scene.on_enter()
        self.gameplay.game_start_ticks = 5000  # nouvelle partie (Rejouer)
        self.gameplay.score = FakeScore(900)
        self.scene.on_enter()
        self.assertEqual(self.count(), 2)
        self.assertEqual(self.scene.score_message, "Nouveau record !")
        self.assertTrue(self.scene.is_record)
        self.assertEqual(self.scene.previous_best, 500)

    def test_animation_restarts_on_each_game(self) -> None:
        self.scene.on_enter()
        self.scene.update(2.0)
        self.assertEqual(self.scene.progress(), 1.0)   # le score a fini de defiler
        self.gameplay.game_start_ticks = 5000
        self.scene.on_enter()
        self.assertEqual(self.scene.progress(), 0.0)   # il repart de 0

    def test_multiplayer_does_not_save_locally(self) -> None:
        self.manager.mp.active = True
        self.scene.on_enter()
        self.assertEqual(self.count(), 0)

    def test_level_without_id_is_ignored(self) -> None:
        self.manager.state.current_level = {"name": "Niveau du reseau"}
        self.scene.on_enter()
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.scene.best_scores, [])


if __name__ == "__main__":
    unittest.main()
