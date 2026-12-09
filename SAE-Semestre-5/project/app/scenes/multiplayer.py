import math

import pygame

from app.scene import Scene
from app.ui import theme
from app.ui.theme import WIDTH, HEIGHT
from app.ui.widgets import Button

ROOMS_VISIBLE = 7


class MultiplayerSetupScene(Scene):
    pos = (0, 1)

    def __init__(self, manager):
        super().__init__(manager)
        self.field = 0
        self.action_index = 0
        self.time = 0.0
        cx = WIDTH // 2
        self.rects = [
            pygame.Rect(240, 220, 520, 54),
            pygame.Rect(240, 320, 520, 54),
        ]
        self.b_create = Button(
            "Creer un salon", 335, 425, width=310, color=theme.ACCENT_BLUE
        )
        self.b_join = Button(
            "Rejoindre par code", 689, 425, width=310, color=theme.ACCENT
        )
        self.b_browse = Button(
            "Liste des salons", cx, 500, color=theme.ACCENT_BLUE
        )
        self.b_back = Button("Retour", cx, 570, height=48)

    def on_enter(self):
        self.field = 0
        pygame.key.start_text_input()

    def on_exit(self):
        pygame.key.stop_text_input()

    def connect(self, *, create_room):
        state = self.state
        if not create_room and len(state.mp_room_code.strip()) != 6:
            self.field = 1
            self.manager.mp.error = "Saisissez le code a 6 caracteres du salon."
            return
        if self.manager.mp.launch(
            state.mp_host,
            state.mp_name,
            create_room=create_room,
            room_code=state.mp_room_code,
        ):
            self.manager.go("mp_connecting")

    def choose_music(self):
        if self.manager.mp.browse_music(
            self.state.mp_host, self.state.mp_name
        ):
            self.manager.go("mp_connecting")

    def browse_rooms(self):
        if self.manager.mp.browse_rooms(
            self.state.mp_host, self.state.mp_name
        ):
            self.manager.scenes["mp_rooms"].scroll_offset = 0
            self.manager.go("mp_rooms")

    def back(self):
        self.manager.mp.error = ""
        self.manager.go("main_menu")

    def handle_event(self, event):
        state = self.state
        if event.type == pygame.TEXTINPUT:
            if self.field == 0:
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
                    state.mp_name = state.mp_name[:-1]
                else:
                    state.mp_room_code = state.mp_room_code[:-1]
            elif event.key == pygame.K_UP:
                self.action_index = (self.action_index - 1) % 4
            elif event.key == pygame.K_DOWN:
                self.action_index = (self.action_index + 1) % 4
            elif event.key == pygame.K_RETURN:
                if self.action_index == 0:
                    self.choose_music()
                elif self.action_index == 1:
                    self.connect(create_room=False)
                elif self.action_index == 2:
                    self.browse_rooms()
                else:
                    self.back()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.b_create.hit(event.pos):
                self.action_index = 0
                self.choose_music()
            elif self.b_join.hit(event.pos):
                self.action_index = 1
                self.connect(create_room=False)
            elif self.b_browse.hit(event.pos):
                self.action_index = 2
                self.browse_rooms()
            elif self.b_back.hit(event.pos):
                self.action_index = 3
                self.back()
            else:
                for i, rect in enumerate(self.rects):
                    if rect.collidepoint(event.pos):
                        self.field = i

    def update(self, dt):
        self.time += dt
        self.b_create.update(dt, selected=self.action_index == 0)
        self.b_join.update(dt, selected=self.action_index == 1)
        self.b_browse.update(dt, selected=self.action_index == 2)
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
            self.state.mp_name,
            self.state.mp_room_code,
        )
        labels = ("Pseudo", "Code du salon (pour rejoindre)")
        for i, rect in enumerate(self.rects):
            theme.draw_text(surface, labels[i], 18, theme.TEXT_DIM,
                            anchor="bottomleft", pos=(rect.x, rect.y - 8))
            theme.draw_panel(surface, rect, theme.ACCENT, 1.0 if self.field == i else 0.0)
            text = values[i]
            if self.field == i and int(self.time * 2) % 2 == 0:
                text += "|"
            theme.draw_text(surface, text, 24, anchor="midleft",
                            color=theme.TEXT,
                            pos=(rect.x + 16, rect.centery))
        if self.manager.mp.selected_room is not None:
            room = self.manager.mp.selected_room
            owner = (room.get("players") or [room.get("name", "Salon")])[0]
            theme.draw_text(
                surface,
                f"Salon choisi : {owner}. Le code reste necessaire pour le rejoindre.",
                16,
                theme.TEXT_DIM,
                pos=(WIDTH // 2, 395),
            )
        self.b_create.draw(surface)
        self.b_join.draw(surface)
        self.b_browse.draw(surface)
        self.b_back.draw(surface)
        error = self.manager.mp.error
        if error:
            theme.draw_text(
                surface, error, 16, theme.INVALID, pos=(WIDTH // 2, 706)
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


class MultiplayerMusicScene(Scene):
    pos = (1, 3)

    def __init__(self, manager):
        super().__init__(manager)
        self.scroll_offset = 0
        self.generate_button = Button(
            "Generer un niveau depuis un WAV",
            WIDTH // 2,
            655,
            width=430,
            height=48,
            color=theme.ACCENT_BLUE,
        )

    @staticmethod
    def song_rect(visible_index):
        return pygame.Rect(150, 210 + visible_index * 64, 700, 54)

    def keep_selection_visible(self):
        mp = self.manager.mp
        if mp.music_index >= len(mp.music_catalog):
            return
        if mp.music_index < self.scroll_offset:
            self.scroll_offset = mp.music_index
        elif mp.music_index >= self.scroll_offset + 6:
            self.scroll_offset = mp.music_index - 6 + 1

    def open_generator(self):
        generator = self.manager.scenes["generate"]
        generator.open_for("mp_music", multiplayer_creation=True)
        self.manager.go("generate", "fade")

    def create_selected_room(self):
        mp = self.manager.mp
        if not mp.music_catalog or mp.music_index >= len(mp.music_catalog):
            return
        song = mp.music_catalog[mp.music_index]
        if mp.launch(
            self.state.mp_host,
            self.state.mp_name,
            create_room=True,
            song_id=song.get("song_id"),
        ):
            self.manager.go("mp_connecting", "fade")

    def handle_event(self, event):
        mp = self.manager.mp
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.manager.go("mp_setup", "fade")
            elif event.key == pygame.K_UP:
                mp.music_index = (mp.music_index - 1) % (
                    len(mp.music_catalog) + 1
                )
                self.keep_selection_visible()
            elif event.key == pygame.K_DOWN:
                mp.music_index = (mp.music_index + 1) % (
                    len(mp.music_catalog) + 1
                )
                self.keep_selection_visible()
            elif event.key == pygame.K_RETURN:
                if mp.music_index == len(mp.music_catalog):
                    self.open_generator()
                else:
                    self.create_selected_room()
            elif event.key == pygame.K_g:
                self.open_generator()
            elif event.key == pygame.K_r:
                if mp.browse_music(self.state.mp_host, self.state.mp_name):
                    self.manager.go("mp_connecting", "fade")
        elif event.type == pygame.MOUSEWHEEL:
            direction = -1 if event.y > 0 else 1
            mp.music_index = (mp.music_index + direction) % (
                len(mp.music_catalog) + 1
            )
            self.keep_selection_visible()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            visible_count = min(6, len(mp.music_catalog) - self.scroll_offset)
            for visible_index in range(visible_count):
                index = self.scroll_offset + visible_index
                if self.song_rect(visible_index).collidepoint(event.pos):
                    mp.music_index = index
                    self.create_selected_room()
                    break
            if self.generate_button.hit(event.pos):
                self.open_generator()

    def draw(self, surface):
        mp = self.manager.mp
        theme.draw_title(surface, "CHOISIR UNE MUSIQUE", 75, size=52)
        theme.draw_text(
            surface,
            "La musique choisie sera envoyee a tous les joueurs du salon.",
            18,
            theme.TEXT_DIM,
            pos=(WIDTH // 2, 145),
        )
        theme.draw_text(
            surface,
            "Haut/Bas : choisir | Entree : creer | G : generer depuis un WAV | R : actualiser",
            16,
            theme.TEXT_DIM,
            pos=(WIDTH // 2, 178),
        )
        if mp.music_loading:
            theme.draw_text(
                surface,
                "Chargement des musiques disponibles...",
                24,
                theme.TEXT_DIM,
                pos=(WIDTH // 2, 310),
            )
        elif not mp.music_catalog and not mp.error:
            theme.draw_text(
                surface,
                "Aucune musique disponible sur le serveur.",
                24,
                theme.WARNING,
                pos=(WIDTH // 2, 310),
            )
        self.keep_selection_visible()
        visible_count = min(
            6, len(mp.music_catalog) - self.scroll_offset
        )
        for visible_index in range(visible_count):
            index = self.scroll_offset + visible_index
            song = mp.music_catalog[index]
            rect = self.song_rect(visible_index)
            selected = index == mp.music_index
            hovered = rect.collidepoint(pygame.mouse.get_pos())
            theme.draw_panel(
                surface,
                rect,
                theme.ACCENT,
                1.0 if selected or hovered else 0.0,
            )
            theme.draw_text(
                surface,
                f"{song['title']} | difficulte {song['difficulty']}",
                20,
                anchor="midleft",
                pos=(rect.x + 16, rect.centery),
            )
        self.generate_button.draw(surface)
        theme.draw_text(
            surface,
            "Echap : retour",
            15,
            theme.TEXT_DIM,
            pos=(WIDTH // 2, 720),
        )
        if mp.error:
            theme.draw_text(
                surface, mp.error, 17, theme.INVALID,
                pos=(WIDTH // 2, HEIGHT - 45),
            )

    def update(self, dt):
        self.generate_button.update(
            dt,
            selected=self.manager.mp.music_index
            == len(self.manager.mp.music_catalog),
        )


class MultiplayerRoomsScene(Scene):
    pos = (0, 3)

    def __init__(self, manager):
        super().__init__(manager)
        self.glow = {}
        self.scroll_offset = 0

    @staticmethod
    def room_rect(visible_index):
        return pygame.Rect(150, 210 + visible_index * 64, 700, 54)

    def keep_selection_visible(self):
        mp = self.manager.mp
        if mp.room_index < self.scroll_offset:
            self.scroll_offset = mp.room_index
        elif mp.room_index >= self.scroll_offset + ROOMS_VISIBLE:
            self.scroll_offset = mp.room_index - ROOMS_VISIBLE + 1

    def choose_room(self, index):
        mp = self.manager.mp
        if not mp.rooms:
            return
        mp.room_index = index
        mp.selected_room = mp.rooms[index]
        setup = self.manager.scenes["mp_setup"]
        self.manager.go("mp_setup", "fade")
        setup.field = 2

    def handle_event(self, event):
        mp = self.manager.mp
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.manager.go("mp_setup", "fade")
            elif event.key == pygame.K_UP and mp.rooms:
                mp.room_index = (mp.room_index - 1) % len(mp.rooms)
                self.keep_selection_visible()
            elif event.key == pygame.K_DOWN and mp.rooms:
                mp.room_index = (mp.room_index + 1) % len(mp.rooms)
                self.keep_selection_visible()
            elif event.key == pygame.K_RETURN:
                self.choose_room(mp.room_index)
            elif event.key == pygame.K_r:
                mp.refresh_rooms()
        elif event.type == pygame.MOUSEWHEEL and mp.rooms:
            direction = -1 if event.y > 0 else 1
            mp.room_index = (mp.room_index + direction) % len(mp.rooms)
            self.keep_selection_visible()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            visible_count = min(ROOMS_VISIBLE, len(mp.rooms) - self.scroll_offset)
            for visible_index in range(visible_count):
                index = self.scroll_offset + visible_index
                if self.room_rect(visible_index).collidepoint(event.pos):
                    self.choose_room(index)
                    break

    def update(self, dt):
        mouse = pygame.mouse.get_pos()
        mp = self.manager.mp
        self.keep_selection_visible()
        visible_count = min(ROOMS_VISIBLE, len(mp.rooms) - self.scroll_offset)
        for visible_index in range(visible_count):
            index = self.scroll_offset + visible_index
            hovered = self.room_rect(visible_index).collidepoint(mouse)
            selected = index == mp.room_index
            target = 1.0 if hovered or selected else 0.0
            value = self.glow.get(index, 0.0)
            self.glow[index] = value + (target - value) * min(1.0, dt * 12.0)

    def draw(self, surface):
        mp = self.manager.mp
        theme.draw_title(surface, "SALONS DISPONIBLES", 75, size=52)
        theme.draw_text(
            surface,
            "Selectionnez un salon, puis saisissez son code obtenu du createur.",
            18,
            theme.TEXT_DIM,
            pos=(WIDTH // 2, 145),
        )
        theme.draw_text(
            surface,
            "Haut/Bas : choisir | Entree : saisir le code | R : actualiser | Echap : retour",
            16,
            theme.TEXT_DIM,
            pos=(WIDTH // 2, 178),
        )
        if mp.rooms_loading:
            theme.draw_text(
                surface,
                "Recherche des salons disponibles...",
                24,
                theme.TEXT_DIM,
                pos=(WIDTH // 2, 300),
            )
        elif not mp.rooms and not mp.error:
            theme.draw_text(
                surface,
                "Aucun salon disponible pour le moment.",
                24,
                theme.WARNING,
                pos=(WIDTH // 2, 300),
            )
        self.keep_selection_visible()
        visible_count = min(ROOMS_VISIBLE, len(mp.rooms) - self.scroll_offset)
        for visible_index in range(visible_count):
            index = self.scroll_offset + visible_index
            room = mp.rooms[index]
            rect = self.room_rect(visible_index)
            theme.draw_panel(
                surface,
                rect,
                theme.ACCENT,
                self.glow.get(index, 0.0),
            )
            players = room.get("players", [])
            owner = players[0] if players else room.get("name", "Salon")
            line = (
                f"Salon de {owner} | {room['player_count']}/"
                f"{room['max_players']} joueurs"
            )
            if players:
                line += " | " + ", ".join(players)
            theme.draw_text(
                surface,
                line,
                19,
                anchor="midleft",
                pos=(rect.x + 16, rect.centery),
            )
        if mp.error:
            theme.draw_text(
                surface,
                mp.error,
                17,
                theme.INVALID,
                pos=(WIDTH // 2, HEIGHT - 45),
            )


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
        level = self.state.current_level
        if level is not None:
            theme.draw_text(
                surface,
                f"Musique : {level['name']}",
                19,
                theme.TEXT_DIM,
                pos=(WIDTH // 2, 222),
            )
        for i, player in enumerate(mp.players.values()):
            rect = pygame.Rect(250, 258 + i * 52, 500, 46)
            ready = bool(player.get("ready"))
            theme.draw_panel(surface, rect, theme.VALID if ready else theme.ACCENT, 0.4)
            theme.draw_text(surface, player["name"], 22, anchor="midleft",
                            pos=(rect.x + 18, rect.centery))
            theme.draw_text(surface, "pret" if ready else "en attente", 18,
                            theme.VALID if ready else theme.TEXT_DIM,
                            anchor="midright", pos=(rect.right - 18, rect.centery))
