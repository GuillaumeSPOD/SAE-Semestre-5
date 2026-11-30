"""Identification des fichiers audio par leur hash SHA-256.

L'identite d'une musique est le hash de son fichier, jamais son nom
ni son chemin : deux joueurs qui ont le meme fichier obtiennent le meme
hash, meme si le fichier porte un nom different chez chacun.
"""

import hashlib
from pathlib import Path

# Taille des blocs lus (1 Mo) : on ne charge jamais tout le fichier en memoire.
BLOCK_SIZE = 1024 * 1024


def sha256_file(path):
    """Renvoie le hash SHA-256 du fichier (64 caracteres hexadecimaux).

    Le fichier est lu par blocs pour fonctionner meme avec de gros fichiers.
    Leve FileNotFoundError si le fichier n'existe pas.
    """
    digest = hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk := f.read(BLOCK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def songs_dir():
    """Dossier des musiques : SONGS_DIR de config.py, sinon songs/ a la racine."""
    try:
        import config
        return Path(config.SONGS_DIR)
    except (ImportError, AttributeError):
        return Path(__file__).resolve().parent.parent / "songs"


def find_song_file(hash, connection=None, folder=None):
    """Cherche dans songs/ le fichier audio qui a ce hash.

    Renvoie son chemin (Path), ou None s'il n'est pas present.

    Ordre de recherche, du plus rapide au plus lent :
    1. le nom de fichier enregistre en base, si connection est donne ;
    2. un fichier nomme <hash>.<extension> (nom donne par pipeline.store_level) ;
    3. en dernier recours, calcul du hash de chaque fichier du dossier.
    """
    folder = Path(folder) if folder is not None else songs_dir()
    if not folder.is_dir():
        return None

    # 1. Nom enregistre en base
    if connection is not None:
        from data import repo  # import local : hashing reste utilisable sans la base
        song = repo.get_song_by_hash(connection, hash)
        if song is not None:
            candidate = folder / song["filename"]
            if candidate.is_file():
                return candidate

    # 2. Nom conventionnel <hash>.wav, <hash>.mp3, ...
    for candidate in sorted(folder.glob(f"{hash}.*")):
        if candidate.is_file():
            return candidate

    # 3. Parcours complet (fichier ajoute a la main avec un autre nom)
    for candidate in sorted(folder.iterdir()):
        if candidate.is_file() and not candidate.name.startswith("."):
            if sha256_file(candidate) == hash:
                return candidate

    return None
