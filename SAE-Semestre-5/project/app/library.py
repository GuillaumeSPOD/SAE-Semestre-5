def scan_songs(connection):
    """Retourne les musiques en base, chacune avec ses niveaux tries par difficulte."""
    from config import GENERATOR_VERSION, SONGS_DIR
    from data import repo

    songs = repo.list_songs(connection)
    for song in songs:
        song["audio_path"] = SONGS_DIR / song["filename"]
        newest_by_difficulty = {}
        for level in repo.list_levels(connection, song["id"]):
            previous = newest_by_difficulty.get(level["difficulty"])
            if previous is None or (
                level["generator_version"] == GENERATOR_VERSION
                or (
                    previous["generator_version"] != GENERATOR_VERSION
                    and level["generator_version"] > previous["generator_version"]
                )
            ):
                newest_by_difficulty[level["difficulty"]] = level
        song["levels"] = sorted(
            newest_by_difficulty.values(),
            key=lambda level: level["difficulty"],
        )
        song["audio_supported"] = (
            song["audio_path"].is_file()
            and song["audio_path"].suffix.lower() == ".wav"
        )
    return songs
