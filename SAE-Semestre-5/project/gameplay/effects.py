"""Effets visuels du jeu : particules, ondes, flashs, tremblement, vignette.

Ce module ne fait que de l'affichage
"""

import math
import random

import pygame

from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from gameplay import track
from gameplay.track import HIT_LINE_Y, LANE_COLORS, PERFECT_COLOR, NB_LANES
from utils.mathutil import clamp, lerp

FX_TOP = 220
GRAVITY = 950.0
SHAKE_TIME = 0.22
COMBO_MILESTONE = 25


def ease_out(t):
    t = clamp(t, 0.0, 1.0)
    return 1.0 - (1.0 - t) ** 3


class GameEffects:
    def __init__(self):
        self.rng = random.Random()
        self.layer = None
        self._red_vignette = None
        self.reset()

    def reset(self):
        self.particles = []
        self.rings = []
        self.lane_glow = [0.0] * NB_LANES
        self.lane_miss = [0.0] * NB_LANES
        self.last_pressed = None
        self.miss_flash = 0.0
        self.shake = 0.0
        self.time = 0.0
        self.combo_pop = 0.0
        self.milestone = 0.0
        self.last_combo = 0
        self.display_score = 0.0
        self.last_score = 0
        self.score_pop = 0.0
        self.road_flash = 0.0

    # ---- evenements ----

    def press(self, lane):
        self.last_pressed = lane
        self.lane_glow[lane] = 1.0

    def hit(self, lane, perfect):
        x = track.lane_x(lane, HIT_LINE_Y)
        y = HIT_LINE_Y
        color = PERFECT_COLOR if perfect else LANE_COLORS[lane]
        count = 28 if perfect else 16
        boost = 1.25 if perfect else 1.0
        for _ in range(count):
            angle = self.rng.uniform(math.pi * 1.08, math.pi * 1.92)
            speed = self.rng.uniform(220, 560) * boost
            life = self.rng.uniform(0.3, 0.65)
            tint = theme.mix(color, (255, 255, 255), self.rng.uniform(0.0, 0.5))
            self.particles.append([
                x + self.rng.uniform(-22, 22), y,
                math.cos(angle) * speed, math.sin(angle) * speed,
                life, life, tint, self.rng.uniform(1.5, 3.2),
            ])
        self.rings.append([x, y, 0.0, 0.36 if perfect else 0.26, color, perfect])
        self.lane_glow[lane] = 1.0

    def miss(self, lane=None):
        if lane is None:
            lane = self.last_pressed
        self.miss_flash = 1.0
        self.shake = SHAKE_TIME
        if lane is not None and 0 <= lane < NB_LANES:
            self.lane_miss[lane] = 1.0

    def _milestone_burst(self):
        hit_width = track.get_road_width(HIT_LINE_Y)
        left = track.VANISHING_X - hit_width / 2
        for _ in range(60):
            x = left + self.rng.uniform(0, hit_width)
            angle = self.rng.uniform(math.pi * 1.2, math.pi * 1.8)
            speed = self.rng.uniform(300, 700)
            life = self.rng.uniform(0.5, 0.9)
            color = self.rng.choice([PERFECT_COLOR, theme.ACCENT, theme.ACCENT_BLUE])
            self.particles.append([x, HIT_LINE_Y, math.cos(angle) * speed,
                                   math.sin(angle) * speed, life, life, color,
                                   self.rng.uniform(2.0, 3.5)])
        self.road_flash = 1.0

    # ---- mise a jour ----

    def update(self, dt, combo, score_value):
        self.time += dt
        for i in range(NB_LANES):
            self.lane_glow[i] = max(0.0, self.lane_glow[i] - dt * 4.0)
            self.lane_miss[i] = max(0.0, self.lane_miss[i] - dt * 3.0)
        self.miss_flash = max(0.0, self.miss_flash - dt * 3.2)
        self.shake = max(0.0, self.shake - dt)
        self.road_flash = max(0.0, self.road_flash - dt * 2.2)

        if combo > self.last_combo:
            self.combo_pop = 1.0
            if combo >= COMBO_MILESTONE and \
                    combo // COMBO_MILESTONE > self.last_combo // COMBO_MILESTONE:
                self.milestone = 1.0
                self._milestone_burst()
        self.last_combo = combo
        self.combo_pop = max(0.0, self.combo_pop - dt * 5.0)
        self.milestone = max(0.0, self.milestone - dt * 1.2)

        if score_value > self.last_score:
            self.score_pop = 1.0
        if score_value < self.display_score:
            self.display_score = float(score_value)
        self.last_score = score_value
        self.display_score += (score_value - self.display_score) * min(1.0, dt * 12.0)
        if abs(score_value - self.display_score) < 0.5:
            self.display_score = float(score_value)
        self.score_pop = max(0.0, self.score_pop - dt * 5.0)

        alive = []
        for p in self.particles:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += GRAVITY * dt
            p[2] *= 0.985
            p[4] -= dt
            if p[4] > 0:
                alive.append(p)
        self.particles = alive[-500:]

        rings = []
        for r in self.rings:
            r[2] += dt
            if r[2] < r[3]:
                rings.append(r)
        self.rings = rings

    # ---- rendu ----

    def shake_offset(self):
        if self.shake <= 0:
            return (0, 0)
        amp = 7.0 * (self.shake / SHAKE_TIME) ** 2
        return (int(math.sin(self.time * 95.0) * amp),
                int(math.cos(self.time * 77.0) * amp))

    def draw_lane_feedback(self, surface):
        """Flash rouge sur une piste ratee, eclair global sur un palier de combo."""
        for lane in range(NB_LANES):
            m = self.lane_miss[lane]
            if m > 0.02:
                x = track.lane_x(lane, HIT_LINE_Y)
                theme.add_glow(surface, (x, HIT_LINE_Y - 40), 190, 220, theme.INVALID, m * 0.8)
        if self.road_flash > 0.02:
            theme.add_glow(surface, (track.VANISHING_X, HIT_LINE_Y - 120), 980, 520,
                           (150, 90, 255), self.road_flash * 0.7)

    def draw_world(self, surface):
        if not self.particles and not self.rings:
            return
        height = HEIGHT - FX_TOP
        if self.layer is None:
            self.layer = pygame.Surface((WIDTH, height))
        layer = self.layer
        layer.fill((0, 0, 0))

        for x, y, age, duration, color, perfect in self.rings:
            t = age / duration
            radius = lerp(24, 120 if perfect else 85, ease_out(t))
            fade = 1.0 - t
            rect = pygame.Rect(0, 0, int(radius * 2), max(8, int(radius * 0.7)))
            rect.center = (int(x), int(y - FX_TOP))
            width = max(1, int(4 * fade + 0.5))
            if width * 2 < rect.h:
                pygame.draw.ellipse(layer, theme.scale_color(color, fade), rect, width)

        for x, y, vx, vy, life, max_life, color, size in self.particles:
            k = life / max_life
            c = theme.scale_color(color, k)
            start = (int(x), int(y - FX_TOP))
            end = (int(x - vx * 0.028), int(y - vy * 0.028 - FX_TOP))
            pygame.draw.line(layer, c, start, end, max(1, int(size * k + 0.5)))
            if k > 0.5:
                pygame.draw.circle(layer, theme.scale_color(c, 1.2), start,
                                   max(1, int(size * 0.6)))

        surface.blit(layer, (0, FX_TOP), special_flags=pygame.BLEND_ADD)

    def draw_overlay(self, surface):
        vignette = track.get_vignette()
        vignette.set_alpha(150)
        surface.blit(vignette, (0, 0))
        if self.miss_flash > 0.02:
            if self._red_vignette is None:
                red = vignette.copy()
                red.set_alpha(None)
                red.fill((255, 30, 70), special_flags=pygame.BLEND_RGB_ADD)
                self._red_vignette = red
            self._red_vignette.set_alpha(int(220 * self.miss_flash))
            surface.blit(self._red_vignette, (0, 0))
