"""Logique de l'import d'une musique, sans affichage.

Enchaine : verification du fichier, calcul du hash, recherche d'un niveau
deja genere en base, generation en arriere-plan (LevelJob), puis
enregistrement en base (pipeline.store_level).

Utilisation depuis un ecran :

    importation = SongImport(connection, chemin, difficulte, title="Titre", artist="Artiste")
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
from utils.hashing import sha256_file
from utils.validation import normalize_level_columns
import traceback

ACCEPTED_EXTENSIONS = {".wav"}  # le generateur n'accepte que le WAV

GENERIC_ERROR = "Impossible de lire ce fichier audio."
MISSING_LIBS_ERROR = "Generation impossible : installez librosa (pip install librosa)."


def _load_generator():
    """Charge le generateur (pipeline et LevelJob) seulement quand on en a besoin.

    Le generateur depend de librosa, numpy et scipy. En le chargeant ici plutot
    qu'en haut du fichier, le reste du jeu (jouer un niveau deja genere)
    fonctionne meme si ces bibliotheques ne sont pas installees.
    """
    from generation import pipeline
    from utils.jobs import LevelJob

    return pipeline, LevelJob


class SongImport:
    """Import d'un fichier audio pour une difficulte donnee."""

    PENDING = "en_cours"
    DONE = "termine"
    ERROR = "erreur"

    def __init__(self, connection, path, difficulty, job_factory=None,
                 title=None, artist=None):
        # job_factory permet aux tests de remplacer le vrai generateur
        # (par defaut : LevelJob).
        # title / artist : saisis par le joueur (facultatifs). Sans titre,
        # la musique garde le nom du fichier.
        self.connection = connection
        self.title = clean_text(title)
        self.artist = clean_text(artist)
        self.path = Path(path)
        self.difficulty = difficulty
        self.state = self.PENDING
        self.message = ""
        self.level_id = None
        self.from_cache = False  # True si le niveau existait deja en base
        self.audio_hash = None
        self._job = None
        self._pipeline = None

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

        # 3. Charger le generateur maintenant (il a besoin de librosa)
        try:
            self._pipeline, level_job = _load_generator()
        except ImportError as error:
            print(f"[IMPORT] {error}")
            self._fail(MISSING_LIBS_ERROR)
            return
        if job_factory is None:
            job_factory = level_job

        # 4. Niveau deja genere ? Alors pas besoin de regenerer.
        cached_id = self._pipeline.find_cached(connection, self.audio_hash, difficulty)
        if cached_id is not None:
            self.level_id = cached_id
            self.from_cache = True
            self.state = self.DONE
            self.message = "Niveau deja disponible."
            self._save_song_info()
            return

        # 5. Sinon, lancer la generation en arriere-plan
        self._job = job_factory(self.path, difficulty, self.audio_hash)
        self.message = "Generation du niveau en cours..."

    def update(self):
        """A appeler a chaque frame. Renvoie l'etat (PENDING, DONE ou ERROR)."""
        if self.state != self.PENDING or not self._job.done:
            return self.state

        # 6. La generation est finie : erreur ou niveau ?
        if self._job.error is not None:
            self._fail(friendly_message(self._job.error))
            return self.state

        # 7. Enregistrer (dans le thread principal)
        try:
            self.level_id = self._pipeline.store_level(self.connection, self.path, self._job.level)
        except (OSError, sqlite3.Error):
            self._fail("Impossible d'enregistrer le niveau.")
            return self.state

        self._save_song_info()
        self.state = self.DONE
        self.message = "Niveau genere."
        return self.state

    def _save_song_info(self):
        """Enregistre le titre et l'artiste saisis par le joueur, s'il y en a."""
        if self.title is None and self.artist is None:
            return
        try:
            song = repo.get_song_by_hash(self.connection, self.audio_hash)
            if song is None:
                return
            repo.update_song_info(
                self.connection, self.audio_hash, self.title or song["title"], self.artist
            )
        except sqlite3.Error as error:
            # Le niveau est bien enregistre : seul le nom n'a pas pu etre change.
            print(f"[IMPORT] {error}")

    def _fail(self, message):
        self.state = self.ERROR
        self.message = message


def clean_text(text, limit=60):
    """Nettoie un texte saisi : espaces en trop enleves, None si vide."""
    if text is None:
        return None
    text = " ".join(str(text).split())[:limit]
    return text or None


def suggest_song_info(connection, path):
    """Titre et artiste a proposer dans l'ecran de generation, pour ce fichier.

    Si la musique est deja connue (meme empreinte), on reprend ce qui est en
    base. Sinon, on devine a partir du nom du fichier :
      'les_oiseaux_tombent_du_ciel.wav'  -> ('les oiseaux tombent du ciel', '')
      'Mylene_Farmer_-_Desenchantee.wav' -> ('Desenchantee', 'Mylene Farmer')
    """
    path = Path(path)
    try:
        song = repo.get_song_by_hash(connection, sha256_file(path))
    except (OSError, sqlite3.Error):
        song = None
    if song is not None:
        return song["title"], song["artist"] or ""
    name = path.stem.replace("_", " ")
    artist = ""
    if " - " in name:   # forme courante : "Artiste - Titre"
        artist, name = name.split(" - ", 1)
    return clean_text(name) or path.stem, clean_text(artist) or ""


def load_generated_level(connection, level_id):
    """Adapt a stored generated level to the format used by the Pygame game."""
    stored_level = repo.get_level(connection, level_id)
    if stored_level is None:
        raise ValueError("Le niveau genere est introuvable dans la base.")
    stored_level = normalize_level_columns(stored_level)

    song = repo.get_song_by_hash(connection, stored_level["audio_hash"])
    if song is None:
        raise ValueError("La musique associee au niveau est introuvable.")

    audio_path = SONGS_DIR / song["filename"]
    if not audio_path.is_file():
        raise FileNotFoundError(f"Fichier audio introuvable : {audio_path}")

    return {
        "level_id": level_id,
        "name": stored_level["title"],
        "artist": stored_level.get("artist"),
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
    traceback.print_exception(type(error), error, error.__traceback__)
    if isinstance(error, ValueError) and str(error):
        return str(error)
    details = str(error).strip()
    if details:
        return f"Erreur d'analyse audio ({type(error).__name__}) : {details}"
    return GENERIC_ERROR
