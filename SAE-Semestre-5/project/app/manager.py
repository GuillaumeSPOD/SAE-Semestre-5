import pygame

from app import audio
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from utils.mathutil import ease_in_out, lerp

SLIDE_TIME = 0.55
FADE_TIME = 0.40
PARALLAX = 0.12


class SceneManager:
    def __init__(self, screen, state):
        self.screen = screen
        self.state = state
        self.scenes = {}
        self.current = None
        self.current_name = None
        self.transition = None
        self.pending = None
        self.running = True
        self.mp = None
        self.cam = (0.0, 0.0)
        self._buf_a = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self._buf_b = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)

    def register(self, name, scene):
        scene.name = name
        self.scenes[name] = scene

    def start(self, name):
        self.current = self.scenes[name]
        self.current_name = name
        self.current.on_enter()
        audio.play_menu()

    def go(self, name, kind=None):
        if self.transition is not None:
            self.pending = (name, kind)
            return
        if name == self.current_name:
            return
        if name in ("gameplay", "results"):
            audio.stop_menu()
        else:
            audio.play_menu()
        if name == "results":
            audio.play_sfx("results", loops=-1)
        else:
            audio.stop_sfx("results")
        if name == "main_menu":
            audio.play_sfx("back")
        target = self.scenes[name]
        if kind is None:
            both_placed = self.current.pos is not None and target.pos is not None
            kind = "slide" if both_placed else "fade"
        target.on_enter()
        self.transition = {
            "from": self.current,
            "to": target,
            "kind": kind,
            "t": 0.0,
            "duration": SLIDE_TIME if kind == "slide" else FADE_TIME,
        }

    def play_level(self, level_id):
        from utils.importer import load_generated_level

        level = load_generated_level(self.state.db(), level_id)
        self.state.current_level = level
        self.scenes["gameplay"].start(level)
        self.go("gameplay", "fade")

    def handle_events(self, events):
        if self.transition is not None:
            return
        for event in events:
            if self.transition is not None:
                break
            self.current.handle_event(event)

    def update(self, dt):
        t = self.transition
        if t is None:
            self.current.update(dt)
            return
        t["t"] += dt
        t["to"].update(dt)
        if t["t"] >= t["duration"]:
            t["from"].on_exit()
            self.current = t["to"]
            self.current_name = t["to"].name
            self.transition = None
            if self.pending is not None:
                name, kind = self.pending
                self.pending = None
                self.go(name, kind)

    def draw(self):
        t = self.transition
        if t is None:
            if self.current.pos is not None:
                self.cam = (float(self.current.pos[0]), float(self.current.pos[1]))
            self._draw_background()
            self.current.draw(self.screen)
            return

        e = ease_in_out(t["t"] / t["duration"])
        a, b = t["from"], t["to"]

        if t["kind"] == "slide":
            ax, ay = a.pos
            bx, by = b.pos
            self.cam = (lerp(ax, bx, e), lerp(ay, by, e))
            cam_px = (self.cam[0] * WIDTH, self.cam[1] * HEIGHT)
            self._draw_background()
            self._buf_a.fill((0, 0, 0, 0))
            self._buf_b.fill((0, 0, 0, 0))
            a.draw(self._buf_a)
            b.draw(self._buf_b)
            self.screen.blit(self._buf_a, (ax * WIDTH - cam_px[0], ay * HEIGHT - cam_px[1]))
            self.screen.blit(self._buf_b, (bx * WIDTH - cam_px[0], by * HEIGHT - cam_px[1]))
        else:
            if b.pos is not None and e > 0.5:
                self.cam = (float(b.pos[0]), float(b.pos[1]))
            self._draw_background()
            a.draw(self.screen)
            self._buf_b.fill((0, 0, 0, 0))
            b.draw(self._buf_b)
            self._buf_b.set_alpha(int(255 * e))
            self.screen.blit(self._buf_b, (0, 0))

    def _draw_background(self):
        theme.draw_background(
            self.screen,
            self.cam[0] * WIDTH * PARALLAX,
            self.cam[1] * HEIGHT * PARALLAX,
        )
