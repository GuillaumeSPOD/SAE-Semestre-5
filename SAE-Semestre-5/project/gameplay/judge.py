"""Tap-note scoring shared by the client game loop and unit tests."""

from typing import Sequence


class ScoreTracker:
    WINDOWS = (35, 75, 120)
    GRADES = (("PERFECT", 1000, 1.0), ("GOOD", 700, 0.75), ("OK", 300, 0.4))

    def __init__(self, notes: Sequence[Sequence[int]]) -> None:
        self.notes = [tuple(note) for note in notes]
        self.judged = [False] * len(self.notes)
        self.score = 0
        self.combo = 0
        self.max_combo = 0
        self.judgement_count = 0
        self.accuracy_total = 0.0

    @property
    def accuracy(self) -> float:
        if not self.judgement_count:
            return 0.0
        return self.accuracy_total / self.judgement_count

    @property
    def complete(self) -> bool:
        return all(self.judged)

    def hit(self, column: int, elapsed_ms: int) -> str | None:
        self.expire(elapsed_ms)
        candidates = [
            (abs(elapsed_ms - note[0]), index)
            for index, note in enumerate(self.notes)
            if note[1] == column and not self.judged[index]
        ]
        if not candidates:
            return None
        difference, index = min(candidates)
        if difference > self.WINDOWS[-1]:
            return None

        self.judged[index] = True
        self.judgement_count += 1
        for window, (grade, points, accuracy) in zip(self.WINDOWS, self.GRADES):
            if difference <= window:
                self.score += points
                self.combo += 1
                self.max_combo = max(self.max_combo, self.combo)
                self.accuracy_total += accuracy
                return grade
        return None

    def expire(self, elapsed_ms: int) -> int:
        misses = 0
        for index, note in enumerate(self.notes):
            if not self.judged[index] and elapsed_ms > note[0] + self.WINDOWS[-1]:
                self.judged[index] = True
                self.judgement_count += 1
                self.combo = 0
                misses += 1
        return misses