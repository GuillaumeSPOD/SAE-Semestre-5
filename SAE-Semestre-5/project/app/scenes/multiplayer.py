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
        self.time = 0.0
        cx = WIDTH // 2
        self.rects = [pygame.Rect(240, 245, 520, 54), pygame.Rect(240, 360, 520, 54)]
        self.b_connect = Button("Se connecter", cx, 450, color=theme.ACCENT_BLUE)
        self.b_back = Button("Retour", cx, 520, height=50)

    def on_enter(self):
        self.field = 0
        pygame.key.start_text_input()

    def on_exit(self):
        pygame.key.stop_text_input()

    def connect(self):
        state = self.state
        if self.manager.mp.launch(state.mp_host, state.mp_name):
            self.manager.go("mp_connecting")

    def back(self):
        self.manager.mp.error = ""
        self.manager.go("main_menu")

    def handle_event(self, event):
        state = self.state
        if event.type == pygame.TEXTINPUT:
            if self.field == 0:
                state.mp_host = (state.mp_host + event.text)[:255]
            else:
                state.mp_name = (state.mp_name + event.text)[:24]
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.back()
            elif event.key == pygame.K_TAB:
                self.field = 1 - self.field
            elif event.key == pygame.K_BACKSPACE:
                if self.field == 0:
                    state.mp_host = state.mp_host[:-1]
                else:
                    state.mp_name = state.mp_name[:-1]
            elif event.key == pygame.K_RETURN:
                self.connect()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.b_connect.hit(event.pos):
                self.connect()
            elif self.b_back.hit(event.pos):
                self.back()
            else:
                for i, rect in enumerate(self.rects):
                    if rect.collidepoint(event.pos):
                        self.field = i

    def update(self, dt):
        self.time += dt
        self.b_connect.update(dt)
        self.b_back.update(dt)

    def draw(self, surface):
        theme.draw_title(surface, "MULTIJOUEUR", 85, size=56)
        theme.draw_text(surface, "Tab : changer de champ | Entree : se connecter",
                        18, theme.TEXT_DIM, pos=(WIDTH // 2, 160))
        values = (self.state.mp_host, self.state.mp_name)
        labels = ("Adresse du serveur", "Pseudo")
        for i, rect in enumerate(self.rects):
            theme.draw_text(surface, labels[i], 18, theme.TEXT_DIM,
                            anchor="bottomleft", pos=(rect.x, rect.y - 8))
            theme.draw_panel(surface, rect, theme.ACCENT, 1.0 if self.field == i else 0.0)
            text = values[i]
            if self.field == i and int(self.time * 2) % 2 == 0:
                text += "|"
            theme.draw_text(surface, text, 24, anchor="midleft",
                            pos=(rect.x + 16, rect.centery))
        self.b_connect.draw(surface)
        self.b_back.draw(surface)
        error = self.manager.mp.error
        if error:
            theme.draw_text(surface, error, 18, theme.INVALID, pos=(WIDTH // 2, 600))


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


class MultiplayerRoomsScene(Scene):
    pos = (0, 3)

    def __init__(self, manager):
        super().__init__(manager)
        self.glow = {}

    def room_rect(self, i):
        return pygame.Rect(150, 215 + i * 62, 700, 52)

    def join(self, i):
        mp = self.manager.mp
        if mp.session is None or not mp.rooms:
            return
        mp.room_index = i
        mp.session.select_room(mp.rooms[i]["room_id"])
        self.manager.go("mp_connecting", "fade")

    def handle_event(self, event):
        mp = self.manager.mp
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                mp.leave(self.manager)
            elif event.key == pygame.K_UP and mp.rooms:
                mp.room_index = (mp.room_index - 1) % len(mp.rooms)
            elif event.key == pygame.K_DOWN and mp.rooms:
                mp.room_index = (mp.room_index + 1) % len(mp.rooms)
            elif event.key == pygame.K_r and mp.session is not None:
                mp.session.refresh_rooms()
            elif event.key == pygame.K_RETURN:
                self.join(mp.room_index)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i in range(len(mp.rooms)):
                if self.room_rect(i).collidepoint(event.pos):
                    self.join(i)
                    break

    def update(self, dt):
        mp = self.manager.mp
        mouse = pygame.mouse.get_pos()
        for i in range(len(mp.rooms)):
            hovered = self.room_rect(i).collidepoint(mouse)
            target = 1.0 if (hovered or i == mp.room_index) else 0.0
            value = self.glow.get(i, 0.0)
            self.glow[i] = value + (target - value) * min(1.0, dt * 12.0)

    def draw(self, surface):
        mp = self.manager.mp
        theme.draw_title(surface, "SALONS", 80, size=56)
        theme.draw_text(surface, "Haut/Bas : choisir | Entree : rejoindre | R : actualiser | Echap : retour",
                        17, theme.TEXT_DIM, pos=(WIDTH // 2, 155))
        if not mp.rooms:
            theme.draw_text(surface, "Aucun salon disponible", 24, theme.WARNING,
                            pos=(WIDTH // 2, 300))
        for i, room in enumerate(mp.rooms):
            rect = self.room_rect(i)
            theme.draw_panel(surface, rect, theme.ACCENT, self.glow.get(i, 0.0))
            names = ", ".join(room.get("players", [])) or "aucun joueur"
            line = (f"{room['room_id']} - {room['player_count']}/"
                    f"{room['max_players']} joueurs - {names}")
            theme.draw_text(surface, line, 20, anchor="midleft",
                            pos=(rect.x + 18, rect.centery))
        if mp.error:
            theme.draw_text(surface, mp.error, 18, theme.INVALID,
                            pos=(WIDTH // 2, HEIGHT - 50))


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
        theme.draw_text(surface, "Entree : pret | Echap : quitter", 18,
                        theme.TEXT_DIM, pos=(WIDTH // 2, 155))
        for i, player in enumerate(mp.players.values()):
            rect = pygame.Rect(250, 215 + i * 58, 500, 48)
            ready = bool(player.get("ready"))
            theme.draw_panel(surface, rect, theme.VALID if ready else theme.ACCENT, 0.4)
            theme.draw_text(surface, player["name"], 22, anchor="midleft",
                            pos=(rect.x + 18, rect.centery))
            theme.draw_text(surface, "pret" if ready else "en attente", 18,
                            theme.VALID if ready else theme.TEXT_DIM,
                            anchor="midright", pos=(rect.right - 18, rect.centery))
