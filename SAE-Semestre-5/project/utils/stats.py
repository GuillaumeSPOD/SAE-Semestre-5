"""Mise en forme des statistiques pour l'affichage (sans pygame)."""

from datetime import date, datetime, timedelta


def visible_levels(summaries, generator_version):
    """Choisit les niveaux a montrer dans l'ecran des statistiques.

    On garde tous les niveaux deja joues (leurs scores comptent), et les
    niveaux jamais joues seulement s'ils viennent de la version actuelle du
    generateur : ce sont ceux que la liste des musiques propose de jouer.
    """
    return [
        level for level in summaries
        if level["games"] > 0 or level["generator_version"] == generator_version
    ]


def format_duration(total_ms):
    """3 725 000 ms -> '1 h 02 min' ; 95 000 ms -> '1 min 35 s'."""
    seconds = int(total_ms // 1000)
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes:02d} min"
    if minutes:
        return f"{minutes} min {seconds:02d} s"
    return f"{seconds} s"


def format_accuracy(accuracy):
    """0.773 -> '77 %' ; None -> '-'."""
    if accuracy is None:
        return "-"
    return f"{accuracy * 100:.0f} %"


def format_date(played_at):
    """'2026-12-09T15:02:11Z' (UTC, base) -> '09/12/2026 16:02' (heure locale)."""
    if not played_at:
        return "-"
    try:
        moment = datetime.fromisoformat(played_at.replace("Z", "+00:00"))
    except ValueError:
        return played_at
    return moment.astimezone().strftime("%d/%m/%Y %H:%M")


def group_by_song(levels):
    """Regroupe les niveaux par musique, dans l'ordre ou ils arrivent.

    Chaque musique contient : song_id, title, artist, levels (ses niveaux tries par
    difficulte), games (total des parties), best_score et best_accuracy
    (sur tous ses niveaux, None si aucune partie).
    """
    songs = []
    by_id = {}
    for level in levels:
        song = by_id.get(level["song_id"])
        if song is None:
            song = {"song_id": level["song_id"], "title": level["title"],
                    "artist": level.get("artist"), "levels": []}
            by_id[level["song_id"]] = song
            songs.append(song)
        song["levels"].append(level)

    for song in songs:
        song["levels"].sort(key=lambda level: level["difficulty"])
        played = [level for level in song["levels"] if level["games"] > 0]
        song["games"] = sum(level["games"] for level in played)
        song["best_score"] = max((level["best_score"] for level in played), default=None)
        song["best_accuracy"] = max((level["best_accuracy"] for level in played), default=None)
    return songs


# ---------------------------------------------------------------- calculs


def local_day(played_at):
    """'2026-12-09T23:30:00Z' (UTC) -> le jour local correspondant (objet date)."""
    moment = datetime.fromisoformat(played_at.replace("Z", "+00:00"))
    return moment.astimezone().date()


def streaks(played_ats, today=None):
    """Jours d'affilee ou le joueur a joue.

    Renvoie (serie_actuelle, meilleure_serie). La serie actuelle continue
    tant que le joueur a joue aujourd'hui ou hier (comme sur Duolingo).
    """
    days = sorted({local_day(played_at) for played_at in played_ats})
    if not days:
        return 0, 0
    best = run = 1
    for previous, day in zip(days, days[1:]):
        run = run + 1 if day - previous == timedelta(days=1) else 1
        best = max(best, run)
    today = today or date.today()
    last = days[-1]
    current = run if today - last <= timedelta(days=1) else 0
    return current, best


def record_flags(history):
    """Pour chaque partie (dans l'ordre), True si elle bat le record du niveau.

    La toute premiere partie d'un niveau ne compte pas comme un record battu.
    """
    best_by_level = {}
    flags = []
    for game in history:
        previous = best_by_level.get(game["level_id"])
        flags.append(previous is not None and game["score"] > previous)
        if previous is None or game["score"] > previous:
            best_by_level[game["level_id"]] = game["score"]
    return flags


def count_records(history):
    """Nombre de fois ou le joueur a battu son record sur un niveau."""
    return sum(record_flags(history))


def format_relative(played_at, today=None):
    """Date d'une partie en version courte : 'Aujourd'hui', 'Hier', 'Il y a 3 j'."""
    if not played_at:
        return "-"
    today = today or date.today()
    days = (today - local_day(played_at)).days
    if days <= 0:
        return "Aujourd'hui"
    if days == 1:
        return "Hier"
    return f"Il y a {days} j"


def song_label(title, artist):
    """Nom d'une musique sur une seule ligne : 'Artiste - Titre', ou juste le titre."""
    title = title or ""
    return f"{artist} - {title}" if artist else title
