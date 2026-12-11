"""Tests de utils/importer.py.

Le vrai generateur est remplace par un faux (FakeJob) : les tests sont
rapides et ne dependent pas de librosa ni d'un vrai fichier de musique.

Trois groupes de tests :
- ImporterTest : la logique de l'import (SongImport) ;
- WithoutLibrosaTest : le jeu reste utilisable sans librosa ;
- GeneratedLevelImportTests : conversion d'un niveau pour le jeu pygame.

Lancement : python -m unittest tests.test_importer  (depuis la racine du projet)
"""

import importlib
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

# Ces tests n'utilisent jamais le vrai generateur. Si ses bibliotheques
# (numpy, librosa, scipy) ne sont pas installees, on met des modules vides
# a leur place pour pouvoir quand meme tester la logique de l'import.
for _name in ("numpy", "librosa", "generation.generator"):
    try:
        importlib.import_module(_name)
    except ImportError:
        sys.modules[_name] = types.ModuleType(_name)

from config import COLUMNS
from data import db, repo
from generation import pipeline
from utils import importer
from utils.hashing import sha256_file
from utils.importer import SongImport, load_generated_level

PROJECT_DIR = Path(__file__).resolve().parent.parent

AUDIO = b"RIFF faux contenu wav pour les tests" * 100


class FakeJob:
    """Remplace LevelJob : on decide nous-memes quand il a fini."""

    created = []

    def __init__(self, path, difficulty, audio_hash):
        self.args = (path, difficulty, audio_hash)
        self.level = None
        self.error = None
        self.done = False
        FakeJob.created.append(self)

    def finish(self, level=None, error=None):
        self.level = level
        self.error = error
        self.done = True


def make_level(audio_hash, difficulty=3):
    return {
        "version": 1,
        "generator_version": pipeline.GENERATOR_VERSION,
        "audio_hash": audio_hash,
        "title": "musique",
        "duration_ms": 15000,
        "preview_ms": 0,
        "bpm": 120.0,
        "difficulty": difficulty,
        "notes": [[100, 0, 400], [600, 1, 0]],
    }


