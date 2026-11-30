import threading

from generation.pipeline import build_level


class LevelJob:
    """Poll .done each frame, then read .level or .error."""

    def __init__(self, path, difficulty, audio_hash):
        self.level = None
        self.error = None
        self.done = False
        self._thread = threading.Thread(
            target=self._run, args=(path, difficulty, audio_hash), daemon=True
        )
        self._thread.start()

    def _run(self, path, difficulty, audio_hash):
        try:
            self.level = build_level(path, difficulty, audio_hash)
        except Exception as error:
            self.error = error
        self.done = True
