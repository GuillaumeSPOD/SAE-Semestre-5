"""Tests de utils/hashing.py (sha256_file et find_song_file).

Lancement : python -m unittest tests.test_hashing  (depuis la racine du projet)
"""

import hashlib
import tempfile
import unittest
from pathlib import Path

from data import db, repo
from utils import hashing

CONTENT = b"faux fichier audio pour les tests" * 1000
EXPECTED = hashlib.sha256(CONTENT).hexdigest()


class HashingTest(unittest.TestCase):
    def setUp(self) -> None:
        # Dossier temporaire, supprime apres chaque test.
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, name: str, content: bytes = CONTENT) -> Path:
        path = self.folder / name
        path.write_bytes(content)
        return path

    # ------------------------------------------------------- sha256_file

    def test_hash_is_correct(self) -> None:
        result = hashing.sha256_file(self.write("a.wav"))
        self.assertEqual(result, EXPECTED)
        self.assertEqual(len(result), 64)

    def test_accepts_str_path(self) -> None:
        path = self.write("a.wav")
        self.assertEqual(hashing.sha256_file(str(path)), EXPECTED)

    def test_big_file_read_by_blocks(self) -> None:
        # Plus gros que plusieurs blocs de lecture pour tester la boucle.
        content = b"x" * (hashing.BLOCK_SIZE * 2 + 123)
        path = self.write("big.wav", content)
        self.assertEqual(hashing.sha256_file(path), hashlib.sha256(content).hexdigest())

    def test_same_content_same_hash(self) -> None:
        first = hashing.sha256_file(self.write("nom1.wav"))
        second = hashing.sha256_file(self.write("autre_nom.wav"))
        self.assertEqual(first, second)

    def test_different_content_different_hash(self) -> None:
        first = hashing.sha256_file(self.write("a.wav"))
        second = hashing.sha256_file(self.write("b.wav", CONTENT + b"!"))
        self.assertNotEqual(first, second)

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            hashing.sha256_file(self.folder / "absent.wav")

    # ---------------------------------------------------- find_song_file

    def test_find_by_conventional_name(self) -> None:
        path = self.write(f"{EXPECTED}.wav")
        self.assertEqual(hashing.find_song_file(EXPECTED, folder=self.folder), path)

    def test_find_by_scanning(self) -> None:
        self.write("autre.wav", b"autre contenu")
        path = self.write("renomme.wav")
        self.assertEqual(hashing.find_song_file(EXPECTED, folder=self.folder), path)

    def test_find_with_database_cache(self) -> None:
        path = self.write("enregistre.wav")
        connection = db.connect(":memory:")
        try:
            repo.add_song(connection, EXPECTED, "Test", "enregistre.wav", 1000)
            found = hashing.find_song_file(EXPECTED, connection, folder=self.folder)
            self.assertEqual(found, path)
        finally:
            connection.close()

    def test_not_found_returns_none(self) -> None:
        self.write("autre.wav", b"autre contenu")
        self.assertIsNone(hashing.find_song_file("f" * 64, folder=self.folder))
        self.assertIsNone(hashing.find_song_file(EXPECTED, folder=self.folder / "absent"))


if __name__ == "__main__":
    unittest.main()