class ImporterTest(unittest.TestCase):
    def setUp(self) -> None:
        FakeJob.created = []
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name)
        self.songs = folder / "songs"
        # store_level copie l'audio dans un dossier temporaire, pas dans le vrai songs/.
        patcher = mock.patch.object(pipeline, "SONGS_DIR", self.songs)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.wav = folder / "musique.wav"
        self.wav.write_bytes(AUDIO)
        self.hash = sha256_file(self.wav)
        self.conn = db.connect(":memory:")

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def start(self, path=None, difficulty=3):
        return SongImport(self.conn, path or self.wav, difficulty, job_factory=FakeJob)

    # ------------------------------------------------------ cas normal

    def test_full_import(self) -> None:
        imp = self.start()
        self.assertEqual(imp.state, SongImport.PENDING)
        self.assertEqual(len(FakeJob.created), 1)
        self.assertEqual(FakeJob.created[0].args, (self.wav, 3, self.hash))

        # Tant que la generation n'est pas finie, on reste en cours.
        self.assertEqual(imp.update(), SongImport.PENDING)

        FakeJob.created[0].finish(level=make_level(self.hash))
        self.assertEqual(imp.update(), SongImport.DONE)
        self.assertIsNotNone(imp.level_id)
        self.assertFalse(imp.from_cache)

        # Le niveau est en base et l'audio a ete copie sous le nom <hash>.wav
        self.assertEqual(repo.get_level(self.conn, imp.level_id)["audio_hash"], self.hash)
        self.assertTrue((self.songs / f"{self.hash}.wav").is_file())

    def test_update_after_done_does_not_store_twice(self) -> None:
        imp = self.start()
        FakeJob.created[0].finish(level=make_level(self.hash))
        imp.update()
        with mock.patch.object(pipeline, "store_level") as store:
            self.assertEqual(imp.update(), SongImport.DONE)
            store.assert_not_called()

    def test_already_generated_level_is_reused(self) -> None:
        first = self.start()
        FakeJob.created[0].finish(level=make_level(self.hash))
        first.update()

        second = self.start()
        self.assertEqual(second.state, SongImport.DONE)
        self.assertTrue(second.from_cache)
        self.assertEqual(second.level_id, first.level_id)
        self.assertEqual(len(FakeJob.created), 1)  # pas de nouvelle generation

    def test_other_difficulty_is_generated(self) -> None:
        first = self.start(difficulty=3)
        FakeJob.created[0].finish(level=make_level(self.hash, 3))
        first.update()
        second = self.start(difficulty=5)
        self.assertEqual(second.state, SongImport.PENDING)
        self.assertEqual(len(FakeJob.created), 2)

    # ---------------------------------------------- fichiers refuses

    def test_missing_file(self) -> None:
        imp = self.start(path=self.wav.with_name("absent.wav"))
        self.assertEqual(imp.state, SongImport.ERROR)
        self.assertEqual(imp.message, "Fichier introuvable.")
        self.assertEqual(FakeJob.created, [])

    def test_not_a_wav(self) -> None:
        mp3 = self.wav.with_suffix(".mp3")
        mp3.write_bytes(AUDIO)
        imp = self.start(path=mp3)
        self.assertEqual(imp.state, SongImport.ERROR)
        self.assertIn("WAV", imp.message)
        self.assertEqual(FakeJob.created, [])

    def test_empty_file(self) -> None:
        self.wav.write_bytes(b"")
        imp = self.start()
        self.assertEqual(imp.state, SongImport.ERROR)
        self.assertEqual(imp.message, "Le fichier est vide.")

    def test_file_too_big(self) -> None:
        with mock.patch.object(importer, "MAX_AUDIO_SIZE_BYTES", 10):
            imp = self.start()
        self.assertEqual(imp.state, SongImport.ERROR)
        self.assertIn("trop gros", imp.message)

    # ---------------------------------------- erreurs de generation

    def test_generation_error_with_clear_message(self) -> None:
        imp = self.start()
        FakeJob.created[0].finish(error=ValueError("Aucune note generee."))
        self.assertEqual(imp.update(), SongImport.ERROR)
        self.assertEqual(imp.message, "Aucune note generee.")
        self.assertEqual(repo.list_songs(self.conn), [])

    def test_technical_error_gets_generic_message(self) -> None:
        imp = self.start()
        FakeJob.created[0].finish(error=RuntimeError("libsndfile: format not recognised"))
        self.assertEqual(imp.update(), SongImport.ERROR)
        self.assertIn("RuntimeError", imp.message)
        self.assertIn("libsndfile: format not recognised", imp.message)

    def test_storage_error(self) -> None:
        imp = self.start()
        FakeJob.created[0].finish(level=make_level(self.hash))
        with mock.patch.object(pipeline, "store_level", side_effect=OSError("disque plein")):
            self.assertEqual(imp.update(), SongImport.ERROR)
        self.assertEqual(imp.message, "Impossible d'enregistrer le niveau.")


