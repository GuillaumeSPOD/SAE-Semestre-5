"""Logique de l'import d'une musique, sans affichage.

Enchaine : verification du fichier, calcul du hash, recherche d'un niveau
deja genere en base, generation en arriere-plan (LevelJob), puis
enregistrement en base (pipeline.store_level).

Utilisation depuis un ecran :

    importation = SongImport(connection, chemin, difficulte)
    # a chaque frame :
    etat = importation.update()
    if etat == SongImport.PENDING:
        afficher(importation.message)          # "Generation du niveau en cours..."
    elif etat == SongImport.DONE:
        lancer_le_niveau(importation.level_id)
    else:  # SongImport.ERROR
        afficher(importation.message)          # message lisible par le joueur

update() doit etre appele depuis le thread principal (celui qui a ouvert la
connexion SQLite), car c'est lui qui ecrit en base.
"""

import sqlite3
from pathlib import Path

from config import COLUMNS, MAX_AUDIO_SIZE_BYTES, SONGS_DIR
from data import repo
from generation import pipeline
from utils.hashing import sha256_file
from utils.jobs import LevelJob

ACCEPTED_EXTENSIONS = {".wav"}  # le generateur n'accepte que le WAV

GENERIC_ERROR = "Impossible de lire ce fichier audio."


class SongImport:
    """Import d'un fichier audio pour une difficulte donnee."""

    PENDING = "en_cours"
    DONE = "termine"
    ERROR = "erreur"

    def __init__(self, connection, path, difficulty, job_factory=LevelJob):
        # job_factory permet aux tests de remplacer le vrai generateur.
        self.connection = connection
        self.path = Path(path)
        self.difficulty = difficulty
        self.state = self.PENDING
        self.message = ""
        self.level_id = None
        self.from_cache = False  # True si le niveau existait deja en base
        self.audio_hash = None
        self._job = None

        # 1. Verifier le fichier
        error = check_audio_file(self.path)
        if error:
            self._fail(error)
            return

        # 2. Calculer l'empreinte
        try:
            self.audio_hash = sha256_file(self.path)
        except OSError:
            self._fail(GENERIC_ERROR)
            return

        # 3. Niveau deja genere ? Alors pas besoin de regenerer.
        cached_id = pipeline.find_cached(connection, self.audio_hash, difficulty)
        if cached_id is not None:
            self.level_id = cached_id
            self.from_cache = True
            self.state = self.DONE
            self.message = "Niveau deja disponible."
            return

        # 4. Sinon, lancer la generation en arriere-plan
        self._job = job_factory(self.path, difficulty, self.audio_hash)
        self.message = "Generation du niveau en cours..."

    def update(self):
        """A appeler a chaque frame. Renvoie l'etat (PENDING, DONE ou ERROR)."""
        if self.state != self.PENDING or not self._job.done:
            return self.state

        # 5. La generation est finie : erreur ou niveau ?
        if self._job.error is not None:
            self._fail(friendly_message(self._job.error))
            return self.state

        # 6. Enregistrer (dans le thread principal)
        try:
            self.level_id = pipeline.store_level(self.connection, self.path, self._job.level)
        except (OSError, sqlite3.Error):
            self._fail("Impossible d'enregistrer le niveau.")
            return self.state

        self.state = self.DONE
        self.message = "Niveau genere."
        return self.state

    def _fail(self, message):
        self.state = self.ERROR
        self.message = message


def load_generated_level(connection, level_id):
    """Adapt a stored generated level to the format used by the Pygame game."""
    stored_level = repo.get_level(connection, level_id)
    if stored_level is None:
        raise ValueError("Le niveau genere est introuvable dans la base.")

    song = repo.get_song_by_hash(connection, stored_level["audio_hash"])
    if song is None:
        raise ValueError("La musique associee au niveau est introuvable.")

    audio_path = SONGS_DIR / song["filename"]
    if not audio_path.is_file():
        raise FileNotFoundError(f"Fichier audio introuvable : {audio_path}")

    return {
        "name": stored_level["title"],
        "audio_path": audio_path,
        "data": {
            "average_bpm": stored_level["bpm"] or 120.0,
            "duration_ms": stored_level["duration_ms"],
            "columns": COLUMNS,
            "notes": [
                {
                    "id": index,
                    "time_ms": note[0],
                    "column": note[1],
                    "duration_ms": note[2],
                }
                for index, note in enumerate(stored_level["notes"])
            ],
        },
    }


def check_audio_file(path):
    """Renvoie un message d'erreur lisible, ou None si le fichier est utilisable."""
    path = Path(path)
    if not path.is_file():
        return "Fichier introuvable."
    if path.suffix.lower() not in ACCEPTED_EXTENSIONS:
        return "Seuls les fichiers WAV sont acceptes."
    size = path.stat().st_size
    if size == 0:
        return "Le fichier est vide."
    if size > MAX_AUDIO_SIZE_BYTES:
        return f"Fichier trop gros (maximum {MAX_AUDIO_SIZE_BYTES // (1024 * 1024)} Mo)."
    return None


def friendly_message(error):
    """Transforme une erreur de generation en phrase pour le joueur.

    Le pipeline leve des ValueError dont le message est deja fait pour etre
    affiche. Les autres erreurs (librosa, fichier abime...) sont techniques :
    on les remplace par un message general.
    """
    if isinstance(error, ValueError) and str(error):
        return str(error)
    return GENERIC_ERROR
