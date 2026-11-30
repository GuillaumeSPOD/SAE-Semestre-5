"""Tests de utils/hashing.py (fonction sha256_file).

Lancement : python -m unittest tests.test_hashing  (depuis la racine du projet)
"""

import hashlib
import tempfile
import unittest
from pathlib import Path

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

    def test_hash_is_correct(self) -> None:
        result = hashing.sha256_file(self.write("a.wav"))
        self.assertEqual(result, EXPECTED)
        self.assertEqual(len(result), 64)

    def test_big_file_read_by_blocks(self) -> None:
        # Plus gros qu'un bloc de lecture (1 Mo) pour tester la boucle.
        content = b"x" * (3 * 1024 * 1024 + 123)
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


if __name__ == "__main__":
    unittest.main()
