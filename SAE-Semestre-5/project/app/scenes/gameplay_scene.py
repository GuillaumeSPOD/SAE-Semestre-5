import math

import pygame

from app import audio
from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT, TEXT, TEXT_DIM, VALID, INVALID, PERFECT
from gameplay import track
from gameplay.effects import GameEffects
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
LONG_MIN_MS = 200
RELEASE_WINDOW_MS = 150.0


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
            "long": float(raw.get("duration_ms", 0)) >= LONG_MIN_MS,
            "holding": False,
            "hold_failed": False,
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
        # --- etat purement visuel ---
        self.fx = GameEffects()
        self.judgement_start = 0
        self._frame = None
        self._text_cache = {}
        self._progress_strip = None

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
        self.fx.reset()
        self.judgement_start = 0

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
        self.judgement_start = pygame.time.get_ticks()
        self.judgement_until = self.judgement_start + duration_ms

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
            self.score.miss += 2 if note["long"] else 1
        self.score.combo = 0
        self.trigger_audio_mistake()
        self.show_judgement(text)
        self.fx.miss(note["lane"] if note is not None else None)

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
        note["holding"] = note["long"]
        score.hits += 1
        audio.play_sfx("hit")
        score.combo += 1
        score.max_combo = max(score.max_combo, score.combo)

        if abs(difference) <= PERFECT_WINDOW_MS:
            score.perfect += 1
            note["perfect"] = True
            note["perfect_until"] = pygame.time.get_ticks() + PERFECT_VISIBLE_MS
            self.show_judgement("PERFECT!", PERFECT_VISIBLE_MS)
            self.fx.hit(lane, True)
        else:
            self.show_judgement("HIT")
            self.fx.hit(lane, False)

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
                audio.play_sfx("finish")
        else:
            elapsed = (pygame.time.get_ticks() - self.level_end_wait_start) / 1000.0
            if elapsed >= END_LEVEL_DELAY:
                self.manager.go("results", "fade")

    # ---- boucle ----

    def handle_event(self, event):
        if event.type == pygame.KEYUP:
            for lane in range(4):
                if event.key == self.state.lane_key_code(lane):
                    self.handle_lane_release(lane)
            return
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
                self.fx.press(lane)
                self.handle_lane_press(lane)
                break

    def update(self, dt):
        if self.level is None:
            return
        mp = self.manager.mp
        self.fx.update(dt, self.score.combo, self.score.value())

        if not self.music_started and self.song_time() >= 0:
            audio.play(self.level.get("audio_path"), self.state.music_volume)
            self.music_started = True

        self.update_audio_mistake()
        self.update_missed_notes()
        self.update_holds()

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

    # ---- rendu (purement visuel) ----

    def _get_frame(self):
        if self._frame is None:
            frame = pygame.Surface((WIDTH, HEIGHT))
            try:
                frame = frame.convert()
            except pygame.error:
                pass
            self._frame = frame
        return self._frame

    def _held_lanes(self):
        try:
            keys = pygame.key.get_pressed()
            return [bool(keys[self.state.lane_key_code(lane)]) for lane in range(4)]
        except (IndexError, TypeError, ValueError):
            return [False] * 4

    def _beat_pulse(self, song_time):
        if song_time < 0 or self.average_bpm <= 0:
            return 0.0
        beat_ms = 60000.0 / self.average_bpm
        phase = (song_time % beat_ms) / beat_ms
        return (1.0 - phase) ** 3

    def draw(self, surface):
        if self.level is None:
            surface.fill((0, 0, 0))
            return
        frame = self._get_frame()
        song_time = self.song_time()
        now = pygame.time.get_ticks()
        beat_ms = 60000.0 / self.average_bpm if self.average_bpm > 0 else 500.0
        amplitude = 0.0 if self.level_finished else self.visualizer.amplitude(song_time)
        pulse = self._beat_pulse(song_time)
        scroll = (song_time, beat_ms, self.note_travel_ms)

        # Decor
        track.draw_background(frame, amplitude)
        if not self.level_finished:
            self.visualizer.draw(frame, song_time)
        track.draw_ground(frame, amplitude)
        track.draw_scroll_lines(frame, *scroll)

        # Piste + recepteurs
        track.draw_roads(frame, self.state.lane_keys, self.state.show_key_below_row,
                         self.fx.lane_glow, self._held_lanes(), pulse, scroll=scroll)
        self.fx.draw_lane_feedback(frame)
        for note in self.notes:
            track.draw_hold(frame, note, song_time, self.note_travel_ms)
        # Notes
        for note in self.notes:
            progress = 1.0 - (note["time_ms"] - song_time) / self.note_travel_ms
            track.draw_note(frame, note, progress, now)

        # Effets + textes animes au centre
        self.fx.draw_world(frame)
        self.draw_center_combo(frame)
        self.draw_judgement(frame, now)
        self.fx.draw_overlay(frame)

        offset = self.fx.shake_offset()
        if offset != (0, 0):
            surface.fill((0, 0, 0))
        surface.blit(frame, offset)

        self.draw_hud(surface)
        if song_time < 0:
            self.draw_countdown(surface, song_time)
        if self.level_finished:
            self.draw_level_end(surface, now)

    # ---- textes ----

    def _text(self, text, size, color, bold=True, glow=False):
        key = (text, size, color, bold, glow)
        cached = self._text_cache.get(key)
        if cached is None:
            if len(self._text_cache) > 400:
                self._text_cache.clear()
            image = theme.get_font(size, bold).render(text, True, color)
            halo = None
            if glow:
                pad = size // 2
                halo = pygame.Surface((image.get_width() + 2 * pad,
                                       image.get_height() + 2 * pad), pygame.SRCALPHA)
                halo.blit(image, (pad, pad))
                halo = theme.blur_surface(halo, 5)
            cached = (image, halo)
            self._text_cache[key] = cached
        return cached

    def _blit_scaled(self, surface, text, size, color, center, scale=1.0,
                     alpha=255, glow=False, anchor="center"):
        image, halo = self._text(text, size, color, glow=glow)
        if halo is not None:
            if scale != 1.0:
                halo = pygame.transform.smoothscale(
                    halo, (max(1, int(halo.get_width() * scale)),
                           max(1, int(halo.get_height() * scale))))
            halo.set_alpha(int(alpha * 0.9))
            surface.blit(halo, halo.get_rect(center=center))
        if scale != 1.0:
            image = pygame.transform.smoothscale(
                image, (max(1, int(image.get_width() * scale)),
                        max(1, int(image.get_height() * scale))))
        if alpha < 255:
            image = image.copy()
            image.set_alpha(int(alpha))
        rect = image.get_rect(**{anchor: center})
        surface.blit(image, rect)
        return rect

    def draw_judgement(self, surface, now):
        if now >= self.judgement_until:
            return
        text = self.judgement_text
        color = PERFECT if text == "PERFECT!" else (VALID if text == "HIT" else INVALID)
        duration = max(1, self.judgement_until - self.judgement_start)
        elapsed = now - self.judgement_start
        k = clamp(elapsed / duration, 0.0, 1.0)
        pop = 1.0 - clamp(elapsed / 120.0, 0.0, 1.0)
        scale = 1.0 + 0.55 * pop ** 3
        alpha = 255 if k < 0.6 else 255 * (1.0 - (k - 0.6) / 0.4)
        y = HEIGHT // 2 - 40 - 16 * (1.0 - (1.0 - k) ** 3)
        size = 50 if text == "PERFECT!" else 42
        self._blit_scaled(surface, text, size, color, (WIDTH // 2, int(y)),
                          scale, alpha, glow=True)

    def draw_center_combo(self, surface):
        combo = self.score.combo
        if combo < 5:
            return
        pop = self.fx.combo_pop
        milestone = self.fx.milestone
        scale = 1.0 + 0.22 * pop ** 2 + 0.5 * milestone ** 2
        color = theme.mix(TEXT, PERFECT, milestone)
        alpha = 110 + 120 * max(pop, milestone)
        self._blit_scaled(surface, str(combo), 60, color, (WIDTH // 2, 228),
                          scale, alpha, glow=milestone > 0.05)
        self._blit_scaled(surface, "COMBO", 16, TEXT_DIM, (WIDTH // 2, 268),
                          1.0, 150)

    def draw_countdown(self, surface, song_time):
        remaining = -song_time / 1000.0
        number = int(math.ceil(remaining))
        frac = remaining - math.floor(remaining)
        if frac == 0:
            frac = 1.0
        scale = 1.0 + 0.6 * frac ** 4
        alpha = 255 * clamp(frac * 2.5, 0.0, 1.0)
        self._blit_scaled(surface, str(max(1, number)), 96, TEXT,
                          (WIDTH // 2, HEIGHT // 2 - 60), scale, alpha, glow=True)
        self._blit_scaled(surface, "PRET ?", 22, TEXT_DIM,
                          (WIDTH // 2, HEIGHT // 2 + 10), 1.0, 220)

    def draw_level_end(self, surface, now):
        elapsed = (now - (self.level_end_wait_start or now)) / 1000.0
        k = clamp(elapsed / 0.6, 0.0, 1.0)
        shade = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        shade.fill((6, 3, 18, int(150 * k)))
        surface.blit(shade, (0, 0))
        ease = 1.0 - (1.0 - k) ** 3
        y = HEIGHT // 2 - 40 + 30 * (1.0 - ease)
        theme.draw_title(surface, "MUSIQUE TERMINEE", y, size=56)
        self._blit_scaled(surface, f"Score final : {self.score.value()}", 26, TEXT,
                          (WIDTH // 2, int(y + 60)), 1.0, 255 * k)

    # ---- HUD ----

    def _draw_progress(self, surface):
        if self._progress_strip is None:
            strip = pygame.Surface((WIDTH, 4))
            for x in range(WIDTH):
                c = theme.mix(theme.ACCENT, theme.ACCENT_BLUE, x / (WIDTH - 1))
                pygame.draw.line(strip, c, (x, 0), (x, 3))
            self._progress_strip = strip
        total = max(1.0, self.level_duration_ms)
        ratio = clamp(self.song_time() / total, 0.0, 1.0)
        pygame.draw.rect(surface, (30, 18, 52), (0, 0, WIDTH, 4))
        width = int(WIDTH * ratio)
        if width > 0:
            surface.blit(self._progress_strip, (0, 0), pygame.Rect(0, 0, width, 4))
            head = theme.make_alpha_glow(10, (255, 255, 255), 2.0, 200)
            surface.blit(head, (width - 10, 2 - 10))

    def draw_hud(self, surface):
        score = self.score
        self._draw_progress(surface)

        # Score
        panel = pygame.Rect(16, 14, 260, 84)
        theme.draw_panel(surface, panel, theme.ACCENT, 0.25 + 0.5 * self.fx.score_pop, alpha=170)
        theme.draw_text(surface, "SCORE", 14, TEXT_DIM, bold=True,
                        anchor="topleft", pos=(panel.x + 18, panel.y + 10))
        theme.draw_text(surface, f"Precision {score.accuracy() * 100:.1f}%", 14, TEXT_DIM,
                        anchor="topright", pos=(panel.right - 14, panel.y + 10))
        value = str(int(round(self.fx.display_score)))
        scale = 1.0 + 0.10 * self.fx.score_pop ** 2
        self._blit_scaled(surface, value, 40, TEXT, (panel.x + 18, panel.y + 56),
                          scale, anchor="midleft")

        # Compteurs sous le score
        x = panel.x + 4
        y = panel.bottom + 8
        for label, val, color in (("Perfect", score.perfect, PERFECT),
                                  ("Hit", score.hits, VALID),
                                  ("Miss", score.miss, INVALID)):
            rect = theme.draw_text(surface, f"{label} {val}", 15, color, bold=True,
                                   anchor="topleft", pos=(x + 12, y))
            x = rect.right + 6

        # Combo
        cpanel = pygame.Rect(WIDTH - 216, 14, 200, 84)
        glow = max(self.fx.combo_pop, self.fx.milestone)
        theme.draw_panel(surface, cpanel, theme.ACCENT_BLUE, 0.25 + 0.6 * glow, alpha=170)
        theme.draw_text(surface, "COMBO", 14, TEXT_DIM, bold=True,
                        anchor="topleft", pos=(cpanel.x + 18, cpanel.y + 10))
        theme.draw_text(surface, f"max {score.max_combo}", 14, TEXT_DIM,
                        anchor="topright", pos=(cpanel.right - 14, cpanel.y + 10))
        combo_color = theme.mix(TEXT, PERFECT, self.fx.milestone)
        scale = 1.0 + 0.18 * self.fx.combo_pop ** 2
        self._blit_scaled(surface, f"x{score.combo}", 40, combo_color,
                          (cpanel.right - 16, cpanel.y + 56), scale, anchor="midright")

        # Temps et BPM au centre
        song_time = self.song_time() / 1000.0
        info = (f"{max(0, song_time):.1f} / {self.level_duration_ms / 1000.0:.1f} s"
                f"   |   {self.average_bpm:.2f} BPM")
        theme.draw_text(surface, info, 15, TEXT_DIM, pos=(WIDTH // 2, 22), shadow=True)

        mp = self.manager.mp
        if mp.active:
            ordered = sorted(
                mp.players.values(),
                key=lambda p: (p.get("score") or {}).get("score", 0),
                reverse=True,
            )[:5]
            if ordered:
                lpanel = pygame.Rect(WIDTH - 216, 108, 200, 16 + 25 * len(ordered))
                theme.draw_panel(surface, lpanel, theme.ACCENT, 0.15, alpha=160)
                for i, player in enumerate(ordered):
                    stats = player.get("score") or {}
                    color = PERFECT if i == 0 else TEXT
                    theme.draw_text(surface, f"{i + 1}. {player['name']}", 16, color,
                                    anchor="topleft", pos=(lpanel.x + 16, lpanel.y + 9 + i * 25))
                    theme.draw_text(surface, f"{stats.get('score', 0)}", 16, color, bold=True,
                                    anchor="topright",
                                    pos=(lpanel.right - 14, lpanel.y + 9 + i * 25))
        else:
            self.draw_reset_indicator(surface)

    def draw_reset_indicator(self, surface):
        label = self.state.reset_key.upper()
        if not self.state.hold_to_reset:
            theme.draw_text(surface, f"{label} : recommencer", 16, TEXT_DIM,
                            anchor="bottomright", pos=(WIDTH - 20, HEIGHT - 15))
            return
        if self.reset_hold_progress <= 0:
            theme.draw_text(surface, f"Maintenir {label} 2 sec pour recommencer", 16,
                            TEXT_DIM, anchor="bottomright", pos=(WIDTH - 20, HEIGHT - 15))
            return
        width, height = 240, 12
        x, y = WIDTH - width - 20, HEIGHT - 44
        theme.draw_panel(surface, pygame.Rect(x - 10, y - 34, width + 20, height + 46),
                         PERFECT, 0.5, alpha=180)
        pygame.draw.rect(surface, (30, 20, 50), (x, y, width, height), border_radius=6)
        fill = int(width * self.reset_hold_progress)
        if fill > 0:
            pygame.draw.rect(surface, PERFECT, (x, y, fill, height), border_radius=6)
        theme.draw_text(surface, "Recommencer...", 16, TEXT, bold=True,
                        anchor="bottomleft", pos=(x, y - 6))
                        
    def finish_hold(self, note, success, text):
        note["holding"] = False
        score = self.score
        if success:
            score.hits += 1
            score.holds += 1
            score.combo += 1
            score.max_combo = max(score.max_combo, score.combo)
            audio.play_sfx("hit")
            self.fx.hit(note["lane"], False)
        else:
            note["hold_failed"] = True
            score.miss += 1
            score.combo = 0
            self.fx.miss(note["lane"])
            self.trigger_audio_mistake()
        self.show_judgement(text)

    def handle_lane_release(self, lane):
        for note in self.notes:
            if note["holding"] and note["lane"] == lane:
                difference = self.song_time() - note["time_ms"] - note["duration_ms"]
                success = abs(difference) <= RELEASE_WINDOW_MS
                self.finish_hold(note, success, "HIT" if success else "TROP TOT")

    def update_holds(self):
        current = self.song_time()
        for note in self.notes:
            end = note["time_ms"] + note["duration_ms"]
            if note["holding"] and current > end + RELEASE_WINDOW_MS:
                self.finish_hold(note, False, "TROP TARD")
