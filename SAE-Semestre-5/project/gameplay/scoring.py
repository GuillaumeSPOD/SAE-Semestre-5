HOLD_BONUS = 10


class Score:
    """Score du joueur. Sera remplace par le systeme a rangs en phase 3."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.hits = 0
        self.perfect = 0
        self.miss = 0
        self.combo = 0
        self.max_combo = 0
        self.holds = 0

    def value(self):
        return self.hits * self.max_combo + self.perfect + self.holds * HOLD_BONUS

    def accuracy(self):
        judged = self.hits + self.miss
        if judged <= 0:
            return 0.0
        return self.hits / judged
