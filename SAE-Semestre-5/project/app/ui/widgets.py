import math

import pygame

from app.ui import theme
from utils.mathutil import clamp


def _draw_arrow(surface, cx, cy, direction, color, size=7):
    if direction == "right":
        points = [(cx - size, cy - size), (cx + size, cy), (cx - size, cy + size)]
    elif direction == "left":
        points = [(cx + size, cy - size), (cx - size, cy), (cx + size, cy + size)]
    elif direction == "down":
        points = [(cx - size, cy - size), (cx + size, cy - size), (cx, cy + size)]
    elif direction == "up_left":
        # fleche en diagonale (vers le haut et la gauche)
        points = [(cx - size, cy - size), (cx + size // 2, cy - size), (cx - size, cy + size // 2)]
    else:
        points = [(cx - size, cy + size), (cx + size, cy + size), (cx, cy - size)]
    pygame.draw.polygon(surface, color, points)


_ARROW_DIR = {"right": (1, 0), "left": (-1, 0), "down": (0, 1), "up": (0, -1),
              "up_left": (-0.7, -0.7)}


class Button:
    def __init__(self, label, center_x, y, width=340, height=56,
                 color=theme.ACCENT, arrow=None):
        self.label = label
        self.rect = pygame.Rect(0, 0, width, height)
        self.rect.centerx = center_x
        self.rect.y = y
        self.color = color
        self.arrow = arrow
        self.glow = 0.0
        self.enabled = True
        self._font_size = None   # taille du texte, calculee au premier affichage

    def font_size(self):
        """Taille du texte : 26, ou moins si le texte est trop long pour le bouton."""
        if self._font_size is None:
            margin = 70 if self.arrow else 32   # place pour la fleche et les bords
            size = 26
            while size > 14 and theme.get_font(size).size(self.label)[0] > self.rect.w - margin:
                size -= 1
            self._font_size = size
        return self._font_size

    def update(self, dt, selected=False):
        hovered = self.enabled and self.rect.collidepoint(pygame.mouse.get_pos())
        target = 1.0 if (hovered or selected) else 0.0
        self.glow += (target - self.glow) * min(1.0, dt * 12.0)

    def hit(self, pos):
        return self.enabled and self.rect.collidepoint(pos)

    def draw(self, surface):
        color = self.color if self.enabled else (110, 100, 130)
        g = clamp(self.glow, 0.0, 1.0)
        # le bouton s'elargit legerement quand il est actif
        rect = self.rect.inflate(int(18 * g), int(4 * g))
        theme.draw_panel(surface, rect, color, g)
        if self.enabled:
            text_color = theme.mix(theme.TEXT_DIM, theme.TEXT, 0.5 + 0.5 * g)
        else:
            text_color = (150, 140, 170)
        theme.draw_text(surface, self.label, self.font_size(), text_color,
                        anchor="center", pos=rect.center)
        if self.arrow:
            t = pygame.time.get_ticks() / 1000.0
            dx, dy = _ARROW_DIR.get(self.arrow, (0, 0))
            bounce = math.sin(t * 6.0) * 3.0 * g
            _draw_arrow(surface, int(rect.right - 30 + dx * bounce),
                        int(rect.centery + dy * bounce), self.arrow,
                        theme.mix(theme.scale_color(color, 0.7), color, g))


class Slider:
    def __init__(self, rect, minimum, maximum, value, color=theme.ACCENT_BLUE):
        self.rect = pygame.Rect(rect)
        self.minimum = minimum
        self.maximum = maximum
        self.value = value
        self.color = color
        self.dragging = False

    def _set_from_x(self, x):
        ratio = clamp((x - self.rect.x) / max(1, self.rect.w), 0.0, 1.0)
        self.value = int(round(self.minimum + ratio * (self.maximum - self.minimum)))

    def handle_event(self, event):
        """Retourne True si la valeur a change."""
        hit_rect = self.rect.inflate(16, 28)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if hit_rect.collidepoint(event.pos):
                self.dragging = True
                old = self.value
                self._set_from_x(event.pos[0])
                return self.value != old
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.dragging = False
        elif event.type == pygame.MOUSEMOTION and self.dragging:
            old = self.value
            self._set_from_x(event.pos[0])
            return self.value != old
        return False

    def draw(self, surface):
        bar = self.rect
        radius = bar.h // 2 + 1
        pygame.draw.rect(surface, (12, 6, 32), bar, border_radius=radius)
        span = max(1, self.maximum - self.minimum)
        ratio = (self.value - self.minimum) / span
        fill = pygame.Rect(bar.x, bar.y, int(bar.w * ratio), bar.h)
        if fill.w > 0:
            pygame.draw.rect(surface, theme.scale_color(self.color, 0.75), fill,
                             border_radius=radius)
            top = pygame.Rect(fill.x, fill.y, fill.w, max(1, fill.h // 2))
            pygame.draw.rect(surface, self.color, top,
                             border_top_left_radius=radius,
                             border_top_right_radius=radius)
        pygame.draw.rect(surface, theme.mix(self.color, (60, 50, 90), 0.6), bar, 1,
                         border_radius=radius)
        cx, cy = bar.x + int(bar.w * ratio), bar.centery
        knob_r = bar.h // 2 + 7 + (2 if self.dragging else 0)
        glow = theme.make_alpha_glow(knob_r * 2, self.color, 2.0, 150)
        surface.blit(glow, (cx - glow.get_width() // 2, cy - glow.get_height() // 2))
        pygame.draw.circle(surface, self.color, (cx, cy), knob_r)
        pygame.draw.circle(surface, theme.TEXT, (cx, cy), knob_r - 3)


def back_button(label="Retour"):
    """Bouton retour, au meme endroit sur tous les ecrans : en haut a gauche."""
    return Button(label, 95, 18, width=150, height=42)


class TextField:
    """Champ de saisie d'une ligne, reutilisable sur n'importe quel ecran.

    - le texte tape arrive par les evenements TEXTINPUT : l'ecran doit appeler
      pygame.key.start_text_input() a son ouverture ;
    - clic : place le curseur ; Ctrl+A : tout selectionner ;
    - Gauche/Droite, Debut/Fin (avec Maj : selectionner), Retour arriere, Suppr.
    """

    FONT_SIZE = 20

    def __init__(self, rect, label, placeholder="", max_length=60, color=theme.ACCENT):
        self.rect = pygame.Rect(rect)
        self.label = label              # nom du champ, ecrit a gauche ("Titre")
        self.placeholder = placeholder  # texte gris quand le champ est vide
        self.max_length = max_length
        self.color = color
        self.value = ""
        self.caret = 0                  # position du curseur (en caracteres)
        self.anchor = None              # autre bout de la selection
        self.enabled = True
        self.glow = 0.0
        self.blink = 0.0
        self._offset = 0                # decalage si le texte depasse du champ

    # ---- contenu ----

    def set_value(self, text):
        self.value = (text or "")[: self.max_length]
        self.caret = len(self.value)
        self.anchor = None

    def selection(self):
        if self.anchor is None or self.anchor == self.caret:
            return None
        return min(self.anchor, self.caret), max(self.anchor, self.caret)

    def _replace(self, text):
        """Remplace la selection (ou insere au curseur) par text."""
        start, end = self.selection() or (self.caret, self.caret)
        room = self.max_length - (len(self.value) - (end - start))
        text = text[: max(0, room)]
        self.value = self.value[:start] + text + self.value[end:]
        self.caret = start + len(text)
        self.anchor = None

    def _move(self, position, extend):
        if extend:
            if self.anchor is None:
                self.anchor = self.caret
        else:
            self.anchor = None
        self.caret = max(0, min(position, len(self.value)))

    # ---- evenements ----

    def handle_event(self, event):
        """A appeler quand le champ est actif. Renvoie True si l'evenement a servi."""
        if not self.enabled:
            return False
        if event.type == pygame.TEXTINPUT:
            self._replace(event.text)
        elif event.type == pygame.KEYDOWN:
            shift = bool(event.mod & pygame.KMOD_SHIFT)
            key = event.key
            if key == pygame.K_a and event.mod & pygame.KMOD_CTRL:
                self.anchor, self.caret = 0, len(self.value)
            elif key in (pygame.K_LEFT, pygame.K_RIGHT):
                selection = self.selection()
                if selection and not shift:
                    self._move(selection[0] if key == pygame.K_LEFT else selection[1], False)
                else:
                    self._move(self.caret + (-1 if key == pygame.K_LEFT else 1), shift)
            elif key in (pygame.K_HOME, pygame.K_END):
                self._move(0 if key == pygame.K_HOME else len(self.value), shift)
            elif key == pygame.K_BACKSPACE:
                if not self.selection() and self.caret > 0:
                    self.anchor = self.caret - 1
                self._replace("")
            elif key == pygame.K_DELETE:
                if not self.selection() and self.caret < len(self.value):
                    self.anchor = self.caret + 1
                self._replace("")
            else:
                return False
        else:
            return False
        self.blink = 0.0
        return True

    def text_left(self):
        """Abscisse ou commence le texte saisi (apres le nom du champ)."""
        label_width = theme.get_font(16, True).size(self.label)[0]
        return self.rect.x + 16 + label_width + 14

    def click(self, pos):
        """Place le curseur a l'endroit du clic."""
        font = theme.get_font(self.FONT_SIZE)
        local = pos[0] - self.text_left() + self._offset
        best, best_gap = 0, None
        for i in range(len(self.value) + 1):
            gap = abs(font.size(self.value[:i])[0] - local)
            if best_gap is None or gap < best_gap:
                best, best_gap = i, gap
        self.anchor = None
        self.caret = best
        self.blink = 0.0

    # ---- animation et rendu ----

    def update(self, dt, active=False):
        hovered = self.enabled and self.rect.collidepoint(pygame.mouse.get_pos())
        target = 1.0 if active else (0.45 if hovered else 0.0)
        self.glow += (target - self.glow) * min(1.0, dt * 12.0)
        self.blink += dt

    def draw(self, surface, active=False):
        active = active and self.enabled
        theme.draw_panel(surface, self.rect, self.color if self.enabled else (90, 80, 110),
                         self.glow)
        label_color = theme.TEXT if active else theme.TEXT_DIM
        theme.draw_text(surface, self.label, 16, label_color, bold=True,
                        anchor="midleft", pos=(self.rect.x + 16, self.rect.centery))

        left = self.text_left()
        area = pygame.Rect(left, self.rect.y + 4, self.rect.right - 14 - left, self.rect.h - 8)
        font = theme.get_font(self.FONT_SIZE)
        caret_x = font.size(self.value[: self.caret])[0]
        # le texte defile vers la gauche si le curseur sort du champ
        self._offset = max(0, caret_x - area.w + 4)

        previous_clip = surface.get_clip()
        surface.set_clip(area.clip(previous_clip))
        if not self.value:
            theme.draw_text(surface, self.placeholder, self.FONT_SIZE, (120, 110, 150),
                            anchor="midleft", pos=(left, self.rect.centery))
        else:
            selection = self.selection() if active else None
            if selection:
                x1 = left - self._offset + font.size(self.value[: selection[0]])[0]
                x2 = left - self._offset + font.size(self.value[: selection[1]])[0]
                band = pygame.Surface((max(1, x2 - x1), area.h - 6), pygame.SRCALPHA)
                band.fill((*theme.ACCENT_BLUE, 90))
                surface.blit(band, (x1, area.y + 3))
            text_color = theme.TEXT if self.enabled else theme.TEXT_DIM
            theme.draw_text(surface, self.value, self.FONT_SIZE, text_color,
                            anchor="midleft", pos=(left - self._offset, self.rect.centery))
        if active and self.blink % 1.0 < 0.55:
            x = left - self._offset + caret_x
            pygame.draw.line(surface, theme.TEXT, (x, area.y + 5), (x, area.bottom - 5), 2)
        surface.set_clip(previous_clip)
