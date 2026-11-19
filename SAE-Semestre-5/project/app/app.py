"""Pygame multiplayer client for connecting to the headless game server."""

import asyncio
import os
import queue
import threading

import pygame

from config import COLUMNS, TCP_PORT
from gameplay.judge import ScoreTracker
from network.client import GameClient


WINDOW_SIZE = (1000, 700)
LANE_KEYS = (pygame.K_d, pygame.K_f, pygame.K_j, pygame.K_k, pygame.K_l)
LANE_LABELS = ("D", "F", "J", "K", "L")
LANE_COLORS = (
    (89, 169, 255),
    (90, 218, 180),
    (255, 213, 91),
    (255, 145, 105),
    (196, 137, 255),
)


class App:
    def __init__(self) -> None:
        pygame.init()
        self.screen = pygame.display.set_mode(WINDOW_SIZE)
        pygame.display.set_caption("BeatForge - Multiplayer")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 30)
        self.small_font = pygame.font.Font(None, 23)
        self.title_font = pygame.font.Font(None, 56)
        self.stage = "connect"
        self.status = ""
        self.server_address = os.environ.get("BEATFORGE_SERVER", "127.0.0.1")
        self.player_name = os.environ.get("BEATFORGE_PLAYER", "Joueur")
        self.active_field = "server"
        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.network_thread: threading.Thread | None = None
        self.network_loop: asyncio.AbstractEventLoop | None = None
        self.network_client: GameClient | None = None
        self.network_shutdown = threading.Event()
        self.level: dict | None = None
        self.audio_path = None
        self.room_name = "BeatForge"
        self.players: list[dict] = []
        self.player_id: str | None = None
        self.local_ready = False
        self.scores: dict[str, dict] = {}
        self.tracker: ScoreTracker | None = None
        self.game_started_at = 0
        self.last_score_sent_at = 0
        self.last_judgement = ""
        self.finish_sent = False
        self.mixer_ready = False

    def run(self) -> None:
        running = True
        while running:
            self._process_network_messages()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    self._handle_click(event.pos)
                elif event.type == pygame.KEYDOWN:
                    if self.stage == "connect":
                        self._handle_connect_key(event)
                    elif event.key == pygame.K_ESCAPE:
                        self._leave_room()
                    elif self.stage == "playing":
                        self._handle_game_key(event.key)

            if self.stage == "playing":
                self._update_game()
            self._draw()
            pygame.display.flip()
            self.clock.tick(60)

        self._disconnect()
        pygame.quit()

    def _handle_connect_key(self, event: pygame.event.Event) -> None:
        if event.key == pygame.K_TAB:
            self.active_field = "name" if self.active_field == "server" else "server"
        elif event.key == pygame.K_RETURN:
            self._start_connection()
        elif event.key == pygame.K_BACKSPACE:
            if self.active_field == "server":
                self.server_address = self.server_address[:-1]
            else:
                self.player_name = self.player_name[:-1]
        elif event.unicode and event.unicode.isprintable():
            if self.active_field == "server" and len(self.server_address) < 253:
                self.server_address += event.unicode
            elif self.active_field == "name" and len(self.player_name) < 24:
                self.player_name += event.unicode

    def _handle_click(self, position: tuple[int, int]) -> None:
        if self.stage in {"connect", "disconnected"}:
            if pygame.Rect(300, 240, 400, 56).collidepoint(position):
                self.active_field = "server"
            elif pygame.Rect(300, 340, 400, 56).collidepoint(position):
                self.active_field = "name"
            elif pygame.Rect(390, 455, 220, 56).collidepoint(position):
                self._start_connection()
        elif self.stage == "lobby" and pygame.Rect(390, 570, 220, 56).collidepoint(position):
            self._mark_ready()
        elif self.stage == "results" and pygame.Rect(390, 600, 220, 56).collidepoint(position):
            self._leave_room()

    def _start_connection(self) -> None:
        if self.network_thread is not None and self.network_thread.is_alive():
            return
        address = self.server_address.strip()
        name = self.player_name.strip()
        if not address or not name:
            self.status = "Renseignez l'adresse du serveur et un pseudo."
            return
        self.status = f"Connexion a {address}:{TCP_PORT}..."
        self.network_shutdown.clear()

        def network_worker() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            client = GameClient()
            self.network_loop = loop
            self.network_client = client

            async def connect() -> None:
                welcome = await client.connect(address, name)
                self.messages.put(("connected", {
                    "welcome": welcome,
                    "level": client.level,
                    "audio_path": client.audio_path,
                }))

                async def forward_events() -> None:
                    while True:
                        message = await client.events.get()
                        self.messages.put(("event", message))

                asyncio.create_task(forward_events())

            try:
                loop.run_until_complete(connect())
                if not self.network_shutdown.is_set():
                    loop.run_forever()
            except (OSError, ConnectionError, ValueError, asyncio.TimeoutError) as error:
                self.messages.put(("error", str(error)))
            finally:
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.close()
                self.network_loop = None
                self.network_client = None

        self.network_thread = threading.Thread(target=network_worker, daemon=True)
        self.network_thread.start()

    def _process_network_messages(self) -> None:
        while True:
            try:
                kind, payload = self.messages.get_nowait()
            except queue.Empty:
                return

            if kind == "connected":
                connection = payload
                self.level = connection["level"]
                self.audio_path = connection["audio_path"]
                welcome = connection["welcome"]
                self.room_name = welcome.get("room_name", "BeatForge")
                self.player_id = welcome.get("player_id")
                self.local_ready = False
                self.players = welcome.get("players", [])
                self._refresh_scores(self.players)
                self.stage = "lobby"
                self.status = "Niveau recu. Attendez les autres joueurs puis soyez pret."
            elif kind == "event":
                self._handle_network_event(payload)
            elif kind == "ready":
                self.status = "Vous etes pret. La partie demarre quand le minimum de joueurs est pret."
            elif kind == "error":
                self.status = str(payload)
                self.stage = "disconnected"

    def _handle_network_event(self, message: dict) -> None:
        event_type = message.get("type")
        if event_type == "PLAYERS":
            self.players = message["players"]
            self._refresh_scores(self.players)
            self.local_ready = any(
                player["player_id"] == self.player_id and player.get("ready")
                for player in self.players
            )
        elif event_type in {"SCORE", "FINISH"}:
            player_id = message["player_id"]
            self.scores[player_id] = message
        elif event_type == "START":
            self._start_game()
        elif event_type == "RESULTS":
            self.scores = {score["player_id"]: score for score in message["scores"]}
            self.stage = "results"
            if self.mixer_ready:
                pygame.mixer.music.stop()
        elif event_type in {"DISCONNECTED", "NETWORK_ERROR"}:
            self.status = message.get("message", "Connexion au serveur interrompue.")
            self.stage = "disconnected"

    def _refresh_scores(self, players: list[dict]) -> None:
        for player in players:
            if player.get("score") is not None:
                self.scores[player["player_id"]] = {
                    **player["score"],
                    "player_id": player["player_id"],
                    "name": player["name"],
                }

    def _schedule(self, coroutine, result_kind: str | None = None):
        loop = self.network_loop
        if loop is None or not loop.is_running():
            coroutine.close()
            self.status = "La connexion au serveur n'est plus active."
            return None
        future = asyncio.run_coroutine_threadsafe(coroutine, loop)
        if result_kind is not None:
            def report_result(done_future) -> None:
                try:
                    done_future.result()
                except (OSError, ConnectionError, RuntimeError, ValueError) as error:
                    self.messages.put(("error", str(error)))
                else:
                    self.messages.put((result_kind, None))

            future.add_done_callback(report_result)
        return future

    def _mark_ready(self) -> None:
        if self.network_client is None or self.local_ready:
            return
        self._schedule(self.network_client.ready(), "ready")

    def _start_game(self) -> None:
        if self.level is None:
            self.status = "Le serveur n'a pas fourni de niveau."
            self.stage = "disconnected"
            return
        self.tracker = ScoreTracker(self.level["notes"])
        self.game_started_at = pygame.time.get_ticks()
        self.last_score_sent_at = self.game_started_at
        self.finish_sent = False
        self.stage = "playing"
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.load(str(self.audio_path))
            pygame.mixer.music.play()
            self.mixer_ready = True
            self.status = ""
        except pygame.error as error:
            self.mixer_ready = False
            self.status = f"Audio indisponible : {error}"

    def _handle_game_key(self, key: int) -> None:
        if self.tracker is None:
            return
        try:
            column = LANE_KEYS.index(key)
        except ValueError:
            return
        elapsed = pygame.time.get_ticks() - self.game_started_at
        self.last_judgement = self.tracker.hit(column, elapsed) or ""

    def _update_game(self) -> None:
        if self.tracker is None or self.level is None:
            return
        now = pygame.time.get_ticks()
        elapsed = now - self.game_started_at
        self.tracker.expire(elapsed)
        if now - self.last_score_sent_at >= 250:
            if self.network_client is not None:
                self._schedule(self.network_client.send_score(
                    self.tracker.score,
                    self.tracker.accuracy,
                    self.tracker.max_combo,
                ))
            self.last_score_sent_at = now

        if elapsed >= self.level["duration_ms"] + 500 and not self.finish_sent:
            self.tracker.expire(self.level["duration_ms"] + ScoreTracker.WINDOWS[-1] + 1)
            self.finish_sent = True
            self.stage = "waiting_results"
            if self.network_client is not None:
                self._schedule(self.network_client.finish(
                    self.tracker.score,
                    self.tracker.accuracy,
                    self.tracker.max_combo,
                ))

    def _leave_room(self) -> None:
        self._disconnect()
        self.players = []
        self.scores = {}
        self.player_id = None
        self.local_ready = False
        self.level = None
        self.tracker = None
        self.stage = "connect"
        self.status = "Deconnecte."

    def _disconnect(self) -> None:
        loop = self.network_loop
        client = self.network_client
        thread = self.network_thread
        if loop is not None and loop.is_running() and client is not None:
            future = asyncio.run_coroutine_threadsafe(client.close(), loop)
            try:
                future.result(timeout=3)
            except (OSError, ConnectionError, RuntimeError, asyncio.TimeoutError):
                pass
            loop.call_soon_threadsafe(loop.stop)
        self.network_shutdown.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3)
        self.network_thread = None
        if self.mixer_ready:
            pygame.mixer.music.stop()
            self.mixer_ready = False

    def _draw(self) -> None:
        self.screen.fill((16, 20, 32))
        if self.stage in {"connect", "disconnected"}:
            self._draw_connect()
        elif self.stage == "lobby":
            self._draw_lobby()
        elif self.stage == "playing":
            self._draw_game()
        elif self.stage == "waiting_results":
            self._draw_waiting_results()
        elif self.stage == "results":
            self._draw_results()

    def _draw_connect(self) -> None:
        self._draw_text("BEATFORGE", self.title_font, (89, 169, 255), 365, 110)
        self._draw_text("Multijoueur", self.font, (210, 218, 235), 420, 170)
        self._draw_text("Adresse du serveur", self.small_font, (180, 190, 210), 300, 215)
        self._draw_field(300, 240, 400, 56, self.server_address, self.active_field == "server")
        self._draw_text("Pseudo (24 caracteres maximum)", self.small_font, (180, 190, 210), 300, 315)
        self._draw_field(300, 340, 400, 56, self.player_name, self.active_field == "name")
        self._draw_button(390, 455, 220, 56, "Connexion")
        self._draw_text(f"Port du jeu : {TCP_PORT}", self.small_font, (150, 160, 180), 420, 535)
        self._draw_text(self.status, self.small_font, (255, 185, 125), 170, 620)

    def _draw_lobby(self) -> None:
        title = self.level["title"] if self.level else self.room_name
        self._draw_text(self.room_name, self.title_font, (89, 169, 255), 70, 45)
        self._draw_text(f"Niveau : {title}", self.font, (220, 225, 238), 72, 115)
        self._draw_text("Joueurs connectes", self.font, (255, 213, 91), 72, 185)
        self._draw_player_rows(72, 230, 850)
        self._draw_text(
            "Quand vous etes pret, le serveur lance la partie au nombre minimum de joueurs.",
            self.small_font,
            (165, 175, 195),
            72,
            520,
        )
        self._draw_button(390, 570, 220, 56, "Deja pret" if self.local_ready else "Pret")
        self._draw_text(self.status, self.small_font, (160, 220, 185), 72, 650)

    def _draw_game(self) -> None:
        if self.level is None or self.tracker is None:
            return
        self._draw_text(self.level["title"], self.font, (230, 235, 245), 35, 18)
        self._draw_text(
            f"Score {self.tracker.score}    Precision {self.tracker.accuracy * 100:.1f}%    "
            f"Combo {self.tracker.combo}    Max {self.tracker.max_combo}",
            self.small_font,
            (220, 225, 238),
            35,
            55,
        )
        lane_left = 170
        lane_width = 92
        target_y = 560
        elapsed = pygame.time.get_ticks() - self.game_started_at
        for lane in range(COLUMNS):
            rect = pygame.Rect(lane_left + lane * lane_width, 95, lane_width - 8, 505)
            pygame.draw.rect(self.screen, (28, 34, 50), rect, border_radius=8)
            pygame.draw.line(
                self.screen,
                LANE_COLORS[lane],
                (rect.x + 7, target_y),
                (rect.right - 7, target_y),
                4,
            )
            self._draw_text(
                LANE_LABELS[lane],
                self.font,
                LANE_COLORS[lane],
                rect.x + 28,
                target_y + 15,
            )

        speed = 0.32
        for index, note in enumerate(self.tracker.notes):
            if self.tracker.judged[index]:
                continue
            time_ms, column, _hold_ms = note
            y = target_y - (time_ms - elapsed) * speed
            if 90 <= y <= target_y + 10:
                x = lane_left + column * lane_width + 12
                pygame.draw.rect(
                    self.screen,
                    LANE_COLORS[column],
                    pygame.Rect(x, int(y), lane_width - 32, 18),
                    border_radius=8,
                )
        self._draw_text(self.last_judgement, self.title_font, (255, 213, 91), 405, 620)
        self._draw_compact_scores(690, 130)
        if self.status:
            self._draw_text(self.status, self.small_font, (255, 185, 125), 35, 675)

    def _draw_waiting_results(self) -> None:
        self._draw_text("Partie terminee", self.title_font, (89, 169, 255), 340, 100)
        if self.tracker:
            self._draw_text(
                f"Votre score : {self.tracker.score}    "
                f"Precision : {self.tracker.accuracy * 100:.1f}%    "
                f"Max combo : {self.tracker.max_combo}",
                self.font,
                (230, 235, 245),
                210,
                220,
            )
        self._draw_text("En attente du classement final...", self.font, (190, 200, 220), 330, 330)
        self._draw_compact_scores(300, 400)

    def _draw_results(self) -> None:
        self._draw_text("Classement final", self.title_font, (89, 169, 255), 330, 55)
        ranked = sorted(
            self.scores.values(),
            key=lambda score: (
                -int(score.get("score", 0)),
                -float(score.get("accuracy", 0)),
                -int(score.get("max_combo", 0)),
            ),
        )
        for index, score in enumerate(ranked[:10]):
            self._draw_text(
                f"{index + 1}. {score.get('name', 'Joueur')}  |  "
                f"{score.get('score', 0)} pts  |  "
                f"{float(score.get('accuracy', 0)) * 100:.1f}%  |  "
                f"combo {score.get('max_combo', 0)}",
                self.font,
                (230, 235, 245),
                180,
                145 + index * 42,
            )
        self._draw_button(390, 600, 220, 56, "Quitter la salle")

    def _draw_player_rows(self, x: int, y: int, width: int) -> None:
        for index, player in enumerate(self.players[:12]):
            state = "Pret" if player.get("ready") else "En attente"
            self._draw_text(
                f"{player['name']}  -  {state}",
                self.font,
                (220, 225, 238),
                x,
                y + index * 38,
            )
        self._draw_text(
            f"{len(self.players)} joueur(s) dans la salle",
            self.small_font,
            (150, 160, 180),
            x + width - 260,
            y,
        )

    def _draw_compact_scores(self, x: int, y: int) -> None:
        self._draw_text("Scores en direct", self.font, (255, 213, 91), x, y)
        ranked = sorted(
            self.scores.values(),
            key=lambda score: (
                -int(score.get("score", 0)),
                -float(score.get("accuracy", 0)),
            ),
        )
        for index, score in enumerate(ranked[:8]):
            self._draw_text(
                f"{score.get('name', 'Joueur')}: {score.get('score', 0)} "
                f"({float(score.get('accuracy', 0)) * 100:.0f}%)",
                self.small_font,
                (215, 222, 238),
                x,
                y + 34 + index * 27,
            )

    def _draw_field(
        self, x: int, y: int, width: int, height: int, value: str, selected: bool
    ) -> None:
        color = (89, 169, 255) if selected else (65, 75, 96)
        pygame.draw.rect(self.screen, (28, 34, 50), (x, y, width, height), border_radius=8)
        pygame.draw.rect(self.screen, color, (x, y, width, height), 2, border_radius=8)
        self._draw_text(value, self.font, (240, 243, 250), x + 14, y + 15)

    def _draw_button(self, x: int, y: int, width: int, height: int, label: str) -> None:
        pygame.draw.rect(self.screen, (49, 108, 183), (x, y, width, height), border_radius=10)
        text = self.font.render(label, True, (255, 255, 255))
        self.screen.blit(text, text.get_rect(center=(x + width // 2, y + height // 2)))

    def _draw_text(
        self,
        value: str,
        font: pygame.font.Font,
        color: tuple[int, int, int],
        x: int,
        y: int,
    ) -> None:
        self.screen.blit(font.render(str(value), True, color), (x, y))