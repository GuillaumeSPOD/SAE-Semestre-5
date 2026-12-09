import math

import pygame

from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from app.ui.widgets import Button


class MultiplayerSetupScene(Scene):
    pos = (0, 1)

    def __init__(self, manager):
        super().__init__(manager)
        self.field = 0
        self.action_index = 0
        self.time = 0.0
        cx = WIDTH // 2
        self.rects = [
            pygame.Rect(240, 210, 520, 54),
            pygame.Rect(240, 305, 520, 54),
            pygame.Rect(240, 400, 520, 54),
        ]
        self.b_create = Button(
            "Creer un salon", 335, 505, width=310, color=theme.ACCENT_BLUE
        )
        self.b_join = Button(
            "Rejoindre par code", 689, 505, width=310, color=theme.ACCENT
        )
        self.b_back = Button("Retour", cx, 590, height=50)

    def on_enter(self):
        self.field = 0
        pygame.key.start_text_input()

    def on_exit(self):
        pygame.key.stop_text_input()

    def connect(self, *, create_room):
        state = self.state
        if not create_room and len(state.mp_room_code.strip()) != 6:
            self.field = 2
            self.manager.mp.error = "Saisissez le code a 6 caracteres du salon."
            return
        if self.manager.mp.launch(
            state.mp_host,
            state.mp_name,
            create_room=create_room,
            room_code=state.mp_room_code,
        ):
            self.manager.go("mp_connecting")

    def back(self):
        self.manager.mp.error = ""
        self.manager.go("main_menu")

    def handle_event(self, event):
        state = self.state
        if event.type == pygame.TEXTINPUT:
            if self.field == 0:
                state.mp_host = (state.mp_host + event.text)[:255]
            elif self.field == 1:
                state.mp_name = (state.mp_name + event.text)[:24]
            else:
                allowed = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
                code = "".join(
                    character for character in event.text.upper()
                    if character in allowed
                )
                state.mp_room_code = (state.mp_room_code + code)[:6]
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.back()
            elif event.key == pygame.K_TAB:
                self.field = (self.field + 1) % len(self.rects)
            elif event.key == pygame.K_BACKSPACE:
                if self.field == 0:
                    state.mp_host = state.mp_host[:-1]
                elif self.field == 1:
                    state.mp_name = state.mp_name[:-1]
                else:
                    state.mp_room_code = state.mp_room_code[:-1]
            elif event.key == pygame.K_UP:
                self.action_index = (self.action_index - 1) % 3
            elif event.key == pygame.K_DOWN:
                self.action_index = (self.action_index + 1) % 3
            elif event.key == pygame.K_RETURN:
                if self.action_index == 0:
                    self.connect(create_room=True)
                elif self.action_index == 1:
                    self.connect(create_room=False)
                else:
                    self.back()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.b_create.hit(event.pos):
                self.action_index = 0
                self.connect(create_room=True)
            elif self.b_join.hit(event.pos):
                self.action_index = 1
                self.connect(create_room=False)
            elif self.b_back.hit(event.pos):
                self.back()
            else:
                for i, rect in enumerate(self.rects):
                    if rect.collidepoint(event.pos):
                        self.field = i

    def update(self, dt):
        self.time += dt
        self.b_create.update(dt, selected=self.action_index == 0)
        self.b_join.update(dt, selected=self.action_index == 1)
        self.b_back.update(dt)

    def draw(self, surface):
        theme.draw_title(surface, "MULTIJOUEUR", 85, size=56)
        theme.draw_text(
            surface,
            "Tab : champ suivant | Haut/Bas : action | Entree : valider",
            18,
            theme.TEXT_DIM,
            pos=(WIDTH // 2, 160),
        )
        values = (
            self.state.mp_host,
            self.state.mp_name,
            self.state.mp_room_code,
        )
        labels = ("Adresse du serveur", "Pseudo", "Code du salon (pour rejoindre)")
        for i, rect in enumerate(self.rects):
            theme.draw_text(surface, labels[i], 18, theme.TEXT_DIM,
                            anchor="bottomleft", pos=(rect.x, rect.y - 8))
            theme.draw_panel(surface, rect, theme.ACCENT, 1.0 if self.field == i else 0.0)
            text = values[i]
            if self.field == i and int(self.time * 2) % 2 == 0:
                text += "|"
            theme.draw_text(surface, text, 24, anchor="midleft",
                            pos=(rect.x + 16, rect.centery))
        self.b_create.draw(surface)
        self.b_join.draw(surface)
        self.b_back.draw(surface)
        error = self.manager.mp.error
        if error:
            theme.draw_text(
                surface, error, 18, theme.INVALID, pos=(WIDTH // 2, 690)
            )


class MultiplayerConnectingScene(Scene):
    pos = (0, 2)

    def __init__(self, manager):
        super().__init__(manager)
        self.time = 0.0

    def update(self, dt):
        self.time += dt

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.manager.mp.leave(self.manager)

    def draw(self, surface):
        dots = "." * (int(self.time * 3) % 4)
        theme.draw_text(surface, "Connexion" + dots, 44, bold=True, shadow=True,
                        pos=(WIDTH // 2, HEIGHT // 2 - 20))
        theme.draw_text(surface, "Echap pour annuler", 20, theme.TEXT_DIM,
                        pos=(WIDTH // 2, HEIGHT // 2 + 35))
        for i in range(8):
            angle = self.time * 4 + i * math.pi / 4
            x = WIDTH // 2 + math.cos(angle) * 40
            y = HEIGHT // 2 - 110 + math.sin(angle) * 40
            pygame.draw.circle(surface, theme.ACCENT, (int(x), int(y)), 4 + (i % 3))


class MultiplayerLobbyScene(Scene):
    pos = (0, 4)

    def handle_event(self, event):
        mp = self.manager.mp
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                mp.leave(self.manager)
            elif event.key == pygame.K_RETURN and mp.session is not None:
                local = mp.players.get(mp.local_player_id or "", {})
                if not local.get("ready"):
                    mp.session.send("ready")

    def draw(self, surface):
        mp = self.manager.mp
        theme.draw_title(surface, "SALON", 80, size=56)
        theme.draw_text(
            surface,
            f"Code du salon : {mp.room_code} | Partagez-le aux invites",
            20,
            theme.ACCENT_BLUE,
            pos=(WIDTH // 2, 150),
        )
        theme.draw_text(
            surface,
            "Entree : pret | Echap : quitter",
            18,
            theme.TEXT_DIM,
            pos=(WIDTH // 2, 190),
        )
        for i, player in enumerate(mp.players.values()):
            rect = pygame.Rect(250, 235 + i * 58, 500, 48)
            ready = bool(player.get("ready"))
            theme.draw_panel(surface, rect, theme.VALID if ready else theme.ACCENT, 0.4)
            theme.draw_text(surface, player["name"], 22, anchor="midleft",
                            pos=(rect.x + 18, rect.centery))
            theme.draw_text(surface, "pret" if ready else "en attente", 18,
                            theme.VALID if ready else theme.TEXT_DIM,
                            anchor="midright", pos=(rect.right - 18, rect.centery))
