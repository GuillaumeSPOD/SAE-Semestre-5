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


# ---------------------------------------------------------------- onglet Progression


def local_moment(played_at):
    """'2026-12-09T17:30:00Z' (UTC) -> date et heure locales (objet datetime)."""
    return datetime.fromisoformat(played_at.replace("Z", "+00:00")).astimezone()


def games_per_day(played_ats):
    """Nombre de parties par jour local : {date: nombre}."""
    counts = {}
    for played_at in played_ats:
        day = local_day(played_at)
        counts[day] = counts.get(day, 0) + 1
    return counts


def calendar_weeks(counts, weeks=12, today=None):
    """Grille du calendrier d'activite, semaine par semaine (lundi en haut).

    Renvoie une liste de `weeks` colonnes ; chaque colonne contient 7 cases
    (date, nombre de parties), ou None pour les jours pas encore arrives.
    La derniere colonne est la semaine en cours.
    """
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=weeks - 1)
    columns = []
    for week in range(weeks):
        column = []
        for weekday in range(7):
            day = first + timedelta(weeks=week, days=weekday)
            column.append(None if day > today else (day, counts.get(day, 0)))
        columns.append(column)
    return columns


def progression(history, sample=5):
    """Compare les premieres et les dernieres parties (precision et score moyens).

    Renvoie None s'il y a moins de 4 parties (pas assez pour comparer).
    Sinon : dict avec sample (nombre de parties de chaque cote), first_accuracy,
    last_accuracy, first_score, last_score.
    """
    if len(history) < 4:
        return None
    size = min(sample, len(history) // 2)
    first, last = history[:size], history[-size:]

    def average(games, key):
        return sum(game[key] for game in games) / len(games)

    return {
        "sample": size,
        "first_accuracy": average(first, "accuracy"),
        "last_accuracy": average(last, "accuracy"),
        "first_score": average(first, "score"),
        "last_score": average(last, "score"),
    }


# Moments de la journee (heure locale de debut, heure de fin)
MOMENTS = (
    ("le matin", 5, 12),
    ("l'apres-midi", 12, 18),
    ("le soir", 18, 23),
)


def favorite_moment(played_ats):
    """Moment de la journee ou le joueur joue le plus : ('le soir', 0.6), ou None."""
    counts = {}
    total = 0
    for played_at in played_ats:
        hour = local_moment(played_at).hour
        name = next((label for label, start, end in MOMENTS if start <= hour < end), "la nuit")
        counts[name] = counts.get(name, 0) + 1
        total += 1
    if not total:
        return None
    name = max(counts, key=counts.get)
    return name, counts[name] / total


def grade_counts(history):
    """Nombre de parties pour chaque rang : {'S': 2, 'A': 5, ...}."""
    from utils.scores import grade

    counts = {letter: 0 for letter in ("S", "A", "B", "C", "D")}
    for game in history:
        counts[grade(game["accuracy"])] += 1
    return counts


def perfect_rate(total_perfect, total_hits):
    """Part des notes touchees qui sont parfaites (entre 0 et 1), ou None."""
    if not total_hits:
        return None
    return total_perfect / total_hits
