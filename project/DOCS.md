# Documentation des fichiers du projet

Jeu de rythme a 5 colonnes, niveaux generes depuis des fichiers audio. Solo et multijoueur LAN.

## Regles globales

- Identite d'une musique = hash SHA-256 du fichier audio. Jamais le nom ni le chemin.
- Un niveau = (audio_hash, difficulty, generator_version).
- Temps de notes en ms, relatifs au debut de l'audio.
- Format d'une note : `[time_ms, column, hold_ms]`, liste triee par `time_ms`. `hold_ms = 0` pour une note simple.
- Toute valeur configurable (ports, fenetres de jugement, colonnes) vit dans `config.py`.
- Un niveau est valide par `utils/validation.py` a l'import ET a la reception reseau.
- Pas de caracteres speciaux (accents, symboles) dans le code, commentaires compris.

## Format d'un niveau (JSON)

```json
{
  "version": 1,
  "generator_version": 1,
  "audio_hash": "sha256...",
  "title": "...",
  "duration_ms": 215000,
  "preview_ms": 62000,
  "bpm": 128.0,
  "difficulty": 3,
  "notes": [[1250, 0, 0], [1500, 2, 400]]
}
```

## Racine

| Fichier | Contenu |
|---|---|
| `main.py` | Point d'entree. Initialise la BDD, cree `App`, lance la boucle. Aucune logique metier. |
| `config.py` | Constantes : `COLUMNS = 5`, `JUDGE_WINDOWS` (dict difficulte vers fenetres perfect/good/ok en ms), `TCP_PORT`, `UDP_PORT`, chemins (`SONGS_DIR`, `DB_PATH`), `FORMAT_VERSION`, `GENERATOR_VERSION`, `DEFAULT_SCROLL_SPEED`, taille de fenetre, FPS. |
| `requirements.txt` | Dependances avec versions epinglees (pygame, librosa, numpy, scipy, etc.). Les epingler garantit le determinisme du generateur entre machines. |
| `DOCS.md` | Ce document. |

## app/

| Fichier | Contenu |
|---|---|
| `app/app.py` | Classe `App` : fenetre pygame, boucle principale (events, update, draw), pile de scenes (`push`, `pop`, `switch`). Charge les parametres. Lit les evenements du `bridge` a chaque frame. |
| `app/scenes/base.py` | Classe `Scene` : methodes `handle_event(event)`, `update(dt)`, `draw(surface)`, `on_enter()`, `on_exit()`. Reference vers `App`. |
| `app/scenes/title.py` | Ecran titre : boutons Solo, Multijoueur, Importer une musique, Parametres, Quitter. |
| `app/scenes/song_select.py` | Liste des musiques groupees par titre, choix de difficulte, lecture de l'extrait a partir de `preview_ms`, meilleurs scores. Sert au solo et au choix du host (parametre de mode). |
| `app/scenes/import_song.py` | Choix d'un fichier mp3/wav, choix de la difficulte, lancement de la generation via `utils/jobs.py`, barre de progression, gestion d'erreurs (fichier illisible, trop court). |
| `app/scenes/settings.py` | Volume, touches des 5 colonnes, vitesse de defilement, calibration de latence audio (offset ms, avec test visuel). Sauvegarde dans un fichier de config ou la BDD. |
| `app/scenes/lobby_host.py` | Choix du niveau, affichage IP et port, liste des joueurs avec leur etat READY, bouton Lancer (actif si tous READY). |
| `app/scenes/lobby_join.py` | Liste des parties detectees (UDP), saisie manuelle de l'IP, pseudo, etat de connexion, message si le fichier audio est manquant. |
| `app/scenes/game.py` | Enveloppe la boucle de gameplay : charge audio et niveau, compte a rebours, en multi envoie `SCORE` periodiquement, affiche les scores des autres. Passe aux resultats a la fin. |
| `app/scenes/results.py` | Score, precision, combo max. Solo : sauvegarde du score en BDD. Multi : classement et bouton "sauvegarder le niveau". |
| `app/ui/widgets.py` | Widgets reutilisables : `Button`, `ListView` (scroll, selection), `TextInput`, `ProgressBar`, `Label`, `Slider`. |

## gameplay/ (code existant)

| Fichier | Contenu |
|---|---|
| `gameplay/engine.py` | Etat de la partie : notes actives, defilement, score, combo, fin de partie. Prend un niveau valide et une horloge. |
| `gameplay/judge.py` | Compare l'instant d'un appui a l'instant de la note, renvoie perfect/good/ok/miss selon `JUDGE_WINDOWS[difficulty]`. Gere les notes longues (appui, relachement). Aucune valeur en dur. |
| `gameplay/audio_clock.py` | `start()`, `now_ms()` : position audio courante plus offset de calibration. Interpole `mixer.music.get_pos()` avec `time.perf_counter()` pour lisser. Seule source de temps du gameplay. |

## generation/ (code existant)

