import unittest

from gameplay.judge import ScoreTracker


class ScoreTrackerTests(unittest.TestCase):
    def test_judges_hits_and_tracks_live_accuracy(self):
        tracker = ScoreTracker([[1000, 0, 0], [2000, 1, 0]])

        self.assertEqual(tracker.hit(0, 1020), "PERFECT")
        self.assertEqual(tracker.hit(1, 2060), "GOOD")
        self.assertEqual(tracker.score, 1700)
        self.assertEqual(tracker.max_combo, 2)
        self.assertAlmostEqual(tracker.accuracy, 0.875)
        self.assertTrue(tracker.complete)

    def test_missed_note_breaks_combo_and_counts_as_zero_accuracy(self):
        tracker = ScoreTracker([[100, 0, 0], [300, 0, 0]])
        tracker.hit(0, 100)

        self.assertEqual(tracker.expire(421), 1)
        self.assertEqual(tracker.combo, 0)
        self.assertAlmostEqual(tracker.accuracy, 0.5)
        self.assertTrue(tracker.complete)

    def test_ignores_input_outside_judgement_window(self):
        tracker = ScoreTracker([[1000, 0, 0]])

        self.assertIsNone(tracker.hit(0, 879))
        self.assertEqual(tracker.hit(0, 1000), "PERFECT")
