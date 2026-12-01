import base64
from pathlib import Path

# Путь -> (mtime, base64). Повторное чтение одного и того же файла
# при каждой перерисовке сетки нам не нужен.
_cache: dict[str, tuple[float, str]] = {}


def image_src(path_or_url: str) -> str | None:
    """Возвращает значение для ft.Image(src=...) либо None, если картинки нет.

    Flet 1.1.4 не грузит локальные файлы по пути или через file://,
    поэтому файл читаем целиком и отдаём base64. HTTP(S)-URL возвращаем как есть.
    """
    value = (path_or_url or "").strip()
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return value

    img = Path(value)
    try:
        if not img.is_file():
            return None
        mtime = img.stat().st_mtime
        key = str(img.resolve())
        cached = _cache.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
        encoded = base64.b64encode(img.read_bytes()).decode("ascii")
    except OSError:
        return None

    _cache[key] = (mtime, encoded)
    return encoded
