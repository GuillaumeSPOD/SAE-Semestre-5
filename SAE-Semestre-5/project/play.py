"""Pygame multiplayer client for a dedicated BeatForge server."""

import argparse
import asyncio
import os
import queue
import threading
import time
from typing import Any

import pygame

from config import TCP_PORT
from network.client import GameClient


WIDTH = 1100
HEIGHT = 720
LANE_KEYS = (pygame.K_d, pygame.K_f, pygame.K_j, pygame.K_k, pygame.K_l)
LANE_LABELS = ("D", "F", "J", "K", "L")
LANE_COLORS = (
    (80, 190, 255),
    (100, 230, 150),
    (255, 220, 90),
    (255, 140, 90),
    (210, 130, 255),
)
HIT_LINE_Y = 570
NOTE_SPEED = 0.32
HIT_WINDOW_MS = 150


class NetworkWorker:
    def __init__(self, host: str, port: int, name: str) -> None:
        self.host = host
        self.port = port
        self.name = name
        self.messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self.stop_requested = threading.Event()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.client: GameClient | None = None
        self.room_selection: queue.Queue[str | None] = queue.Queue()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_requested.set()
        self.room_selection.put(None)
        if self.loop is not None:
            self.loop.call_soon_threadsafe(lambda: None)
        if self.thread.is_alive():
            self.thread.join(timeout=3)

    def send(self, operation: str, *args: Any) -> None:
        if self.loop is None or self.client is None:
            raise ConnectionError("Le client reseau n'est pas connecte.")
        method = getattr(self.client, operation)
        future = asyncio.run_coroutine_threadsafe(method(*args), self.loop)

        def report_failure(completed: Any) -> None:
            try:
                completed.result()
            except Exception as error:
                self.messages.put({
                    "type": "NETWORK_ERROR",
                    "message": str(error),
                })

        future.add_done_callback(report_failure)

    def select_room(self, room_id: str) -> None:
        self.room_selection.put(room_id)

    def refresh_rooms(self) -> None:
        self.room_selection.put("__refresh__")

    def _run(self) -> None:
        asyncio.run(self._run_async())

    async def _run_async(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.client = GameClient()
        try:
            rooms = await GameClient.list_rooms(self.host, self.port)
            self.messages.put({"type": "ROOMS", "rooms": rooms})
            selected_room_id = None
            while selected_room_id is None:
                selection = await asyncio.to_thread(self.room_selection.get)
                if selection is None or self.stop_requested.is_set():
                    return
                if selection == "__refresh__":
                    rooms = await GameClient.list_rooms(self.host, self.port)
                    self.messages.put({"type": "ROOMS", "rooms": rooms})
                    continue
                selected_room_id = selection
            welcome = await self.client.connect(
                self.host, self.name, port=self.port,
                room_id=selected_room_id,
            )
            self.messages.put({
                "type": "CONNECTED",
                "welcome": welcome,
                "players": self.client.players,
                "level": self.client.level,
                "audio_path": str(self.client.audio_path),
            })
            while not self.stop_requested.is_set():
                try:
                    message = await asyncio.wait_for(
                        self.client.events.get(), timeout=0.1
                    )
                except asyncio.TimeoutError:
                    continue
                self.messages.put(message)
        except (OSError, ConnectionError, ValueError, asyncio.TimeoutError) as error:
            self.messages.put({"type": "NETWORK_ERROR", "message": str(error)})
        finally:
            await self.client.close()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="BeatForge multiplayer client")
    parser.add_argument(
        "--host",
        default=os.environ.get("GAME_SERVER_HOST", "127.0.0.1"),
        help="Adresse IP ou nom DNS du serveur",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("GAME_PORT", TCP_PORT)),
    )
    parser.add_argument(
        "--name",
        default=os.environ.get("PLAYER_NAME", "Joueur"),
        help="Pseudo visible dans la partie",
    )
    return parser.parse_args()


def _score_snapshot(
    score: int, hits: int, total: int, max_combo: int
) -> dict[str, int | float]:
    return {
        "score": score,
        "accuracy": hits / total if total else 1.0,
        "max_combo": max_combo,
    }


