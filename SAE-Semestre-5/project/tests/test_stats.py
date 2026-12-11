"""Tests des statistiques (data/repo.py, utils/stats.py et ecran des statistiques).

Lancement : python -m unittest tests.test_stats  (depuis la racine du projet)
"""

import importlib.util
import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

from config import GENERATOR_VERSION
from data import db, repo
from utils import stats

HAS_PYGAME = importlib.util.find_spec("pygame") is not None


def add_song(connection, letter, title, duration_ms):
    return repo.add_song(connection, letter * 64, title, f"{letter}.wav", duration_ms)


def add_level(connection, song_id, difficulty, generator_version=GENERATOR_VERSION):
    return repo.add_level(connection, song_id, {
        "version": 1, "generator_version": generator_version,
        "difficulty": difficulty, "notes": [[100, 0, 0]],
    })


class PlayerStatsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = db.connect(":memory:")

    def tearDown(self) -> None:
        self.conn.close()

    def test_no_games(self) -> None:
        result = repo.player_stats(self.conn)
        self.assertEqual(result["games"], 0)
        self.assertEqual(result["total_ms"], 0)
        self.assertIsNone(result["average_accuracy"])
        self.assertIsNone(result["best_combo"])
        self.assertIsNone(result["favorite_song"])
        self.assertIsNone(result["best_score"])
        self.assertIsNone(result["favorite_difficulty"])
        self.assertIsNone(result["last_played"])

    def test_totals_and_favorite_song(self) -> None:
        song_a = add_song(self.conn, "a", "Alpha", 60000)
        song_b = add_song(self.conn, "b", "Bravo", 30000)
        level_a = add_level(self.conn, song_a, 40)
        level_b = add_level(self.conn, song_b, 40)
        repo.add_score(self.conn, level_a, 1000, 0.5, 10)
        repo.add_score(self.conn, level_b, 3000, 0.9, 25)
        repo.add_score(self.conn, level_b, 2000, 0.7, 15)

        result = repo.player_stats(self.conn)
        self.assertEqual(result["games"], 3)
        self.assertEqual(result["total_ms"], 60000 + 2 * 30000)
        self.assertAlmostEqual(result["average_accuracy"], (0.5 + 0.9 + 0.7) / 3)
        self.assertEqual(result["best_combo"], 25)
        self.assertEqual(result["best_score"], 3000)
        self.assertEqual(result["favorite_song"], "Bravo")
        self.assertEqual(result["favorite_song_games"], 2)
        self.assertEqual(result["best_score_title"], "Bravo")
        self.assertEqual(result["best_score_difficulty"], 40)
        self.assertEqual(result["favorite_difficulty"], 40)
        self.assertEqual(result["favorite_difficulty_games"], 3)
        self.assertAlmostEqual(result["average_difficulty"], 40)
        self.assertIsNotNone(result["last_played"])

    def test_favorite_difficulty(self) -> None:
        song = add_song(self.conn, "a", "Alpha", 60000)
        easy = add_level(self.conn, song, 20)
        hard = add_level(self.conn, song, 80)
        repo.add_score(self.conn, easy, 100, 0.5, 1)
        for _ in range(2):
            repo.add_score(self.conn, hard, 100, 0.5, 1)
        result = repo.player_stats(self.conn)
        self.assertEqual(result["favorite_difficulty"], 80)
        self.assertEqual(result["favorite_difficulty_games"], 2)
        self.assertAlmostEqual(result["average_difficulty"], (20 + 80 + 80) / 3)

    def test_score_history_in_play_order(self) -> None:
        song = add_song(self.conn, "a", "Alpha", 60000)
        first = add_level(self.conn, song, 20)
        second = add_level(self.conn, song, 80)
        for level, value in ((first, 300), (second, 100), (first, 500)):
            repo.add_score(self.conn, level, value, 0.5, 1)
        self.assertEqual([g["score"] for g in repo.score_history(self.conn)], [300, 100, 500])
        self.assertEqual([g["score"] for g in repo.score_history(self.conn, first)], [300, 500])


class LevelSummariesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = db.connect(":memory:")
        song = add_song(self.conn, "a", "Alpha", 60000)
        self.played = add_level(self.conn, song, 60)
        self.never = add_level(self.conn, song, 20)
        repo.add_score(self.conn, self.played, 500, 0.6, 5)
        repo.add_score(self.conn, self.played, 900, 0.8, 9)

    def tearDown(self) -> None:
        self.conn.close()

    def test_all_levels_with_their_summary(self) -> None:
        rows = repo.level_summaries(self.conn)
        self.assertEqual([row["difficulty"] for row in rows], [20, 60])  # tri par difficulte
        never, played = rows
        self.assertEqual(never["games"], 0)
        self.assertIsNone(never["best_score"])
        self.assertEqual(played["level_id"], self.played)
        self.assertEqual(played["games"], 2)
        self.assertEqual(played["best_score"], 900)
        self.assertEqual(played["best_accuracy"], 0.8)
        self.assertIsNotNone(played["last_played"])

    def test_visible_levels_hides_old_unplayed_versions(self) -> None:
        summaries = [
            {"games": 0, "generator_version": 1},  # ancien, jamais joue -> cache
            {"games": 3, "generator_version": 1},  # ancien mais joue -> garde
            {"games": 0, "generator_version": 2},  # version actuelle -> garde
        ]
        self.assertEqual(stats.visible_levels(summaries, 2), summaries[1:])


