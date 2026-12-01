import json
import os
from pathlib import Path
from typing import List
from .game import Game


class Storage:
    """Хранилище игр в JSON-файле."""

    def __init__(self, filepath: str = "data/games.json"):
        self.filepath = Path(filepath)
        self.filepath.parent.mkdir(parents=True, exist_ok=True)
        if not self.filepath.exists():
            self._save([])

    def _load_raw(self) -> list:
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, FileNotFoundError):
            return []

    def _save(self, data: list) -> None:
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_games(self) -> List[Game]:
        return [Game.from_dict(g) for g in self._load_raw()]

    def save_games(self, games: List[Game]) -> None:
        self._save([g.to_dict() for g in games])

    def load_settings(self) -> dict:
        settings_path = self.filepath.parent / "settings.json"
        if not settings_path.exists():
            return {}
        try:
            with open(settings_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError:
            return {}

    def save_settings(self, settings: dict) -> None:
        settings_path = self.filepath.parent / "settings.json"
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)