"""Enregistrement des scores en fin de partie solo.

Sans pygame : utilisable et testable sans ouvrir de fenetre.
"""

from data import repo

BEST_SCORES_SHOWN = 5


def save_solo_score(connection, level_id, score, limit=BEST_SCORES_SHOWN):
    """Enregistre le score d'une partie solo et renvoie de quoi l'afficher.

    score est l'objet Score du jeu (gameplay/scoring.py) : on utilise
    score.value(), score.accuracy() (entre 0 et 1) et score.max_combo.

    Renvoie un dict :
      - "score_id"  : id du score enregistre ;
      - "first"     : True si c'est le premier score de ce niveau ;
      - "is_record" : True si le score bat l'ancien meilleur score ;
      - "best"      : les meilleurs scores du niveau (liste de dict).
    """
    previous = repo.best_scores(connection, level_id, limit=1)
    previous_best = previous[0]["score"] if previous else None

    value = score.value()
    score_id = repo.add_score(
        connection, level_id, value, score.accuracy(), score.max_combo, mode="solo"
    )
    return {
        "score_id": score_id,
        "first": previous_best is None,
        "is_record": previous_best is not None and value > previous_best,
        "best": repo.best_scores(connection, level_id, limit=limit),
    }

