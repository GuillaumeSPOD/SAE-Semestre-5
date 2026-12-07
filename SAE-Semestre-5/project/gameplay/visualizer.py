import math

import numpy as np
import pygame

from app import audio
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

    def draw(self, surface, song_time_ms):
        if not self.available:
            return
        amplitude = self.amplitude(song_time_ms)
        bar_space = TOTAL_WIDTH / BAR_COUNT
        bar_width = bar_space * 0.65
        start_x = WIDTH / 2 - TOTAL_WIDTH / 2

        for i in range(BAR_COUNT):
            wave = math.sin(i * 0.75 + song_time_ms * 0.008) * 0.25 + 0.75
            distance = abs(i - BAR_COUNT / 2)
            center_factor = 1.0 - (distance / (BAR_COUNT / 2)) * 0.25
            target = amplitude * wave * center_factor
            self.bars[i] += (target - self.bars[i]) * SMOOTHING
            value = self.bars[i]
            height = lerp(MIN_HEIGHT, MAX_HEIGHT, value)
            rect = pygame.Rect(int(start_x + i * bar_space), int(HORIZON_Y - height),
                               max(1, int(bar_width)), int(height))
            color = (50, min(255, int(100 + value * 155)), 255)
            pygame.draw.rect(surface, color, rect, border_radius=3)
