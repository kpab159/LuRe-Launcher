"""Извлечение иконки из .exe файла (Windows) без внешних зависимостей.

Основной путь — чтение ресурса RT_GROUP_ICON из PE-файла (даёт иконки
до 256x256, включая встроенные PNG). Запасной путь — Shell API
(SHGetFileInfoW -> GetIconInfo -> GetDIBits).
PNG собирается вручную через zlib+struct: Pillow не требуется.
"""

import ctypes
import hashlib
import os
import struct
import zlib
from ctypes import wintypes

IS_WINDOWS = os.name == "nt"

# Путь абсолютный: он сохраняется в games.json, поэтому не должен зависеть
# от текущей директории, из которой запущен лаунчер.
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICONS_DIR = os.path.join(ROOT_DIR, "data", ".icons")

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# Иконки меньше этого размера растягивать в UI нельзя — будет мыло.
# Вместо этого собирается композитная обложка (размытый фон + иконка).
COMPOSE_MIN = 80
# Плашка обложки в UI — 200x120 CSS px; берём 2x запас под масштаб/Retina.
COVER_W, COVER_H = 400, 240
FG_SIZE = 200                  # размер иконки по центру композита
_BG = (26, 32, 43)             # blue_grey_900
_INV255 = 1 / 255


def is_auto_icon(cover: str) -> bool:
    """True, если обложка — ранее извлечённая нами иконка (её можно перезаписать)."""
    value = (cover or "").strip().replace("\\", "/").lower()
    return ".icons/" in value


def looks_like_exe(path: str) -> bool:
    value = (path or "").strip()
    return value.lower().endswith(".exe") and os.path.isfile(value)


def is_low_res_image(path: str) -> bool:
    """True, если PNG слишком маленький для обложки (его стоит пересобрать).

    Читает только IHDR (первые 24 байта), весь файл не грузит.
    Нужно для миграции: старые версии извлекали 32x32 и растягивали их в UI.
    """
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError:
        return False
    if len(head) < 24 or head[:8] != PNG_SIGNATURE:
        return False
    w, h = struct.unpack(">II", head[16:24])
    return min(w, h) < COMPOSE_MIN


# ============================================================
# PNG
# ============================================================

