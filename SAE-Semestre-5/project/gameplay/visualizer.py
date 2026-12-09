import math

import numpy as np
import pygame

from app import audio
from app.ui import theme
from app.ui.theme import WIDTH
from gameplay.track import HORIZON_Y
from utils.mathutil import clamp, lerp

BAR_COUNT = 48
MAX_HEIGHT = 150
MIN_HEIGHT = 4
TOTAL_WIDTH = 900
SMOOTHING = 0.20
WINDOW_MS = 25


class AudioVisualizer:
    def __init__(self):
        self.available = False
        self.path = None
        self.samples = []
        self.bars = [0.0] * BAR_COUNT
        self._layer = None
        self._colors = None

    def prepare(self, audio_path):
        self.available = False
        self.samples = []
        self.bars = [0.0] * BAR_COUNT
        self.path = audio_path

        if audio_path is None or not audio.ready():
            return

        try:
            sound = pygame.mixer.Sound(str(audio_path.resolve()))
            samples = pygame.sndarray.array(sound).astype(np.float32)
            if samples.ndim > 1:
                samples = np.mean(samples, axis=1)

            peak = np.max(np.abs(samples))
            if peak > 0:
                samples /= peak

            sample_rate = pygame.mixer.get_init()[0]
            per_window = int(sample_rate * WINDOW_MS / 1000)
            if per_window <= 0:
                return

            amplitudes = []
            for start in range(0, len(samples), per_window):
                chunk = samples[start:start + per_window]
                if len(chunk) == 0:
                    continue
                amplitudes.append(float(np.sqrt(np.mean(chunk * chunk))))

            if not amplitudes:
                return
            top = max(amplitudes)
            if top > 0:
                amplitudes = [min(1.0, a / top) for a in amplitudes]

            self.samples = amplitudes
            self.available = True
        except Exception as error:
            print("[VISUALIZER] Analyse impossible :", error)
            self.available = False

    def amplitude(self, song_time_ms):
        if not self.available or not self.samples:
            return 0.0
        index = int(clamp(int(song_time_ms / WINDOW_MS), 0, len(self.samples) - 1))
        return self.samples[index]

    def _bar_colors(self):
        if self._colors is None:
            colors = []
            half = (BAR_COUNT - 1) / 2.0
            for i in range(BAR_COUNT):
                t = abs(i - half) / half
                colors.append(theme.mix(theme.ACCENT, theme.ACCENT_BLUE, t ** 0.8))
            self._colors = colors
        return self._colors

    def draw(self, surface, song_time_ms):
        if not self.available:
            return
        amplitude = self.amplitude(song_time_ms)
        bar_space = TOTAL_WIDTH / BAR_COUNT
        bar_width = bar_space * 0.62
        start_x = WIDTH / 2 - TOTAL_WIDTH / 2

        if self._layer is None:
            self._layer = pygame.Surface((TOTAL_WIDTH, MAX_HEIGHT + 4), pygame.SRCALPHA)
        layer = self._layer
        layer.fill((0, 0, 0, 0))
        colors = self._bar_colors()

        for i in range(BAR_COUNT):
            wave = math.sin(i * 0.75 + song_time_ms * 0.008) * 0.25 + 0.75
            distance = abs(i - BAR_COUNT / 2)
            center_factor = 1.0 - (distance / (BAR_COUNT / 2)) * 0.25
            target = amplitude * wave * center_factor
            self.bars[i] += (target - self.bars[i]) * SMOOTHING
            value = self.bars[i]
            height = lerp(MIN_HEIGHT, MAX_HEIGHT, value)
            x = int(i * bar_space + (bar_space - bar_width) / 2)
            top = int(MAX_HEIGHT + 4 - height)
            color = theme.mix(theme.scale_color(colors[i], 0.55), colors[i], 0.3 + 0.7 * value)
            rect = pygame.Rect(x, top, max(1, int(bar_width)), int(height))
            pygame.draw.rect(layer, (*color, 175), rect, border_radius=3)
            cap = pygame.Rect(x, top, max(1, int(bar_width)), 3)
            pygame.draw.rect(layer, (*theme.mix(color, (255, 255, 255), 0.6), 235), cap,
                             border_radius=2)

        pos = (int(start_x), int(HORIZON_Y - MAX_HEIGHT - 4))
        glow = theme.blur_surface(layer, 5)
        surface.blit(glow, pos, special_flags=pygame.BLEND_RGB_ADD)
        surface.blit(layer, pos)