def run(
    host: str | None = None,
    port: int | None = None,
    name: str | None = None,
    *,
    manage_pygame: bool = True,
) -> None:
    if manage_pygame:
        args = _parse_args()
        host = host or args.host
        port = port or args.port
        name = name or args.name
        pygame.init()
    elif host is None or port is None or name is None:
        raise ValueError(
            "host, port et name sont requis quand Pygame est gere par l'appelant."
        )
    if host is None or port is None or name is None:
        raise ValueError("host, port et name doivent etre renseignes.")

    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("BeatForge - Multijoueur")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("arial", 22)
    small_font = pygame.font.SysFont("arial", 16)
    title_font = pygame.font.SysFont("arial", 38, bold=True)

    network = NetworkWorker(host, port, name)
    network.start()

    state = "selecting_room"
    status = f"Recherche des salons sur {host}:{port}..."
    rooms: list[dict[str, Any]] = []
    selected_room_index = 0
    level: dict[str, Any] | None = None
    audio_path: str | None = None
    players: dict[str, dict[str, Any]] = {}
    local_player_id: str | None = None
    notes: list[dict[str, Any]] = []
    start_at = 0.0
    score = 0
    hits = 0
    combo = 0
    max_combo = 0
    last_score_update = 0.0
    results: list[dict[str, Any]] = []
    running = True
    audio_error: str | None = None

    try:
        if pygame.mixer.get_init() is None:
            try:
                pygame.mixer.init()
            except pygame.error as error:
                audio_error = str(error)

        while running:
            now = time.monotonic()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif state == "select_room" and event.key in {
                        pygame.K_UP, pygame.K_w
                    } and rooms:
                        selected_room_index = (
                            selected_room_index - 1
                        ) % len(rooms)
                    elif state == "select_room" and event.key in {
                        pygame.K_DOWN, pygame.K_s
                    } and rooms:
                        selected_room_index = (
                            selected_room_index + 1
                        ) % len(rooms)
                    elif state == "select_room" and event.key == pygame.K_r:
                        network.refresh_rooms()
                        status = "Actualisation des salons..."
                    elif (
                        state == "select_room"
                        and event.key == pygame.K_RETURN
                        and rooms
                    ):
                        selected_room = rooms[selected_room_index]
                        network.select_room(selected_room["room_id"])
                        state = "joining_room"
                        status = f"Connexion au salon {selected_room['room_id']}..."
                    elif state == "lobby" and event.key == pygame.K_RETURN:
                        network.send("ready")
                        status = "Pret. En attente des autres joueurs..."
                    elif state == "playing" and start_at and now >= start_at:
                        if event.key in LANE_KEYS:
                            lane = LANE_KEYS.index(event.key)
                            elapsed_ms = (now - start_at) * 1000
                            candidates = [
                                note for note in notes
                                if not note["judged"] and note["column"] == lane
                            ]
                            if candidates:
                                note = min(
                                    candidates,
                                    key=lambda item: abs(
                                        item["time_ms"] - elapsed_ms
                                    ),
                                )
                                delta = abs(note["time_ms"] - elapsed_ms)
                                if delta <= HIT_WINDOW_MS:
                                    note["judged"] = True
                                    hits += 1
                                    combo += 1
                                    max_combo = max(max_combo, combo)
                                    score += (
                                        1000 if delta <= 50
                                        else 700 if delta <= 100
                                        else 300
                                    )

            while True:
                try:
                    message = network.messages.get_nowait()
                except queue.Empty:
                    break

                kind = message["type"]
                if kind == "ROOMS":
                    rooms = message["rooms"]
                    selected_room_index = min(
                        selected_room_index, max(0, len(rooms) - 1)
                    )
                    state = "select_room"
                    status = (
                        "Choisissez un salon avec Haut/Bas puis Entree."
                        if rooms else "Aucun salon disponible."
                    )
                elif kind == "CONNECTED":
                    level = message["level"]
                    audio_path = message["audio_path"]
                    local_player_id = message["welcome"]["player_id"]
                    players = {
                        player["player_id"]: player
                        for player in message["players"]
                    }
                    state = "lobby"
                    status = "Entree pour etre pret."
                elif kind == "PLAYERS":
                    players = {
                        player["player_id"]: player
                        for player in message["players"]
                    }
                elif kind == "START":
                    if level is None or audio_path is None:
                        status = "Le serveur a lance la partie sans niveau."
                        state = "error"
                        continue
                    notes = [
                        {
                            "time_ms": note[0],
                            "column": note[1],
                            "hold_ms": note[2],
                            "judged": False,
                        }
                        for note in level["notes"]
                    ]
                    start_at = time.monotonic() + float(message.get("start_in", 2.0))
                    state = "playing"
                    status = "La partie commence..."
                    if audio_error is None:
                        try:
                            pygame.mixer.music.load(audio_path)
                        except pygame.error as error:
                            audio_error = str(error)
                    if audio_error:
                        status = f"Audio indisponible : {audio_error}"
                elif kind in {"SCORE", "FINISH"}:
                    player_id = message.get("player_id")
                    if player_id:
                        player = players.setdefault(player_id, {
                            "player_id": player_id,
                            "name": message.get("name", "Joueur"),
                        })
                        player["score"] = {
                            key: message[key]
                            for key in ("score", "accuracy", "max_combo")
                            if key in message
                        }
                        player["finished"] = kind == "FINISH"
                elif kind == "RESULTS":
                    results = message["scores"]
                    state = "results"
                elif kind in {"NETWORK_ERROR", "DISCONNECTED"}:
                    status = message.get("message", "Connexion perdue.")
                    state = "error"

            now = time.monotonic()
            elapsed_ms = max(0.0, (now - start_at) * 1000) if start_at else 0.0
            if state == "playing" and start_at and now >= start_at:
                if (
                    audio_error is None
                    and not pygame.mixer.music.get_busy()
                    and elapsed_ms < level["duration_ms"]
                ):
                    pygame.mixer.music.play()
                for note in notes:
                    if (
                        not note["judged"]
                        and elapsed_ms > note["time_ms"] + HIT_WINDOW_MS
                    ):
                        note["judged"] = True
                        combo = 0

                total_notes = len(notes)
                snapshot = _score_snapshot(
                    score, hits, total_notes, max_combo
                )
                if now - last_score_update >= 0.5:
                    network.send(
                        "send_score",
                        score,
                        float(snapshot["accuracy"]),
                        max_combo,
                    )
                    last_score_update = now

                end_ms = max(
                    int(level["duration_ms"]),
                    max(
                        (note["time_ms"] + note["hold_ms"] for note in notes),
                        default=0,
                    ),
                )
                if elapsed_ms >= end_ms + HIT_WINDOW_MS:
                    network.send(
                        "finish",
                        score,
                        float(snapshot["accuracy"]),
                        max_combo,
                    )
                    state = "waiting_results"
                    status = "Partie terminee, classement en attente..."

            screen.fill((16, 19, 30))
            heading = title_font.render("BeatForge - Multijoueur", True, (245, 245, 255))
            screen.blit(heading, (32, 24))
            status_surface = font.render(status, True, (190, 200, 220))
            screen.blit(status_surface, (34, 82))

            if state == "select_room":
                screen.blit(
                    font.render("Salons disponibles", True, (255, 255, 255)),
                    (70, 165),
                )
                for index, room in enumerate(rooms):
                    players_in_room = ", ".join(room.get("players", [])) or "aucun joueur"
                    line = (
                        f"{room['room_id']} - "
                        f"{room['player_count']}/{room['max_players']} joueurs - "
                        f"{players_in_room}"
                    )
                    color = (
                        (255, 220, 90)
                        if index == selected_room_index
                        else (180, 220, 255)
                    )
                    screen.blit(
                        small_font.render(line, True, color),
                        (90, 215 + index * 36),
                    )
                screen.blit(
                    small_font.render(
                        "Haut/Bas choisir | Entree rejoindre | R actualiser | Echap annuler",
                        True,
                        (170, 175, 195),
                    ),
                    (70, 590),
                )

            elif state in {
                "lobby", "connecting", "selecting_room", "joining_room"
            }:
                screen.blit(
                    font.render("Joueurs connectes", True, (255, 255, 255)),
                    (70, 165),
                )
                for index, player in enumerate(players.values()):
                    ready = "pret" if player.get("ready") else "en attente"
                    line = font.render(
                        f"{player['name']} - {ready}", True, (180, 220, 255)
                    )
                    screen.blit(line, (90, 210 + index * 36))
                if state == "lobby":
                    screen.blit(
                        small_font.render(
                            "Appuie sur Entree lorsque tu es pret.",
                            True,
                            (170, 175, 195),
                        ),
                        (70, 590),
                    )

            elif state in {"playing", "waiting_results"} and level is not None:
                lane_left = 80
                lane_width = 560 / 5
                for lane in range(5):
                    x = lane_left + lane * lane_width
                    pygame.draw.rect(
                        screen, (32, 38, 55),
                        pygame.Rect(int(x), 145, int(lane_width - 3), 460),
                    )
                    pygame.draw.rect(
                        screen, LANE_COLORS[lane],
                        pygame.Rect(int(x), HIT_LINE_Y, int(lane_width - 3), 5),
                    )
                    label = font.render(LANE_LABELS[lane], True, LANE_COLORS[lane])
                    screen.blit(label, (int(x + lane_width / 2 - 8), 615))

                if state == "playing" and start_at and now < start_at:
                    countdown = max(1, int(start_at - now + 0.99))
                    countdown_surface = title_font.render(
                        str(countdown), True, (255, 255, 255)
                    )
                    screen.blit(countdown_surface, (340, 300))
                for note in notes:
                    if note["judged"]:
                        continue
                    y = HIT_LINE_Y - (
                        note["time_ms"] - elapsed_ms
                    ) * NOTE_SPEED
                    height = max(16, int(note["hold_ms"] * NOTE_SPEED))
                    if -height <= y <= HIT_LINE_Y + 20:
                        x = lane_left + note["column"] * lane_width + 12
                        pygame.draw.rect(
                            screen,
                            LANE_COLORS[note["column"]],
                            pygame.Rect(
                                int(x), int(y - height),
                                int(lane_width - 27), height,
                            ),
                            border_radius=6,
                        )

                own_player = players.get(local_player_id or "") or {}
                own_score = own_player.get("score") or {}
                score_value = own_score.get("score", score)
                score_line = font.render(
                    f"Score {score_value}  Precision {hits}/{len(notes)}"
                    f"  Combo {combo}  Max {max_combo}",
                    True,
                    (255, 255, 255),
                )
                screen.blit(score_line, (690, 165))
                screen.blit(
                    font.render("Classement en direct", True, (255, 255, 255)),
                    (690, 225),
                )
                live_players = sorted(
                    players.values(),
                    key=lambda player: (player.get("score") or {}).get(
                        "score", 0
                    ),
                    reverse=True,
                )
                for index, player in enumerate(live_players):
                    stats = player.get("score") or {}
                    line = small_font.render(
                        f"{index + 1}. {player['name']}  "
                        f"{stats.get('score', 0)} pts  "
                        f"{stats.get('accuracy', 0) * 100:.0f}%  "
                        f"combo {stats.get('max_combo', 0)}",
                        True,
                        (190, 200, 220),
                    )
                    screen.blit(line, (690, 265 + index * 28))

            elif state == "results":
                screen.blit(
                    title_font.render("Classement final", True, (255, 255, 255)),
                    (300, 150),
                )
                for index, result in enumerate(results):
                    line = font.render(
                        f"{index + 1}. {result['name']} - "
                        f"{result['score']} pts, "
                        f"{result['accuracy'] * 100:.1f}% precision, "
                        f"combo {result['max_combo']}",
                        True,
                        (230, 235, 250),
                    )
                    screen.blit(line, (250, 230 + index * 42))

            if state == "error":
                error_surface = font.render(status, True, (255, 110, 110))
                screen.blit(error_surface, (34, 150))
            pygame.display.flip()
            clock.tick(60)
    finally:
        network.stop()
        if pygame.mixer.get_init() is not None:
            pygame.mixer.music.stop()
            try:
                pygame.mixer.music.unload()
            except pygame.error:
                pass
        if manage_pygame:
            pygame.quit()


if __name__ == "__main__":
    run()