| Fichier | Contenu |
|---|---|
| `generation/generator.py` | `generate(audio_path, difficulty, progress_cb=None)` renvoie un niveau au format ci-dessus. Deterministe. Calcule aussi `bpm` et `preview_ms`. Utilise `JUDGE_WINDOWS` pour respecter l'ecart minimum entre notes. |

## data/

| Fichier | Contenu |
|---|---|
| `data/schema.sql` | Tables : `songs(id, hash UNIQUE, title, filename, duration_ms, preview_ms, bpm)`, `levels(id, song_id, difficulty, generator_version, format_version, notes_json, UNIQUE(song_id, difficulty, generator_version))`, `scores(id, level_id, score, accuracy, max_combo, played_at, mode)`. Cles etrangeres. |
| `data/db.py` | `connect()` : ouvre `game.db`, active `PRAGMA foreign_keys = ON`, cree les tables si absentes, gere `PRAGMA user_version` et les migrations. |
| `data/repo.py` | Fonctions d'acces : `add_song`, `get_song_by_hash`, `list_songs`, `add_level`, `get_level`, `list_levels(song_id)`, `add_score`, `best_scores(level_id)`. Seul module qui ecrit du SQL. |

## network/

| Fichier | Contenu |
|---|---|
| `network/protocol.py` | Encodage/decodage TCP : 4 octets de taille puis JSON. Types : `HELLO`, `WELCOME`, `LEVEL`, `PLAYERS`, `READY`, `START`, `SCORE`, `FINISH`, `RESULTS`, `LEAVE`, `ERROR`. Limite de 8 Mio par message. |
| `network/discovery.py` | Cote host : repond aux broadcasts UDP avec nom de partie, IP, port. Cote client : envoie un broadcast, collecte les reponses pendant quelques secondes. |
| `network/host.py` | Serveur asyncio TCP : `GameHost(level).start()` partage le niveau complet, gere `READY` et `START`, relaie les scores instantanes, puis envoie le classement `RESULTS`. Les evenements sont disponibles via `host.events`. |
| `network/client.py` | Client asyncio : `GameClient().connect(ip, pseudo, port)` recoit et valide le niveau. `ready()`, `send_score(...)` et `finish(...)` envoient l'etat; les mises a jour sont lues dans `client.events`. |
| `network/bridge.py` | Pont entre le thread reseau (asyncio) et pygame : deux `queue.Queue` (evenements entrants, commandes sortantes). Lance et arrete le thread reseau. |

## utils/

| Fichier | Contenu |
|---|---|
| `utils/hashing.py` | `sha256_file(path)` par blocs. `find_song_file(hash)` : cherche dans `songs/` le fichier correspondant (cache en BDD). |
| `utils/jobs.py` | `Job` : execute une fonction longue dans un thread, expose progression (0 a 1), etat, resultat, erreur. Consulte par les scenes a chaque frame. |
| `utils/validation.py` | `validate_level(level)` : valide les metadonnees, hash, notes triees, bornes temporelles, colonnes et durees avant usage ou reception reseau. Leve une exception explicite. |

### Flux multijoueur LAN

L'hote ecoute en TCP sur `0.0.0.0:50000`. Les joueurs se connectent a l'adresse IP LAN de l'hote. Le client recoit le niveau complet (metadonnees et notes) puis doit verifier localement que le fichier audio correspondant a `audio_hash` est disponible avant d'appeler `ready()`. Le fichier audio lui-meme n'est pas transmis. Les deux machines doivent donc avoir le meme fichier audio importe.

Pendant la partie, le client envoie `send_score(score, accuracy, max_combo)` a chaque mise a jour souhaitee. L'hote relaie ces valeurs avec l'identite du joueur; le score final est transmis par `finish(...)`. L'hote peut egalement publier son propre score avec `update_host_score(...)` et `finish_host(...)`. Le classement arrive dans un evenement `RESULTS` quand tous les clients encore connectes ont fini.

## tests/

| Fichier | Contenu |
|---|---|
| `tests/test_validation.py` | Niveaux valides et invalides (colonne 5, notes non triees, chevauchement). |
| `tests/test_protocol.py` | Aller-retour encodage/decodage, messages tronques, messages trop gros. |
| `tests/test_generation_regression.py` | Genere un niveau depuis 2 ou 3 petits audios de test, compare le hash des notes a une valeur de reference. |

## Dossiers de donnees

| Element | Contenu |
|---|---|
| `songs/` | Fichiers audio copies a l'import, nommes par hash (`<hash>.mp3`). Ignore par git. |
| `game.db` | Base sqlite locale. Ignoree par git. |

## Repartition

1. Reseau : `network/`, `lobby_host.py`, `lobby_join.py`
2. UI : `app/app.py`, `app/ui/`, `title.py`, `settings.py`, `song_select.py`
3. Donnees : `data/`, `import_song.py`, `utils/`, `results.py`
4. Integration : `gameplay/`, `generation/`, `game.py`, calibration, `tests/`