class WithoutLibrosaTest(unittest.TestCase):
    """Sans librosa, on ne peut pas generer, mais on peut jouer."""

    def test_importer_module_does_not_load_the_generator(self) -> None:
        # Nouveau Python, librosa bloque : importer utils.importer doit marcher.
        code = (
            "import sys; sys.modules['librosa'] = None; "
            "import utils.importer; "
            "print('generation.pipeline' in sys.modules)"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=PROJECT_DIR,
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "False")

    def test_song_import_shows_clear_message(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            wav = Path(folder) / "musique.wav"
            wav.write_bytes(AUDIO)
            conn = db.connect(":memory:")
            self.addCleanup(conn.close)
            # On simule un generateur impossible a charger (librosa absent).
            missing = ImportError("No module named 'librosa'")
            with mock.patch.object(importer, "_load_generator", side_effect=missing):
                imp = SongImport(conn, wav, 3)
        self.assertEqual(imp.state, SongImport.ERROR)
        self.assertEqual(imp.message, importer.MISSING_LIBS_ERROR)
        self.assertIn("librosa", imp.message)


class GeneratedLevelImportTests(unittest.TestCase):
    def test_load_generated_level_adapts_notes_for_pygame(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            audio_directory = root / "songs"
            audio_directory.mkdir()
            audio_path = audio_directory / "track.wav"
            audio_path.write_bytes(b"test audio")

            connection = db.connect(":memory:")
            self.addCleanup(connection.close)
            audio_hash = "a" * 64
            song_id = repo.add_song(
                connection,
                audio_hash,
                "Test track",
                audio_path.name,
                1000,
            )
            level_id = repo.add_level(connection, song_id, {
                "version": 1,
                "generator_version": 1,
                "difficulty": 40,
                "notes": [[100, 2, 250], [500, 4, 0]],
            })

            with patch("utils.importer.SONGS_DIR", audio_directory):
                level = load_generated_level(connection, level_id)

            self.assertEqual(level["name"], "Test track")
            self.assertEqual(level["audio_path"], audio_path)
            self.assertEqual(level["data"]["average_bpm"], 120.0)
            self.assertEqual(level["data"]["columns"], 4)
            self.assertEqual(level["data"]["notes"], [
                {"id": 0, "time_ms": 100, "column": 2, "duration_ms": 250},
                {"id": 1, "time_ms": 500, "column": 3, "duration_ms": 0},
            ])


class SongInfoTest(unittest.TestCase):
    """Titre et artiste saisis dans l'ecran de generation."""

    def setUp(self) -> None:
        FakeJob.created = []
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name)
        patcher = mock.patch.object(pipeline, "SONGS_DIR", folder / "songs")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.wav = folder / "Mon_Artiste_-_Ma_Musique.wav"
        self.wav.write_bytes(AUDIO)
        self.hash = sha256_file(self.wav)
        self.conn = db.connect(":memory:")

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def generate(self, difficulty=3, **info):
        imp = SongImport(self.conn, self.wav, difficulty, job_factory=FakeJob, **info)
        if imp.state == SongImport.PENDING:
            level = make_level(self.hash, difficulty)
            level["title"] = self.wav.stem   # le generateur met le nom du fichier
            FakeJob.created[-1].finish(level=level)
            imp.update()
        self.assertEqual(imp.state, SongImport.DONE)
        return repo.get_song_by_hash(self.conn, self.hash)

    def test_typed_title_and_artist_are_saved(self) -> None:
        song = self.generate(title="  Ma   Musique ", artist="Mon Artiste")
        self.assertEqual((song["title"], song["artist"]), ("Ma Musique", "Mon Artiste"))

    def test_without_title_the_file_name_is_kept(self) -> None:
        song = self.generate(title="", artist="")
        self.assertEqual(song["title"], self.wav.stem)
        self.assertIsNone(song["artist"])

    def test_info_can_be_changed_when_level_already_exists(self) -> None:
        self.generate(title="Premier nom")
        song = self.generate(title="Nouveau nom", artist="Quelqu'un")  # niveau deja en base
        self.assertEqual(len(FakeJob.created), 1)                      # pas regenere
        self.assertEqual((song["title"], song["artist"]), ("Nouveau nom", "Quelqu'un"))

    def test_suggestion_from_file_name(self) -> None:
        self.assertEqual(importer.suggest_song_info(self.conn, self.wav),
                         ("Ma Musique", "Mon Artiste"))
        other = self.wav.with_name("les_oiseaux_tombent_du_ciel.wav")
        other.write_bytes(b"autre contenu")
        self.assertEqual(importer.suggest_song_info(self.conn, other),
                         ("les oiseaux tombent du ciel", ""))

    def test_suggestion_reuses_what_is_saved(self) -> None:
        self.generate(title="Titre choisi", artist="Artiste choisi")
        self.assertEqual(importer.suggest_song_info(self.conn, self.wav),
                         ("Titre choisi", "Artiste choisi"))

    def test_clean_text(self) -> None:
        self.assertIsNone(importer.clean_text("   "))
        self.assertIsNone(importer.clean_text(None))
        self.assertEqual(importer.clean_text("  a   b "), "a b")
        self.assertEqual(len(importer.clean_text("x" * 100)), 60)


if __name__ == "__main__":
    unittest.main()
