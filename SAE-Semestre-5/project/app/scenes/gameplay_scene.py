import pygame

from app import audio
from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT, TEXT, TEXT_DIM, VALID, INVALID, PERFECT
from gameplay import track
from gameplay.scoring import Score
from gameplay.visualizer import AudioVisualizer
from utils.mathutil import clamp

FPS = 60
NOTE_TRAVEL_BEATS = 4.0
PERFECT_WINDOW_MS = 1000.0 / FPS
HIT_WINDOW_MS = 120.0
PERFECT_VISIBLE_MS = 200
AUDIO_MISTAKE_MS = 100
END_LEVEL_DELAY = 3.0
RESET_HOLD_TIME = 2.0


def prepare_notes(data):
    prepared = []
    for raw in data["notes"]:
        prepared.append({
            "id": raw.get("id", len(prepared)),
            "lane": int(raw.get("column", 0)),
            "time_ms": float(raw.get("time_ms", 0)),
            "duration_ms": float(raw.get("duration_ms", 0)),
            "judged": False,
            "missed": False,
            "perfect": False,
            "perfect_until": 0,
        })
    prepared.sort(key=lambda note: note["time_ms"])
    return prepared


def calculate_level_duration(data):
    try:
        duration = float(data["duration_ms"])
        if duration > 0:
            return duration
    except (KeyError, TypeError, ValueError):
        pass
    end_max = 0.0
    for note in data["notes"]:
        end = float(note.get("time_ms", 0)) + float(note.get("duration_ms", 0))
        end_max = max(end_max, end)
    return end_max


