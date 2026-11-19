# Serveur BeatForge sur VM1

VM1 lance le serveur TCP sans interface graphique. Le client graphique reste sur
VM2 ou sur le poste du joueur et se connecte à l'adresse réseau/VPN de VM1 sur
le port TCP 50000.

## Préparer une partie

Cette copie du projet ne contient pas encore de musique ni de niveau prêt à
jouer. Fournissez une piste audio que vous avez le droit d'utiliser. Le serveur
charge `server-data/level.json` et `server-data/track.wav` (ou un MP3/OGG).
Le générateur fourni crée un chart tap simple à partir d'une durée et d'un BPM
que vous connaissez ; il ne détecte pas automatiquement le rythme de la musique.

Sur VM1, placez l'audio dans `server-data/track.wav`, puis à la racine du dépôt :

```bash
mkdir -p server-data
python3 SAE-Semestre-5/project/tools/create_level.py \
  --audio server-data/track.wav \
  --title "Ma piste" \
  --duration-ms 120000 \
  --bpm 120 \
  --output server-data/level.json
```

La durée est en millisecondes. Le chart ajoute une note sur chaque temps et
alterne les pistes ; adaptez le BPM à votre morceau. Le fichier et le niveau
sont montés dans le conteneur par Compose. Dans `.env` à la racine :

```dotenv
GAME_LEVEL_FILE=/data/level.json
GAME_AUDIO_FILE=/data/track.wav
GAME_MIN_PLAYERS=2
GAME_MAX_PLAYERS=8
GAME_ROOM_NAME=BeatForge
GF_ADMIN_USER=admin
GF_ADMIN_PASSWORD=remplacer-par-un-secret-unique
```

## Démarrer

```bash
sudo docker compose config --quiet
sudo docker compose up -d --build
sudo docker compose ps
sudo docker compose logs -f app
```

La salle démarre automatiquement lorsque le nombre minimum de joueurs est prêt.
Cette première version héberge une seule salle à la fois ; elle ne fournit pas
encore de matchmaking public ni de salles multiples. Après une partie, tous les
clients doivent quitter la salle avant qu'une nouvelle partie démarre. Les
résultats/scores sont relayés par le serveur mais ne sont pas recalculés pour
empêcher la triche.

Prometheus collecte les métriques du serveur sur le réseau Docker uniquement :
joueurs connectés, partie active, mises à jour de score et parties terminées.
L'endpoint `:8000/metrics` n'est pas publié sur l'hôte.

## Réseau et client

Autorisez uniquement le trafic TCP 50000 depuis les clients de confiance/VPN vers
VM1. Dans le client graphique, saisissez l'adresse VPN de VM1 et le port `50000`.
Sur VM2, dans un environnement graphique, installez les dépendances Python et
lancez le client :

```bash
cd ~/projet-beatforge/SAE-Semestre-5/project
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

Dans l'écran de connexion, entrez l'adresse VPN de VM1, le port `50000` et un
pseudo ; rejoignez le lobby, puis sélectionnez « Prêt ». Les touches `D F J K L`
correspondent aux cinq pistes.
N'exposez pas PostgreSQL (le jeu utilise SQLite), Prometheus, Grafana ou Smokeping
à Internet. Gardez les interfaces de supervision sur le VPN ou un réseau
d'administration.

Ce serveur n'ajoute pas encore TLS, authentification des joueurs, reprise de
connexion, matchmaking ou règles Battle Royale. Ne le publiez pas sur Internet
ouvert avant d'avoir traité ces sujets.

Le client MVP juge les notes tap ; les notes maintenues ne sont pas encore
implémentées. Le matchmaking public et le Battle Royale restent des étapes
ultérieures.
