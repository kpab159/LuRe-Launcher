import os
import platform
import subprocess
from datetime import datetime
from typing import List, Optional

from .game import Game
from .storage import Storage
from .exe_icon import extract_exe_icon, is_auto_icon, is_low_res_image


class GameManager:
    """Бизнес-логика лаунчера."""

    def __init__(self, storage: Optional[Storage] = None):
        self.storage = storage or Storage()
        self.games: List[Game] = self.storage.load_games()
        self.fill_missing_covers()

    def fill_missing_covers(self) -> None:
        """Ставит иконку .exe обложкой там, где своей обложки ещё нет.

        Заодно пересобирает устаревшие авто-обложки: кэш удалён или иконка
        слишком маленькая (старая версия извлекала 32x32 и растягивала её).
        """
        changed = False
        for game in self.games:
            if not game.path or (game.cover and not is_auto_icon(game.cover)):
                continue
            stale = (not game.cover or not os.path.isfile(game.cover)
                     or is_low_res_image(game.cover))
            if not stale:
                continue
            icon = extract_exe_icon(game.path)
            if icon and icon != game.cover:
                game.cover = icon
                changed = True
        if changed:
            self._persist()

    # ---------- CRUD ----------
    def add_game(self, game: Game) -> None:
        self.games.append(game)
        self._persist()

    def update_game(self, game_id: str, **kwargs) -> None:
        game = self.get_game(game_id)
        if not game:
            return
        for k, v in kwargs.items():
            if hasattr(game, k):
                setattr(game, k, v)
        self._persist()

    def remove_game(self, game_id: str) -> None:
        self.games = [g for g in self.games if g.id != game_id]
        self._persist()

    def get_game(self, game_id: str) -> Optional[Game]:
        return next((g for g in self.games if g.id == game_id), None)

    # ---------- Поиск ----------
    def search(self, query: str) -> List[Game]:
        q = query.strip().lower()
        if not q:
            return self.games
        return [g for g in self.games if q in g.name.lower()
                or q in g.genre.lower()]

    # ---------- Запуск ----------
    def launch_game(self, game_id: str) -> tuple[bool, str]:
        """Возвращает (успех, сообщение)."""
        game = self.get_game(game_id)
        if not game:
            return False, "Игра не найдена"
        if not os.path.exists(game.path):
            return False, f"Файл не найден:\n{game.path}"
        try:
            system = platform.system()
            if system == "Windows":
                os.startfile(game.path)  # type: ignore
            elif system == "Darwin":
                subprocess.Popen(["open", game.path])
            else:
                subprocess.Popen(["xdg-open", game.path])

            game.last_played = datetime.now().strftime("%Y-%m-%d %H:%M")
            game.play_count += 1
            self._persist()
            return True, f"Запуск: {game.name}"
        except Exception as e:
            return False, f"Ошибка запуска: {e}"

    def get_wallpaper(self) -> str:
        settings = self.storage.load_settings()
        return settings.get("wallpaper", "")

    def set_wallpaper(self, path: str) -> None:
        settings = self.storage.load_settings()
        settings["wallpaper"] = path
        self.storage.save_settings(settings)

    def _persist(self) -> None:
        self.storage.save_games(self.games)