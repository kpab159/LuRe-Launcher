from dataclasses import dataclass, field, asdict
from typing import Optional
import uuid


@dataclass
class Game:
    """Модель игры."""
    name: str
    path: str
    description: str = ""
    cover: str = ""                    # путь к обложке
    genre: str = "Другое"
    last_played: Optional[str] = None
    play_count: int = 0
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Game":
        # защита от лишних ключей в JSON
        allowed = {f: data[f] for f in data if f in cls.__dataclass_fields__}
        return cls(**allowed)