class GroupBySongTest(unittest.TestCase):
    def test_groups_levels_and_sums_per_song(self) -> None:
        levels = [
            {"song_id": 1, "title": "Alpha", "difficulty": 80, "games": 2,
             "best_score": 900, "best_accuracy": 0.8},
            {"song_id": 2, "title": "Bravo", "difficulty": 50, "games": 0,
             "best_score": None, "best_accuracy": None},
            {"song_id": 1, "title": "Alpha", "difficulty": 20, "games": 1,
             "best_score": 400, "best_accuracy": 0.95},
        ]
        songs = stats.group_by_song(levels)
        self.assertEqual([song["title"] for song in songs], ["Alpha", "Bravo"])
        alpha, bravo = songs
        self.assertEqual([lvl["difficulty"] for lvl in alpha["levels"]], [20, 80])
        self.assertEqual(alpha["games"], 3)
        self.assertEqual(alpha["best_score"], 900)
        self.assertEqual(alpha["best_accuracy"], 0.95)
        self.assertEqual(bravo["games"], 0)
        self.assertIsNone(bravo["best_score"])


class CalculationsTest(unittest.TestCase):
    TODAY = date(2026, 12, 9)

    @staticmethod
    def at(day):
        # midi UTC : le meme jour en heure locale (en France comme ailleurs en Europe)
        return f"2026-12-{day:02d}T12:00:00Z"

    def test_streaks(self) -> None:
        days = [1, 2, 3, 5, 8, 9, 9]  # 3 jours de suite, puis 8 et 9
        current, best = stats.streaks([self.at(d) for d in days], today=self.TODAY)
        self.assertEqual((current, best), (2, 3))

    def test_streak_still_running_if_played_yesterday(self) -> None:
        current, _ = stats.streaks([self.at(7), self.at(8)], today=self.TODAY)
        self.assertEqual(current, 2)

    def test_streak_broken(self) -> None:
        current, best = stats.streaks([self.at(5), self.at(6)], today=self.TODAY)
        self.assertEqual((current, best), (0, 2))

    def test_no_games_no_streak(self) -> None:
        self.assertEqual(stats.streaks([], today=self.TODAY), (0, 0))

    def test_records(self) -> None:
        history = [
            {"level_id": 1, "score": 500},   # premiere partie : pas un record battu
            {"level_id": 1, "score": 400},
            {"level_id": 2, "score": 100},   # premiere partie d'un autre niveau
            {"level_id": 1, "score": 700},   # record battu
            {"level_id": 1, "score": 700},   # egalite : pas un record
            {"level_id": 2, "score": 150},   # record battu
        ]
        self.assertEqual(stats.record_flags(history), [False, False, False, True, False, True])
        self.assertEqual(stats.count_records(history), 2)

    def test_format_relative(self) -> None:
        self.assertEqual(stats.format_relative(self.at(9), today=self.TODAY), "Aujourd'hui")
        self.assertEqual(stats.format_relative(self.at(8), today=self.TODAY), "Hier")
        self.assertEqual(stats.format_relative(self.at(2), today=self.TODAY), "Il y a 7 j")
        self.assertEqual(stats.format_relative(None), "-")


class FormattingTest(unittest.TestCase):
    def test_format_duration(self) -> None:
        self.assertEqual(stats.format_duration(0), "0 s")
        self.assertEqual(stats.format_duration(42_000), "42 s")
        self.assertEqual(stats.format_duration(95_000), "1 min 35 s")
        self.assertEqual(stats.format_duration(3_725_000), "1 h 02 min")

    def test_format_accuracy(self) -> None:
        self.assertEqual(stats.format_accuracy(0.773), "77 %")
        self.assertEqual(stats.format_accuracy(1.0), "100 %")
        self.assertEqual(stats.format_accuracy(None), "-")

    def test_format_date(self) -> None:
        text = stats.format_date("2026-12-09T15:02:11Z")
        self.assertRegex(text, r"^\d\d/12/2026 \d\d:02$")  # heure locale
        self.assertEqual(stats.format_date(None), "-")
        self.assertEqual(stats.format_date("pas une date"), "pas une date")


