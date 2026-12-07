def scan_songs(connection):
    """Retourne les musiques en base, chacune avec ses niveaux tries par difficulte."""
    from config import SONGS_DIR
    from data import repo

    songs = repo.list_songs(connection)
    for song in songs:
        song["audio_path"] = SONGS_DIR / song["filename"]
        song["levels"] = sorted(
            repo.list_levels(connection, song["id"]),
            key=lambda level: level["difficulty"],
        )
        song["audio_supported"] = (
            song["audio_path"].is_file()
            and song["audio_path"].suffix.lower() == ".wav"
        )
    return songs