def _make_png(width: int, height: int, rgba_rows: list[bytes]) -> bytes:
    """Собирает PNG-файл из RGBA-строк (сверху вниз)."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw = b"".join(b"\x00" + row for row in rgba_rows)
    idat = zlib.compress(raw, 9)
    return (PNG_SIGNATURE
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", idat)
            + chunk(b"IEND", b""))


# ============================================================
# Основной путь: PE-ресурсы
# ============================================================

RT_ICON = 3
RT_GROUP_ICON = 14
LOAD_LIBRARY_AS_DATAFILE = 0x00000002


def _makeintresource(rid: int):
    # MAKEINTRESOURCEW: «указатель», числовое значение которого — id ресурса
    return wintypes.LPCWSTR(rid)


_kernel32 = None


def _win_api():
    """Объявляет сигнатуры kernel32 (иначе 64-битные HANDLE обрежутся до int)."""
    global _kernel32
    if _kernel32 is not None:
        return _kernel32
    k32 = ctypes.windll.kernel32
    k32.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE,
                                   wintypes.DWORD]
    k32.LoadLibraryExW.restype = wintypes.HMODULE
    k32.FreeLibrary.argtypes = [wintypes.HMODULE]
    k32.FreeLibrary.restype = wintypes.BOOL
    k32.FindResourceW.argtypes = [wintypes.HMODULE, wintypes.LPCWSTR,
                                  wintypes.LPCWSTR]
    k32.FindResourceW.restype = ctypes.c_void_p
    k32.LoadResource.argtypes = [wintypes.HMODULE, ctypes.c_void_p]
    k32.LoadResource.restype = ctypes.c_void_p
    k32.LockResource.argtypes = [ctypes.c_void_p]
    k32.LockResource.restype = ctypes.c_void_p
    k32.SizeofResource.argtypes = [wintypes.HMODULE, ctypes.c_void_p]
    k32.SizeofResource.restype = wintypes.DWORD
    _kernel32 = k32
    return k32


def _read_resource(kernel32, hmod, hres_info) -> bytes:
    size = kernel32.SizeofResource(hmod, hres_info)
    hres = kernel32.LoadResource(hmod, hres_info)
    ptr = kernel32.LockResource(hres)
    if not size or not ptr:
        return b""
    return ctypes.string_at(ptr, size)


def _dib_to_rows(raw: bytes, height: int) -> tuple[int, int, list[bytes]] | None:
    """Конвертирует DIB из ресурса RT_ICON (bottom-up) в RGBA-строки."""
    try:
        (hdr_size, bw, bh, planes, bpp) = struct.unpack_from("<IiiHH", raw, 0)
    except struct.error:
        return None
    if bw <= 0 or hdr_size < 40 or bpp not in (32, 24, 8, 4, 1):
        return None
    width = bw
    height = height or (abs(bh) // 2 if bh < 0 else abs(bh))
    if width <= 0 or height <= 0:
        return None

    pal_size = 4 * (1 << bpp) if bpp <= 8 else 0
    pixels_off = hdr_size + pal_size
    palette = raw[hdr_size:pixels_off] if pal_size else b""

    # AND-маска: 1 бит/пиксель, строки выровнены до 4 байт; XOR-данные bottom-up
    mask_stride = ((width + 31) // 32) * 4
    xor_stride = {32: width * 4,
                  24: (width * 3 + 3) & ~3,
                  8: (width + 3) & ~3,
                  4: (width + 7) // 8 * 4,
                  1: (width + 31) // 32 * 4}.get(bpp)
    if xor_stride is None:
        return None
    xor_size = xor_stride * height
    if len(raw) < pixels_off + xor_size:
        return None
    mask_off = pixels_off + xor_size
    has_mask = mask_off + height * mask_stride <= len(raw)

    rows = []
    for y in range(height - 1, -1, -1):  # bottom-up -> top-down
        line = raw[pixels_off + y * xor_stride: pixels_off + (y + 1) * xor_stride]
        rgba = bytearray(width * 4)
        if bpp == 32:
            rgba[0::4] = line[2::4]
            rgba[1::4] = line[1::4]
            rgba[2::4] = line[0::4]
            rgba[3::4] = line[3::4]
        elif bpp == 24:
            for x in range(width):
                rgba[x * 4:x * 4 + 3] = line[x * 3:x * 3 + 3][::-1]
                rgba[x * 4 + 3] = 255
        else:
            for x in range(width):
                if bpp == 8:
                    idx = line[x]
                elif bpp == 4:
                    idx = (line[x // 2] >> (4 * (1 - x % 2))) & 0xF
                else:  # 1bpp
                    idx = (line[x // 8] >> (7 - x % 8)) & 1
                base = idx * 4
                if base + 4 <= len(palette):
                    rgba[x * 4:x * 4 + 3] = palette[base:base + 3]
                rgba[x * 4 + 3] = 255
        if has_mask:
            for x in range(width):
                if raw[mask_off + y * mask_stride + x // 8] & (0x80 >> (x % 8)):
                    rgba[x * 4 + 3] = 0
        rows.append(bytes(rgba))
    return (width, height, rows)


def _icon_from_resources(exe_path: str):
    """Наибольшая иконка из ресурсов PE.

    Возвращает ("png", bytes) для встроенного PNG или
    ("rgba", w, h, rows) для DIB-иконки, иначе None.
    """
    kernel32 = _win_api()
    hmod = kernel32.LoadLibraryExW(exe_path, None, LOAD_LIBRARY_AS_DATAFILE)
    if not hmod:
        return None
    try:
        group = None
        for rid in range(1, 17):  # обычно group-иконка имеет маленький id
            group = kernel32.FindResourceW(hmod, _makeintresource(rid),
                                           _makeintresource(RT_GROUP_ICON))
            if group:
                break
        if not group:
            return None

        data = _read_resource(kernel32, hmod, group)
        if len(data) < 6:
            return None
        _, itype, count = struct.unpack_from("<HHH", data, 0)
        if itype != 1 or count < 1:
            return None

        best = None  # ((quality, площадь, bpp), result)
        for i in range(count):
            off = 6 + 14 * i
            if off + 14 > len(data):
                break
            # ICONDIRENTRY = 14 байт: w, h, colorCount, reserved,
            # planes(H), bitCount(H), bytesInRes(I), id(H)
            (w, h, _cc, _res, planes, bpp, _bytes_in_res, iid) = \
                struct.unpack_from("<BBBBHHIH", data, off)
            w = 256 if w == 0 else w
            h = 256 if h == 0 else h

            hres = kernel32.FindResourceW(hmod, _makeintresource(iid),
                                          _makeintresource(RT_ICON))
            if not hres:
                continue
            raw = _read_resource(kernel32, hmod, hres)
            if not raw:
                continue

            if raw[:8] == PNG_SIGNATURE:
                # Встроенный PNG (обычно 256x256) — используем как есть
                result, quality = ("png", raw), 2
            else:
                rows = _dib_to_rows(raw, h)
                result = ("rgba",) + rows if rows else None
                quality = 1 if bpp == 32 else 0
            if not result:
                continue

            score = (quality, w * h, bpp)
            if best is None or score > best[0]:
                best = (score, result)
        return best[1] if best else None
    finally:
        kernel32.FreeLibrary(hmod)


# ============================================================
# Запасной путь: Shell API (обычно 32x32)
# ============================================================

class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wintypes.LONG),
        ("bmWidth", wintypes.LONG),
        ("bmHeight", wintypes.LONG),
        ("bmWidthBytes", wintypes.LONG),
        ("bmPlanes", wintypes.WORD),
        ("bmBitsPixel", wintypes.WORD),
        ("bmBits", wintypes.LPVOID),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER)]


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", wintypes.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", wintypes.DWORD),
        ("szDisplayName", wintypes.WCHAR * 260),
        ("szTypeName", wintypes.WCHAR * 80),
    ]


SHGFI_ICON = 0x100
SHGFI_LARGEICON = 0x0

if IS_WINDOWS:
    gdi32 = ctypes.windll.gdi32
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32

    # Без явных сигнатур 64-битные HANDLE/HDC/указатели обрежутся до int.
    gdi32.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    gdi32.GetObjectW.restype = ctypes.c_int
    gdi32.GetDIBits.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p,
                                wintypes.UINT]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteObject.restype = wintypes.BOOL

    user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.c_void_p]
    user32.GetIconInfo.restype = wintypes.BOOL
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    user32.GetDC.argtypes = [ctypes.c_void_p]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [ctypes.c_void_p, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int

    shell32.SHGetFileInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_void_p, ctypes.c_uint,
                                       wintypes.UINT]
    shell32.SHGetFileInfoW.restype = ctypes.c_size_t


def _icon_to_rows(hicon) -> tuple[int, int, list[bytes]] | None:
    """Рендерит HICON в RGBA-строки (top-down)."""
    info = ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(info)):
        return None

    try:
        if not info.hbmColor:
            return None

        bmp = BITMAP()
        if not gdi32.GetObjectW(info.hbmColor,
                                ctypes.sizeof(BITMAP), ctypes.byref(bmp)):
            return None

        width, height = bmp.bmWidth, bmp.bmHeight
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height   # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0    # BI_RGB

        buf = ctypes.create_string_buffer(width * height * 4)
        hdc = user32.GetDC(0)
        try:
            got = gdi32.GetDIBits(hdc, info.hbmColor, 0, height, buf,
                                  ctypes.byref(bmi), 0)
        finally:
            user32.ReleaseDC(0, hdc)
        if got != height:
            return None

        stride = width * 4
        rows = []
        for y in range(height):
            line = buf.raw[y * stride:(y + 1) * stride]
            rgba = bytearray(len(line))
            rgba[0::4] = line[2::4]   # R <- B
            rgba[1::4] = line[1::4]   # G
            rgba[2::4] = line[0::4]   # B <- R
            rgba[3::4] = line[3::4]   # A
            rows.append(bytes(rgba))
        return (width, height, rows)
    finally:
        if info.hbmColor:
            gdi32.DeleteObject(info.hbmColor)
        if info.hbmMask:
            gdi32.DeleteObject(info.hbmMask)


def _icon_from_shell(exe_path: str):
    """Запасной вариант: значок из Shell API (обычно 32x32)."""
    shfi = SHFILEINFOW()
    res = shell32.SHGetFileInfoW(
        exe_path, 0, ctypes.byref(shfi), ctypes.sizeof(shfi),
        SHGFI_ICON | SHGFI_LARGEICON
    )
    if not res or not shfi.hIcon:
        return None
    try:
        rows = _icon_to_rows(shfi.hIcon)
    finally:
        user32.DestroyIcon(shfi.hIcon)
    return ("rgba",) + rows if rows else None


# ============================================================
# Публичный API
# ============================================================

def extract_exe_icon(exe_path: str, cache_dir: str = ICONS_DIR) -> str:
    """Извлекает иконку .exe и сохраняет её как PNG.

    Возвращает путь к PNG либо пустую строку, если извлечь не удалось.
    Результат кэшируется по размеру и mtime исходника: если exe не менялся,
    повторно иконка не извлекается.
    """
    if not IS_WINDOWS or not exe_path or not os.path.isfile(exe_path):
        return ""

    exe_path = os.path.abspath(exe_path)
    try:
        st = os.stat(exe_path)
        name = os.path.splitext(os.path.basename(exe_path))[0]
        digest = hashlib.sha1(exe_path.lower().encode("utf-8")).hexdigest()[:10]
        out_dir = os.path.join(cache_dir, digest[:2])
        os.makedirs(out_dir, exist_ok=True)
        icon_path = os.path.join(out_dir,
                                 f"{name}_{digest}_{st.st_size}_{int(st.st_mtime)}.png")

        if os.path.isfile(icon_path):
            return icon_path

        # Убираем устаревшие варианты кэша именно этого файла
        prefix = f"{name}_{digest}_"
        for f in os.listdir(out_dir):
            if f.startswith(prefix):
                try:
                    os.remove(os.path.join(out_dir, f))
                except OSError:
                    pass

        got = _icon_from_resources(exe_path) or _icon_from_shell(exe_path)
        if not got:
            return ""

        if got[0] == "png":
            # Встроенный PNG из ресурсов — обычно 256x256, используем как есть.
            png = got[1]
        else:
            _kind, w, h, rows = got
            if min(w, h) < COMPOSE_MIN:
                # Иконка маленькая: растягивать её на всю плашку нельзя —
                # будет мыло. Собираем обложку: размытый фон + иконка по центру.
                png = _compose_cover(w, h, rows)
            else:
                png = _make_png(w, h, rows)

        with open(icon_path, "wb") as f:
            f.write(png)
        return icon_path
    except OSError:
        return ""


# ============================================================
# Композитная обложка для маленьких иконок
# ============================================================

def _compose_cover(w: int, h: int, rows: list[bytes]) -> bytes:
    """Композит: размытый фон из иконки на 400×240 + иконка по центру."""
    # 1. Flatten RGBA → RGB с alpha compositing на тёмный фон
    rgba_flat = b"".join(rows)
    alpha = rgba_flat[3::4]
    rgb = bytearray(w * h * 3)
    for c in range(3):
        src_c = rgba_flat[c::4]
        out_c = bytearray(w * h)
        for i in range(w * h):
            bg = _BG[c]
            out_c[i] = int(bg + (src_c[i] - bg) * alpha[i] * _INV255)
        rgb[c::3] = out_c

    # 2. Bilinear upscale RGB w×h → 400×240: увеличение маленького исходника
    #    само по себе даёт эффект размытия (blur-подложка).
    bg = _bilinear(bytes(rgb), w, h, COVER_W, COVER_H, 3)

    # 3. Bilinear upscale RGBA w×h → FG_SIZE×FG_SIZE (сама иконка)
    fg = _bilinear(rgba_flat, w, h, FG_SIZE, FG_SIZE, 4)

    # 4. Alpha composite fg поверх bg, по центру
    ox, oy = (COVER_W - FG_SIZE) // 2, (COVER_H - FG_SIZE) // 2
    dst = bytearray(COVER_W * COVER_H * 4)
    for y in range(COVER_H):
        src_o = y * COVER_W * 3
        dst_o = y * COVER_W * 4
        for x in range(COVER_W):
            i3 = src_o + x * 3
            i4 = dst_o + x * 4
            dst[i4] = bg[i3]
            dst[i4 + 1] = bg[i3 + 1]
            dst[i4 + 2] = bg[i3 + 2]
            dst[i4 + 3] = 255

    for y in range(FG_SIZE):
        dy = oy + y
        if dy >= COVER_H:
            break
        row_f = y * FG_SIZE * 4
        row_d = dy * COVER_W * 4
        for x in range(FG_SIZE):
            dx = ox + x
            if dx >= COVER_W:
                break
            a = fg[row_f + x * 4 + 3] * _INV255
            if a <= 0:
                continue
            o = row_d + dx * 4
            f = row_f + x * 4
            for c in range(3):
                dst[o + c] = int(dst[o + c] * (1 - a) + fg[f + c] * a)

    # 5. Encode RGBA → PNG
    return _make_png(COVER_W, COVER_H,
                     [bytes(dst[y * COVER_W * 4:(y + 1) * COVER_W * 4])
                      for y in range(COVER_H)])


def _bilinear(src: bytes, w: int, h: int, nw: int, nh: int, ch: int) -> bytes:
    """Билинейная интерполяция flat-буфера с ch каналами (top-down)."""
    out = bytearray(nw * nh * ch)
    x_ratio = (w - 1) / (nw - 1) if nw > 1 else 0.0
    y_ratio = (h - 1) / (nh - 1) if nh > 1 else 0.0
    for y in range(nh):
        fy = y * y_ratio
        y0 = min(int(fy), h - 1)
        y1 = min(y0 + 1, h - 1)
        wy = fy - y0
        wy0 = 1 - wy
        row0 = y0 * w * ch
        row1 = y1 * w * ch
        base = y * nw * ch
        for x in range(nw):
            fx = x * x_ratio
            x0 = min(int(fx), w - 1)
            x1 = min(x0 + 1, w - 1)
            wx = fx - x0
            wx0 = 1 - wx
            i00 = (row0 + x0 * ch)
            i01 = (row0 + x1 * ch)
            i10 = (row1 + x0 * ch)
            i11 = (row1 + x1 * ch)
            o = base + x * ch
            for c in range(ch):
                top = src[i00 + c] * wx0 + src[i01 + c] * wx
                bot = src[i10 + c] * wx0 + src[i11 + c] * wx
                v = int(top * wy0 + bot * wy)
                out[o + c] = 0 if v < 0 else (255 if v > 255 else v)
    return bytes(out)