@unittest.skipUnless(HAS_PYGAME, "pygame n'est pas installe")
class StatsSceneTest(unittest.TestCase):
    """Organisation : musique -> niveaux (difficultes) -> scores."""

    def setUp(self) -> None:
        from app.scenes.stats import StatsScene

        self.conn = db.connect(":memory:")
        alpha = add_song(self.conn, "a", "Alpha", 60000)
        bravo = add_song(self.conn, "b", "Bravo", 30000)
        self.alpha_hard = add_level(self.conn, alpha, 80)
        add_level(self.conn, alpha, 20)                # jamais joue
        bravo_level = add_level(self.conn, bravo, 50)
        for value in (500, 900, 700):
            repo.add_score(self.conn, self.alpha_hard, value, 0.8, 9)
        repo.add_score(self.conn, bravo_level, 300, 0.5, 3)
        manager = SimpleNamespace(state=SimpleNamespace(db=lambda: self.conn), go=mock.Mock())
        self.scene = StatsScene(manager)
        self.scene.on_enter()

    def tearDown(self) -> None:
        self.conn.close()

    def keys(self):
        rows, _ = self.scene.layout()
        return [key for key, _, _ in rows]

    def test_levels_are_grouped_under_their_song(self) -> None:
        self.assertEqual(self.scene.stats["games"], 4)
        self.assertEqual([song["title"] for song in self.scene.songs], ["Alpha", "Bravo"])
        alpha = self.scene.songs[0]
        self.assertEqual([lvl["difficulty"] for lvl in alpha["levels"]], [20, 80])
        self.assertEqual(alpha["games"], 3)
        self.assertEqual(alpha["best_score"], 900)
        # Au depart, tout est ferme : on ne voit que les musiques.
        self.assertEqual(self.keys(), [("song", 0), ("song", 1)])

    def test_open_song_then_level(self) -> None:
        self.scene.toggle_song(0)
        self.assertEqual(self.keys(), [("song", 0), ("level", 0, 0), ("level", 0, 1), ("song", 1)])
        self.scene.toggle_level(0, 1)  # difficulte 80
        self.assertEqual([row["score"] for row in self.scene.top_scores], [900, 700, 500])
        self.assertIn(("score", 0, 1, 2), self.keys())
        self.scene.toggle_level(0, 1)  # on referme
        self.assertIsNone(self.scene.expanded_level)

    def test_closing_song_closes_its_scores(self) -> None:
        self.scene.toggle_song(0)
        self.scene.toggle_level(0, 1)
        self.scene.toggle_song(0)
        self.assertEqual(self.keys(), [("song", 0), ("song", 1)])
        self.assertEqual(self.scene.top_scores, [])

    def test_cursor_skips_score_rows(self) -> None:
        self.scene.toggle_song(0)
        self.scene.toggle_level(0, 1)
        self.scene.move(1)  # depuis le niveau ouvert, on passe a la musique suivante
        self.assertEqual(self.scene.cursor, ("song", 1))

    def test_never_played_level_does_not_open(self) -> None:
        self.scene.toggle_song(0)
        self.scene.toggle_level(0, 0)  # difficulte 20, jamais jouee
        self.assertIsNone(self.scene.expanded_level)
        self.assertIn("pas encore", self.scene.message)

    def test_summary_is_computed(self) -> None:
        summary = self.scene.summary
        self.assertEqual(summary["songs"], 2)
        self.assertEqual(summary["levels"], 3)
        self.assertEqual(summary["never_played"], 1)
        self.assertEqual(summary["records"], 1)  # 500 puis 900 (puis 700 : non)
        self.assertGreaterEqual(summary["streak"], 1)  # joue aujourd'hui

    def test_tabs(self) -> None:
        self.assertEqual(self.scene.tab, 0)      # on arrive sur le Resume
        self.scene.switch_tab(1)
        self.assertEqual(self.scene.tab, 1)      # Progression
        self.scene.switch_tab(3)                 # on reboucle
        self.assertEqual(self.scene.tab, 0)

    def test_progress_tab_data(self) -> None:
        progress = self.scene.progress
        self.assertEqual(len(progress["calendar"]), 12)
        self.assertEqual(progress["days_played"], 1)            # toutes jouees aujourd'hui
        self.assertIsNotNone(progress["moment"])
        self.assertEqual(sum(progress["grades"].values()), 4)   # 4 parties en tout
        self.scene.on_enter()
        self.assertEqual(self.scene.tab, 0)

    def test_open_level_shows_progression_before_scores(self) -> None:
        self.scene.toggle_song(0)
        self.scene.toggle_level(0, 1)
        keys = self.keys()
        graph = keys.index(("graph", 0, 1))
        self.assertEqual(keys[graph + 1], ("score", 0, 1, 0))
        self.assertEqual([g["score"] for g in self.scene.history], [500, 900, 700])

    def test_single_song_is_opened_automatically(self) -> None:
        with mock.patch("utils.stats.group_by_song", return_value=[self.scene.songs[0]]):
            self.scene.on_enter()
        self.assertEqual(self.scene.expanded_song, 0)