class GameplayScene(Scene):
    pos = None

    def __init__(self, manager):
        super().__init__(manager)
        self.level = None
        self.notes = []
        self.score = Score()
        self.visualizer = AudioVisualizer()
        self.average_bpm = 120.0
        self.note_travel_ms = 2000.0
        self.level_duration_ms = 0.0
        self.game_start_ticks = 0
        self.music_started = False
        self.level_finished = False
        self.level_end_wait_start = None
        self.judgement_text = ""
        self.judgement_until = 0
        self.audio_mistake_until = 0
        self.reset_hold_start = None
        self.reset_hold_progress = 0.0

    # ---- demarrage ----

    def prepare_visualizer(self, audio_path):
        self.visualizer.prepare(audio_path)

    def start(self, level, start_delay_ms=0, scheduled_start_ticks=None,
              prepare_visualizer=True):
        audio.stop()
        self.level = level
        data = level["data"]
        self.average_bpm = float(data["average_bpm"])
        beat_ms = 60.0 / self.average_bpm * 1000.0
        self.note_travel_ms = beat_ms * NOTE_TRAVEL_BEATS
        self.notes = prepare_notes(data)
        self.level_duration_ms = calculate_level_duration(data)
        self.score.reset()
        self.judgement_text = ""
        self.judgement_until = 0
        self.audio_mistake_until = 0
        self.level_finished = False
        self.level_end_wait_start = None
        self.reset_hold_start = None
        self.reset_hold_progress = 0.0
        self.music_started = False
        self.manager.mp.finish_sent = False

        if prepare_visualizer and self.visualizer.path != level.get("audio_path"):
            self.visualizer.prepare(level.get("audio_path"))
        else:
            self.visualizer.bars = [0.0] * len(self.visualizer.bars)

        if scheduled_start_ticks is not None:
            self.game_start_ticks = scheduled_start_ticks
        else:
            self.game_start_ticks = (
                pygame.time.get_ticks() + int(self.note_travel_ms) + int(start_delay_ms)
            )

    def restart(self):
        self.start(self.level)

    def on_exit(self):
        audio.stop()

    def song_time(self):
        return pygame.time.get_ticks() - self.game_start_ticks

    # ---- jugement ----

    def show_judgement(self, text, duration_ms=350):
        self.judgement_text = text
        self.judgement_until = pygame.time.get_ticks() + duration_ms

    def trigger_audio_mistake(self):
        if not self.music_started:
            return
        if self.level is None or self.level.get("audio_path") is None:
            return
        self.audio_mistake_until = pygame.time.get_ticks() + AUDIO_MISTAKE_MS
        audio.set_volume(self.state.music_volume * 0.18)

    def update_audio_mistake(self):
        if self.audio_mistake_until and pygame.time.get_ticks() >= self.audio_mistake_until:
            audio.set_volume(self.state.music_volume)
            self.audio_mistake_until = 0

    def register_miss(self, note=None, text="MISS"):
        if note is not None:
            if note["judged"]:
                return
            note["judged"] = True
            note["missed"] = True
            self.score.miss += 1
        self.score.combo = 0
        self.trigger_audio_mistake()
        self.show_judgement(text)

    def handle_lane_press(self, lane):
        score = self.score
        current = self.song_time()
        candidates = [n for n in self.notes if n["lane"] == lane and not n["judged"]]
        if not candidates:
            self.register_miss(None, "MISS")
            return

        note = min(candidates, key=lambda n: n["time_ms"])
        difference = current - note["time_ms"]
        if difference < -HIT_WINDOW_MS:
            self.register_miss(None, "TROP TOT")
            return
        if difference > HIT_WINDOW_MS:
            self.register_miss(note, "TROP TARD")
            return

        note["judged"] = True
        score.hits += 1
        score.combo += 1
        score.max_combo = max(score.max_combo, score.combo)

        if abs(difference) <= PERFECT_WINDOW_MS:
            score.perfect += 1
            note["perfect"] = True
            note["perfect_until"] = pygame.time.get_ticks() + PERFECT_VISIBLE_MS
            self.show_judgement("PERFECT!", PERFECT_VISIBLE_MS)
        else:
            self.show_judgement("HIT")

    def update_missed_notes(self):
        current = self.song_time()
        for note in self.notes:
            if not note["judged"] and current > note["time_ms"] + HIT_WINDOW_MS:
                self.register_miss(note, "MISS")

    # ---- reset maintenu ----

    def update_reset_hold(self):
        if not self.state.hold_to_reset:
            self.reset_hold_start = None
            self.reset_hold_progress = 0.0
            return False
        keys = pygame.key.get_pressed()
        if keys[self.state.reset_key_code()]:
            now = pygame.time.get_ticks()
            if self.reset_hold_start is None:
                self.reset_hold_start = now
            elapsed = (now - self.reset_hold_start) / 1000.0
            self.reset_hold_progress = clamp(elapsed / RESET_HOLD_TIME, 0.0, 1.0)
            if elapsed >= RESET_HOLD_TIME:
                self.restart()
                return True
        else:
            self.reset_hold_start = None
            self.reset_hold_progress = 0.0
        return False

    # ---- fin de niveau ----

    def update_level_end(self):
        if not self.level_finished:
            if self.song_time() >= self.level_duration_ms:
                self.level_finished = True
                self.level_end_wait_start = pygame.time.get_ticks()
                audio.stop()
        else:
            elapsed = (pygame.time.get_ticks() - self.level_end_wait_start) / 1000.0
            if elapsed >= END_LEVEL_DELAY:
                self.manager.go("results", "fade")

    # ---- boucle ----

    def handle_event(self, event):
        if event.type != pygame.KEYDOWN:
            return
        mp = self.manager.mp
        if event.key == pygame.K_ESCAPE:
            if mp.active:
                mp.leave(self.manager)
            else:
                audio.stop()
                self.manager.go("song_select", "fade")
            return
        if (not mp.active and not self.state.hold_to_reset
                and event.key == self.state.reset_key_code()):
            self.restart()
            return
        for lane in range(4):
            if event.key == self.state.lane_key_code(lane):
                self.handle_lane_press(lane)
                break

    def update(self, dt):
        if self.level is None:
            return
        mp = self.manager.mp

        if not self.music_started and self.song_time() >= 0:
            audio.play(self.level.get("audio_path"), self.state.music_volume)
            self.music_started = True

        self.update_audio_mistake()
        self.update_missed_notes()

        reset_happened = False
        if not mp.active:
            reset_happened = self.update_reset_hold()
        if not reset_happened:
            self.update_level_end()

        if mp.active and mp.session is not None:
            now = pygame.time.get_ticks()
            if self.song_time() >= 0 and now - mp.last_score_sent >= 500:
                mp.last_score_sent = now
                mp.session.send(
                    "send_score", self.score.value(),
                    self.score.accuracy(), self.score.max_combo,
                )

    # ---- rendu ----

    def draw(self, surface):
        if self.level is None:
            surface.fill((0, 0, 0))
            return
        track.draw_background(surface)
        if not self.level_finished:
            self.visualizer.draw(surface, self.song_time())
        track.draw_roads(surface, self.state.lane_keys, self.state.show_key_below_row)
        track.draw_depth_lines(surface)

        song_time = self.song_time()
        now = pygame.time.get_ticks()
        for note in self.notes:
            progress = 1.0 - (note["time_ms"] - song_time) / self.note_travel_ms
            track.draw_note(surface, note, progress, now)

        self.draw_hud(surface)
        if self.level_finished:
            theme.draw_text(surface, "Musique terminee...", 38, bold=True,
                            pos=(WIDTH // 2, HEIGHT // 2 - 15))

    def draw_hud(self, surface):
        score = self.score
        theme.draw_text(surface, f"Score : {score.value()}", 38, bold=True,
                        anchor="topleft", pos=(20, 15))
        theme.draw_text(surface, f"Combo x{score.combo}", 38, bold=True,
                        anchor="topright", pos=(WIDTH - 20, 15))

        song_time = self.song_time() / 1000.0
        info = (f"{max(0, song_time):.1f} / {self.level_duration_ms / 1000.0:.1f} sec"
                f"   |   {self.average_bpm:.2f} BPM"
                f"   |   Hits {score.hits}   Perfect {score.perfect}   Miss {score.miss}"
                f"   |   Combo max {score.max_combo}")
        theme.draw_text(surface, info, 18, TEXT_DIM, anchor="topleft", pos=(20, 66))

        if self.song_time() < 0:
            theme.draw_text(surface, f"Preparation... {abs(self.song_time()) / 1000:.1f}",
                            18, TEXT_DIM, pos=(WIDTH // 2, 112))

        if pygame.time.get_ticks() < self.judgement_until:
            text = self.judgement_text
            color = PERFECT if text == "PERFECT!" else (VALID if text == "HIT" else INVALID)
            theme.draw_text(surface, text, 38, color, bold=True,
                            pos=(WIDTH // 2, HEIGHT // 2 - 40))

        mp = self.manager.mp
        if mp.active:
            ordered = sorted(
                mp.players.values(),
                key=lambda p: (p.get("score") or {}).get("score", 0),
                reverse=True,
            )
            for i, player in enumerate(ordered[:5]):
                stats = player.get("score") or {}
                theme.draw_text(surface, f"{i + 1}. {player['name']} - {stats.get('score', 0)} pts",
                                18, TEXT, anchor="topright", pos=(WIDTH - 20, 108 + i * 25))
        else:
            self.draw_reset_indicator(surface)

    def draw_reset_indicator(self, surface):
        label = self.state.reset_key.upper()
        if not self.state.hold_to_reset:
            theme.draw_text(surface, f"{label} : recommencer", 18, TEXT_DIM,
                            anchor="bottomright", pos=(WIDTH - 20, HEIGHT - 15))
            return
        if self.reset_hold_progress <= 0:
            theme.draw_text(surface, f"Maintenir {label} 2 sec pour recommencer", 18,
                            TEXT_DIM, anchor="bottomright", pos=(WIDTH - 20, HEIGHT - 15))
            return
        width, height = 240, 18
        x, y = WIDTH - width - 20, HEIGHT - 50
        pygame.draw.rect(surface, (40, 40, 50), (x, y, width, height), border_radius=5)
        pygame.draw.rect(surface, PERFECT,
                         (x, y, int(width * self.reset_hold_progress), height), border_radius=5)
        theme.draw_text(surface, "Recommencer...", 18, TEXT, anchor="bottomleft", pos=(x, y - 5))
