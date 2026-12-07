class Scene:
    """Une scene = un ecran. pos = coordonnees dans l'espace des menus,
    ou None pour un ecran sans position (jeu, resultats) : fondu."""

    pos = None
    name = ""

    def __init__(self, manager):
        self.manager = manager
        self.state = manager.state

    def on_enter(self):
        pass

    def on_exit(self):
        pass

    def handle_event(self, event):
        pass

    def update(self, dt):
        pass

    def draw(self, surface):
        pass