class DetailedStatsTest(unittest.TestCase):
    """Totaux de notes, full combos et artistes (repo.player_stats)."""

    def test_totals_use_only_games_with_details(self) -> None:
        conn = db.connect(":memory:")
        self.addCleanup(conn.close)
        song = repo.add_song(conn, "a" * 64, "Alpha", "a.wav", 60000, artist="Artiste A")
        repo.add_song(conn, "b" * 64, "Bravo", "b.wav", 60000, artist="Artiste B")
        level = add_level(conn, song, 40)
        repo.add_score(conn, level, 100, 0.5, 3)                                  # ancienne partie
        repo.add_score(conn, level, 900, 1.0, 50, hits=50, perfect=30, miss=0)    # full combo
        repo.add_score(conn, level, 500, 0.8, 20, hits=40, perfect=10, miss=10)
        result = repo.player_stats(conn)
        self.assertEqual(result["games"], 3)
        self.assertEqual(result["detailed_games"], 2)
        self.assertEqual(result["total_hits"], 90)
        self.assertEqual(result["total_perfect"], 40)
        self.assertEqual(result["total_miss"], 10)
        self.assertEqual(result["full_combos"], 1)
        self.assertEqual(result["artists"], 2)
        self.assertEqual(result["favorite_artist"], "Artiste A")
        self.assertEqual(result["favorite_artist_games"], 3)

    def test_no_games(self) -> None:
        conn = db.connect(":memory:")
        self.addCleanup(conn.close)
        result = repo.player_stats(conn)
        self.assertEqual((result["detailed_games"], result["total_hits"], result["full_combos"]),
                         (0, 0, 0))
        self.assertIsNone(result["favorite_artist"])


class ProgressCalculationsTest(unittest.TestCase):
    TODAY = date(2026, 12, 9)   # un mercredi

    @staticmethod
    def at(day, hour=12):
        return f"2026-12-{day:02d}T{hour:02d}:00:00Z"

    def test_games_per_day(self) -> None:
        counts = stats.games_per_day([self.at(8), self.at(8), self.at(9)])
        self.assertEqual(counts, {date(2026, 12, 8): 2, date(2026, 12, 9): 1})

    def test_calendar_weeks(self) -> None:
        columns = stats.calendar_weeks({date(2026, 12, 8): 2}, weeks=3, today=self.TODAY)
        self.assertEqual(len(columns), 3)
        self.assertTrue(all(len(column) == 7 for column in columns))
        self.assertEqual(columns[0][0][0], date(2026, 11, 23))      # lundi, 3 semaines avant
        last = columns[-1]
        self.assertEqual(last[1], (date(2026, 12, 8), 2))           # mardi : 2 parties
        self.assertEqual(last[2], (date(2026, 12, 9), 0))           # aujourd'hui
        self.assertIsNone(last[3])                                  # jeudi : pas encore arrive

    def test_progression(self) -> None:
        history = [{"accuracy": acc, "score": acc * 1000} for acc in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)]
        result = stats.progression(history, sample=2)
        self.assertEqual(result["sample"], 2)
        self.assertAlmostEqual(result["first_accuracy"], 0.55)
        self.assertAlmostEqual(result["last_accuracy"], 0.95)
        self.assertAlmostEqual(result["last_score"], 950)
        self.assertIsNone(stats.progression(history[:3]))           # pas assez de parties

    def test_favorite_moment(self) -> None:
        # Les heures sont en heure locale : on part d'heures locales pour construire l'UTC.
        from datetime import datetime, timezone

        def local(hour):
            moment = datetime(2026, 12, 9, hour).astimezone().astimezone(timezone.utc)
            return moment.strftime("%Y-%m-%dT%H:%M:%SZ")

        name, share = stats.favorite_moment([local(20), local(21), local(9)])
        self.assertEqual(name, "le soir")
        self.assertAlmostEqual(share, 2 / 3)
        self.assertEqual(stats.favorite_moment([local(2)])[0], "la nuit")
        self.assertIsNone(stats.favorite_moment([]))

    def test_grade_counts(self) -> None:
        counts = stats.grade_counts([{"accuracy": a} for a in (1.0, 0.96, 0.9, 0.3)])
        self.assertEqual(counts, {"S": 2, "A": 1, "B": 0, "C": 0, "D": 1})

    def test_perfect_rate(self) -> None:
        self.assertAlmostEqual(stats.perfect_rate(25, 100), 0.25)
        self.assertIsNone(stats.perfect_rate(0, 0))


if __name__ == "__main__":
    unittest.main()
