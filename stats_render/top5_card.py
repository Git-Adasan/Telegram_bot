"""Карточка «TOP-5 популярных книг» Adasan Library (Pillow, без ИИ-генерации).

Все цифры и обложки приходят из бота: открытия — book_stats, лайки — book_ratings,
обложки — фото постов канала, скачанные в covers/cache/<photo_message_id>.jpg.
Рисуем в SS раз крупнее базовой сетки и уменьшаем LANCZOS-ом: так края и текст
получаются сглаженными.
"""
from __future__ import annotations

import io
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
COVER_CACHE = BASE_DIR / "covers" / "cache"
FONT_DIR = BASE_DIR / "fonts"

# Логотип: тёмный «Dr. Wolf» подходит к тёмному фону; запасной — светлая эмблема.
LOGO_SOURCES = (
    (BASE_DIR / "adasan.jpg", (290, 40, 1010, 760)),       # голова и халат волка
    (BASE_DIR / "assets" / "adasan_avatar.jpg", None),
)

# Шрифты: если в fonts/ положить Manrope/Inter/Montserrat, они подхватятся сами.
_FONT_CANDIDATES = {
    "bold": ("Manrope-ExtraBold.ttf", "Manrope-Bold.ttf", "Inter-Bold.ttf",
             "Montserrat-Bold.ttf", "DejaVuSans-Bold.ttf"),
    "semi": ("Manrope-SemiBold.ttf", "Inter-SemiBold.ttf", "Montserrat-SemiBold.ttf",
             "DejaVuSans-Bold.ttf"),
    "regular": ("Manrope-Medium.ttf", "Inter-Medium.ttf", "Inter-Regular.ttf",
                "Montserrat-Medium.ttf", "DejaVuSans.ttf"),
}

SS = 2                 # во сколько раз рисуем крупнее базовой сетки
OUT_SCALE = 1.5        # итоговый размер = базовая сетка × 1.5 (1950 px по ширине)
W = 1300               # ширина базовой сетки
MARGIN = 40

# Палитра Adasan
NAVY = (6, 21, 43)
NAVY_DEEP = (3, 10, 24)
WHITE = (244, 248, 255)
MUTED = (150, 172, 205)
CYAN = (64, 190, 255)
BLUE = (52, 128, 255)
HEART = (255, 72, 108)
GOLD = (255, 198, 82)

# Хэштеги канала (часто с опечатками) → название предмета для бейджа.
_TAG_STEMS = (
    ("патан", "Патологическая анатомия"), ("патолог", "Патологическая анатомия"),
    ("патф", "Патофизиология"), ("топ", "Топографическая анатомия"),
    ("оператив", "Оперативная хирургия"), ("анат", "Анатомия"),
    ("гист", "Гистология"), ("эмбрио", "Эмбриология"), ("физио", "Физиология"),
    ("биохим", "Биохимия"), ("бх", "Биохимия"), ("биофиз", "Биофизика"),
    ("фарм", "Фармакология"), ("стом", "Стоматология"), ("стмо", "Стоматология"),
    ("эпид", "Эпидемиология"), ("эпдем", "Эпидемиология"), ("хирург", "Хирургия"),
    ("генет", "Генетика"), ("иммун", "Иммунология"), ("микроб", "Микробиология"),
    ("ішкі", "Ішкі аурулар"), ("пропед", "Пропедевтика"), ("продев", "Пропедевтика"),
    ("кардио", "Кардиология"), ("тарих", "Тарих"), ("гинек", "Гинекология"),
    ("акуш", "Акушерство"), ("психол", "Психология"), ("неотлож", "Неотложная помощь"),
    ("молекул", "Молекулярная биология"), ("социол", "Социология"),
)
_SUBJECT_FULL = {
    "gistologiya": "Гистология", "anatomiya": "Анатомия", "biohimiya": "Биохимия",
    "fiziologiya": "Физиология", "ishki": "Пропедевтика", "patfiz": "Патофизиология",
    "patanat": "Патологическая анатомия", "toanat": "Топографическая анатомия",
    "farmakologiya": "Фармакология", "mikrobiologiya": "Микробиология",
    "genetika": "Генетика", "biofizika": "Биофизика", "tarih": "Тарих",
    "hirurgiya": "Хирургия", "stomatologiya": "Стоматология",
}


def subject_label(caption: str | None, subject_code: str | None) -> str:
    """Название предмета: сначала хэштег поста, потом раздел каталога."""
    for tag in re.findall(r"#(\w+)", caption or ""):
        low = tag.lower()
        for stem, name in _TAG_STEMS:
            if low.startswith(stem):
                return name
    return _SUBJECT_FULL.get(subject_code or "", "Медицина")


# ---------------------------------------------------------------- утилиты
def S(v: float) -> int:
    return int(round(v * SS))


_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _font(kind: str, size: float):
    key = (kind, S(size))
    if key not in _font_cache:
        for name in _FONT_CANDIDATES[kind]:
            path = FONT_DIR / name
            if path.is_file():
                _font_cache[key] = ImageFont.truetype(str(path), key[1])
                break
        else:
            _font_cache[key] = ImageFont.load_default(key[1])
    return _font_cache[key]


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _rgba(c, a):
    return (c[0], c[1], c[2], int(a))


def _vgradient(size, top, bottom):
    """Вертикальный градиент RGBA (цвета с альфой)."""
    w, h = size
    strip = Image.new("RGBA", (1, 256))
    for i in range(256):
        t = i / 255
        strip.putpixel((0, i), tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(4)))
    return strip.resize((max(1, w), max(1, h)), Image.Resampling.BICUBIC)


def _hgradient(size, left, right):
    w, h = size
    strip = Image.new("RGBA", (256, 1))
    for i in range(256):
        t = i / 255
        strip.putpixel((i, 0), tuple(int(left[k] + (right[k] - left[k]) * t) for k in range(4)))
    return strip.resize((max(1, w), max(1, h)), Image.Resampling.BICUBIC)


def _rr_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius, fill=255)
    return m


def _blurred(img: Image.Image, box, blur, draw_fn):
    """Рисует draw_fn(draw, ox, oy) на отдельном слое вокруг box, размывает и кладёт на img.
    Слой ограничен box + запас, поэтому размытие дешёвое."""
    pad = int(blur * 3) + 2
    x0, y0, x1, y1 = (int(v) for v in box)
    x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
    x1, y1 = min(img.width, x1 + pad), min(img.height, y1 + pad)
    if x1 <= x0 or y1 <= y0:
        return
    layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer), -x0, -y0)
    if blur:
        layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.alpha_composite(layer, (x0, y0))


def _text_w(text, font):
    return font.getlength(text)


def _wrap(text, font, max_w, max_lines, split_words=True):
    """Переносит по словам; слишком длинное слово режется по буквам.
    Возвращает (строки, влезло_ли_всё)."""
    words = text.split()
    lines, cur = [], ""
    i = 0
    while i < len(words):
        w = words[i]
        trial = (cur + " " + w).strip()
        if _text_w(trial, font) <= max_w:
            cur, i = trial, i + 1
            continue
        if not cur:                                  # одно слово шире строки
            if not split_words:
                return [w], False
            cut = len(w)
            while cut > 1 and _text_w(w[:cut] + "-", font) > max_w:
                cut -= 1
            lines.append(w[:cut] + "-")
            words[i] = w[cut:]
        else:
            lines.append(cur)
            cur = ""
        if len(lines) == max_lines:
            break
    if cur and len(lines) < max_lines:
        lines.append(cur)
        cur = ""
    fits = i >= len(words) and not cur
    if not fits and lines:
        last = lines[-1].rstrip("-")
        while last and _text_w(last + "…", font) > max_w:
            last = last[:-1]
        lines[-1] = last.rstrip(" ,.;:-") + "…"
    return lines, fits


def _fit_title(text, kind, max_size, min_size, max_w, max_h, max_lines, leading=1.16):
    """Самый крупный кегль, при котором название целиком влезает в рамку."""
    for split in (False, True):                       # сначала без переноса слов по слогам
        size = max_size
        while size >= min_size:
            font = _font(kind, size)
            lines, fits = _wrap(text, font, max_w, max_lines, split)
            if fits and len(lines) * S(size) * leading <= max_h:
                return font, size, lines
            size -= 1
    font = _font(kind, min_size)
    allowed = max(1, min(max_lines, int(max_h // (S(min_size) * leading))))
    lines, _ = _wrap(text, font, max_w, allowed)
    return font, min_size, lines


def _plural(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _num(n):
    return f"{int(n):,}".replace(",", " ")


def _compact(n):
    n = int(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if n >= 10_000:
        return f"{n / 1000:.1f}".rstrip("0").rstrip(".") + "K"
    return _num(n)


# ---------------------------------------------------------------- иконки
def _icon_eye(d, cx, cy, size, color):
    w, h = size, size * 0.62
    pts_top, pts_bot = [], []
    for i in range(31):
        t = -1 + 2 * i / 30
        x = cx + t * w / 2
        dy = (1 - t * t) * h / 2
        pts_top.append((x, cy - dy))
        pts_bot.append((x, cy + dy))
    d.line(pts_top, fill=color, width=max(2, int(size * 0.11)), joint="curve")
    d.line(pts_bot, fill=color, width=max(2, int(size * 0.11)), joint="curve")
    r = h * 0.36
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
    r2 = r * 0.38
    d.ellipse((cx - r2 + r * 0.25, cy - r2 - r * 0.25, cx + r2 + r * 0.25, cy + r2 - r * 0.25),
              fill=(10, 30, 60, 255))


def _icon_heart(d, cx, cy, size, color):
    pts = []
    for i in range(80):
        t = 2 * math.pi * i / 80
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * size / 34, cy - y * size / 34 - size * 0.04))
    d.polygon(pts, fill=color)


def _icon_book(d, cx, cy, size, color):
    w, h = size, size * 0.72
    lw = max(2, int(size * 0.07))
    for side in (-1, 1):
        outer = cx + side * w / 2
        d.polygon([(cx, cy - h / 2 + h * 0.1), (outer, cy - h / 2), (outer, cy + h / 2 - h * 0.1),
                   (cx, cy + h / 2)], outline=color, width=lw)
        for k in (0.28, 0.5, 0.72):
            y = cy - h / 2 + h * k
            d.line((cx + side * w * 0.12, y + h * 0.05, cx + side * w * 0.38, y), fill=color, width=max(1, lw // 2))


def _icon_plane(d, cx, cy, size, color):
    s = size / 2
    d.polygon([(cx - s, cy - s * 0.05), (cx + s, cy - s * 0.75), (cx + s * 0.55, cy + s * 0.8),
               (cx + s * 0.05, cy + s * 0.25), (cx - s * 0.1, cy + s * 0.7), (cx - s * 0.18, cy + s * 0.12)],
              fill=color)
    d.line((cx - s * 0.18, cy + s * 0.12, cx + s * 0.75, cy - s * 0.55), fill=(8, 24, 50, 255),
           width=max(1, int(size * 0.06)))


def _icon_med(d, cx, cy, size, color):
    """Значок предмета: кольцо с медицинским крестом."""
    r = size / 2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=max(2, int(size * 0.09)))
    a, b = size * 0.11, size * 0.27
    d.rectangle((cx - a, cy - b, cx + a, cy + b), fill=color)
    d.rectangle((cx - b, cy - a, cx + b, cy + a), fill=color)


# ---------------------------------------------------------------- элементы
def _background(w, h):
    img = Image.new("RGBA", (w, h), NAVY + (255,))
    img.alpha_composite(_vgradient((w, h), NAVY + (255,), NAVY_DEEP + (255,)))
    # Световые пятна: рисуем в 1/8 размера и растягиваем — дёшево и очень мягко.
    k = 8
    glow = Image.new("RGBA", (w // k, h // k), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for (fx, fy, fr, col, a) in (
        (0.86, 0.06, 0.34, (40, 110, 255), 90),
        (0.10, 0.03, 0.20, (0, 170, 255), 60),
        (0.12, 0.55, 0.30, (20, 70, 200), 60),
        (0.80, 0.70, 0.32, (30, 80, 220), 55),
        (0.50, 0.98, 0.40, (0, 140, 255), 40),
    ):
        cx, cy, r = fx * w / k, fy * h / k, fr * w / k
        gd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col + (a,))
    glow = glow.filter(ImageFilter.GaussianBlur(w / k * 0.09)).resize((w, h), Image.Resampling.BICUBIC)
    img.alpha_composite(glow)
    # Едва заметная точечная сетка — фактура «цифрового» интерфейса.
    dots = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    step, r = S(26), max(1, S(1.1))
    for y in range(step // 2, h, step):
        for x in range(step // 2, w, step):
            dd.ellipse((x - r, y - r, x + r, y + r), fill=(120, 170, 255, 9))
    img.alpha_composite(dots)
    # Виньетка по краям.
    vig = Image.new("L", (w // k, h // k), 0)
    ImageDraw.Draw(vig).rectangle((0, 0, w // k, h // k), outline=200, width=max(2, w // k // 25))
    vig = vig.filter(ImageFilter.GaussianBlur(w / k * 0.05)).resize((w, h), Image.Resampling.BICUBIC)
    img.alpha_composite(Image.composite(Image.new("RGBA", (w, h), (0, 4, 12, 170)),
                                        Image.new("RGBA", (w, h), (0, 0, 0, 0)), vig))
    return img


def _glass_panel(img, box, radius, accent, glow=0.5, fill_top=(26, 50, 96, 205),
                 fill_bottom=(9, 22, 50, 220), border_alpha=150):
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h = x1 - x0, y1 - y0
    # тень
    _blurred(img, (x0, y0 + S(14), x1, y1 + S(14)), S(18), lambda d, ox, oy: d.rounded_rectangle(
        (x0 + ox, y0 + S(14) + oy, x1 + ox, y1 + S(14) + oy), radius, fill=(0, 0, 0, 130)))
    # внешнее свечение рамки
    if glow:
        _blurred(img, box, S(9), lambda d, ox, oy: d.rounded_rectangle(
            (x0 + ox, y0 + oy, x1 + ox, y1 + oy), radius, outline=_rgba(accent, 255 * glow), width=S(4)))
    # стеклянная заливка + блик сверху
    mask = _rr_mask((w, h), radius)
    body = _vgradient((w, h), fill_top, fill_bottom)
    shine = _vgradient((w, h // 2), (255, 255, 255, 22), (255, 255, 255, 0))
    body.alpha_composite(shine)
    clear = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.alpha_composite(Image.composite(body, clear, mask), (x0, y0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, radius, outline=_rgba(accent, border_alpha), width=S(1.6))
    d.rounded_rectangle((x0 + S(2), y0 + S(2), x1 - S(2), y1 - S(2)), radius - S(2),
                        outline=(255, 255, 255, 18), width=S(1))


def _load_cover(entry) -> Image.Image | None:
    candidates = []
    if entry.get("cover_path"):
        candidates.append(Path(entry["cover_path"]))
    cid = entry.get("cover_message_id")
    if cid:
        candidates += [COVER_CACHE / f"{cid}.{ext}" for ext in ("jpg", "png", "webp")]
    for p in candidates:
        if p.is_file():
            try:
                with Image.open(p) as src:
                    return src.convert("RGB")
            except Exception:
                continue
    return None


def _placeholder_cover(w, h, subject):
    """Нейтральная заглушка, явно не обложка книги: для постов без фото."""
    ph = _vgradient((w, h), (30, 56, 104, 255), (12, 26, 58, 255)).convert("RGB")
    d = ImageDraw.Draw(ph)
    d.rectangle((0, 0, int(w * 0.07), h), fill=(10, 22, 48))
    _icon_book(d, w / 2, h * 0.4, w * 0.36, (110, 170, 255))
    f = _font("semi", max(9, w / SS * 0.085))
    d.text((w / 2, h * 0.62), "НЕТ ОБЛОЖКИ", font=f, fill=(150, 180, 220), anchor="mm")
    f2 = _font("regular", max(8, w / SS * 0.07))
    d.text((w / 2, h * 0.70), subject[:18], font=f2, fill=(110, 140, 185), anchor="mm")
    return ph


def _draw_cover(img, entry, subject, box):
    """Обложка вписывается в box без обрезки и растяжения, прижата к низу по центру."""
    bx, by, bw, bh = box
    src = _load_cover(entry)
    if src is None:
        ratio = 0.7
        src = None
    else:
        ratio = src.width / src.height
    w = bw
    h = int(w / ratio)
    if h > bh:
        h = bh
        w = int(h * ratio)
    x = int(bx + (bw - w) / 2)
    y = int(by + (bh - h) / 2)
    cover = _placeholder_cover(w, h, subject) if src is None else src.resize((w, h), Image.Resampling.LANCZOS)
    rad = S(7)
    # тень
    _blurred(img, (x, y, x + w, y + h), S(14), lambda d, ox, oy: d.rounded_rectangle(
        (x + ox + S(6), y + oy + S(14), x + w + ox + S(6), y + h + oy + S(14)), rad, fill=(0, 0, 0, 200)))
    d = ImageDraw.Draw(img)
    # «страницы» книги справа
    d.rounded_rectangle((x + S(4), y + S(3), x + w + S(5), y + h - S(3)), rad, fill=(214, 218, 226, 255))
    d.line((x + w + S(2), y + S(8), x + w + S(2), y + h - S(8)), fill=(170, 176, 190, 255), width=S(1))
    img.paste(cover, (x, y), _rr_mask((w, h), rad))
    # корешок: лёгкая тень у левого края и блик, текст обложки не перекрывают
    spine = _hgradient((max(2, int(w * 0.06)), h), (0, 0, 0, 70), (0, 0, 0, 0))
    gloss = _hgradient((max(2, int(w * 0.03)), h), (255, 255, 255, 0), (255, 255, 255, 35))
    sm = _rr_mask((w, h), rad).crop((0, 0, spine.width, h))
    img.alpha_composite(Image.composite(spine, Image.new("RGBA", spine.size), sm), (x, y))
    img.alpha_composite(gloss, (x + spine.width, y))
    ImageDraw.Draw(img).rounded_rectangle((x, y, x + w, y + h), rad, outline=(255, 255, 255, 40), width=S(1))
    return x, y, w, h


def _badge(img, x, y, text, height, max_w):
    d = ImageDraw.Draw(img)
    size = height * 0.42 / SS
    font = _font("semi", size)
    icon = height * 0.5
    pad = height * 0.42
    while size > 9 and pad * 2 + icon + height * 0.28 + _text_w(text, font) > max_w:
        size -= 0.5
        font = _font("semi", size)
    label = text
    while _text_w(label, font) + pad * 2 + icon + height * 0.28 > max_w and len(label) > 3:
        label = label[:-2].rstrip() + "…" if not label.endswith("…") else label[:-2] + "…"
    w = pad * 2 + icon + height * 0.28 + _text_w(label, font)
    box = (x, y, x + w, y + height)
    d.rounded_rectangle(box, height / 2, fill=(14, 40, 84, 230), outline=_rgba(CYAN, 120), width=S(1.2))
    _icon_med(d, x + pad + icon / 2, y + height / 2, icon, (140, 215, 255, 255))
    d.text((x + pad + icon + height * 0.28, y + height / 2), label, font=font, fill=(205, 235, 255, 255),
           anchor="lm")
    return w


def _stat_icon(img, kind, cx, cy, size):
    d = ImageDraw.Draw(img)
    if kind == "eye":
        _icon_eye(d, cx, cy, size, _rgba((110, 200, 255), 255))
    elif kind == "heart":
        _icon_heart(d, cx, cy, size, _rgba(HEART, 255))
    else:                                                   # просмотры поста в канале
        _icon_plane(d, cx, cy, size * 0.92, _rgba((120, 205, 255), 255))


def _stat(img, x, y, w, kind, num, label, num_size, lab_size, icon_size, compact=False):
    """Число и подпись. Обычно иконка слева от столбика; compact — иконка в строке
    с числом, подпись под ними на всю ширину (для узких колонок)."""
    gap = icon_size * 0.38
    avail = w - icon_size - gap
    size = num_size
    while size > 12 and _text_w(num, _font("bold", size)) > avail:
        size -= 1
    nf = _font("bold", size)
    lsize = lab_size
    lab_w = w if compact else avail
    while lsize > 9 and _text_w(label, _font("regular", lsize)) > lab_w:
        lsize -= 0.5
    lf = _font("regular", lsize)
    d = ImageDraw.Draw(img)
    if compact:
        isz = min(icon_size, S(size) * 0.95)
        _stat_icon(img, kind, x + isz / 2, y + S(size) * 0.52, isz)
        d = ImageDraw.Draw(img)
        d.text((x + isz + gap * 0.8, y), num, font=nf, fill=WHITE + (255,), anchor="la")
        d.text((x, y + S(size) * 1.08), label, font=lf, fill=MUTED + (255,), anchor="la")
        return
    block_h = S(size) * 1.05 + S(lab_size) * 1.2
    _stat_icon(img, kind, x + icon_size / 2, y + block_h / 2, icon_size)
    d = ImageDraw.Draw(img)
    tx = x + icon_size + gap
    d.text((tx, y), num, font=nf, fill=WHITE + (255,), anchor="la")
    d.text((tx, y + S(size) * 1.08), label, font=lf, fill=MUTED + (255,), anchor="la")


# ---------------------------------------------------------------- карточка книги
# tab — уголок с номером (ширина, высота), num — кегль номера; cw/ch — рамка обложки
_SIZES = {
    "xl": dict(tab=(112, 72), num=38, cw=250, ch=318, pad=34, tmax=46, tmin=26, tl=3, badge=44,
               snum=34, lab=17, icon=34, text_max=480),
    "m": dict(tab=(84, 56), num=28, cw=166, ch=246, pad=24, tmax=27, tmin=18, tl=4, badge=36,
              snum=26, lab=14, icon=25, text_max=400),
}


def _rank_tab(img, box, rank, tab, num_size, accent, radius):
    """Номер места в уголке карточки: плашка со скошенным краем, внутри «01»."""
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h = x1 - x0, y1 - y0
    tw, th = S(tab[0]), S(tab[1])
    slant = th * 0.42
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shape = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shape).polygon([(0, 0), (tw + slant, 0), (tw, th), (0, th)], fill=255)
    fill = _vgradient((w, h), _rgba(accent, 70 if rank == 1 else 46), _rgba(accent, 10))
    layer = Image.composite(fill, layer, shape)
    ImageDraw.Draw(layer).line((tw + slant, 0, tw, th), fill=_rgba(accent, 150), width=S(1.4))
    ImageDraw.Draw(layer).line((0, th, tw, th), fill=_rgba(accent, 60), width=S(1))
    clear = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.alpha_composite(Image.composite(layer, clear, _rr_mask((w, h), radius)), (x0, y0))
    d = ImageDraw.Draw(img)
    color = (150, 225, 255) if rank == 1 else WHITE
    d.text((x0 + (tw + slant * 0.3) / 2, y0 + th / 2), f"{rank:02d}", font=_font("bold", num_size),
           fill=color + (255,), anchor="mm")


def _ambient_cover(img, box, entry, radius):
    """Размытая копия настоящей обложки — мягкий цветной фон в правой части первой карточки."""
    src = _load_cover(entry)
    if src is None:
        return
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h = x1 - x0, y1 - y0
    aw = int(w * 0.55)
    small = src.resize((max(8, aw // 16), max(8, h // 16)), Image.Resampling.BILINEAR)
    wash = small.filter(ImageFilter.GaussianBlur(2)).resize((aw, h), Image.Resampling.BICUBIC).convert("RGBA")
    fade = _hgradient((aw, h), (0, 0, 0, 0), (0, 0, 0, 255)).getchannel("A")
    fade = Image.eval(fade, lambda v: int(v * 0.5))
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    layer.paste(wash, (w - aw, 0), fade)
    clear = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.alpha_composite(Image.composite(layer, clear, _rr_mask((w, h), radius)), (x0, y0))


def _book_card(img, box, entry, rank, size):
    P = _SIZES[size]
    x0, y0, x1, y1 = box
    first = rank == 1
    accent = CYAN if first else (80, 150, 255)
    radius = S(24 if first else 20)
    _glass_panel(img, box, radius, accent, glow=0.22 if first else 0,
                 fill_top=(22, 48, 94, 210) if first else (18, 40, 80, 205),
                 fill_bottom=(8, 22, 50, 225), border_alpha=210 if first else 105)
    if first:
        _ambient_cover(img, box, entry, radius)
    _rank_tab(img, box, rank, P["tab"], P["num"], accent, radius)

    subject = entry.get("category") or "Медицина"
    pad = S(P["pad"])
    cw = S(P["cw"])
    ch = min(S(P["ch"]), (y1 - y0) - 2 * S(P["pad"] * 0.7))
    cover_x = x0 + S(P["tab"][0]) + S(P["pad"] * 0.35)
    _draw_cover(img, entry, subject, (cover_x, y0 + (y1 - y0 - ch) / 2, cw, ch))

    tx = cover_x + cw + S(P["pad"] * 1.5)
    tw = min(x1 - pad - tx, S(P["text_max"]))
    stats_h = S(P["snum"]) * 1.05 + S(P["lab"]) * 1.2
    stats_y = y1 - S(P["pad"] * 1.1) - stats_h
    divider_y = stats_y - S(P["pad"] * 0.7)
    title_top = y0 + S(P["pad"] * 1.25)
    bh = S(P["badge"])
    title_room = divider_y - S(P["pad"] * 0.6) - bh - S(16) - title_top
    title = " ".join(str(entry.get("title") or "Без названия").split())
    font, fsize, lines = _fit_title(title, "bold", P["tmax"], P["tmin"], tw, title_room, P["tl"])
    lh = S(fsize) * 1.16
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((tx, title_top + i * lh), line, font=font, fill=WHITE + (255,), anchor="la")
    _badge(img, tx, title_top + len(lines) * lh + S(14), subject, bh, tw)

    d = ImageDraw.Draw(img)
    d.line((tx, divider_y, tx + tw, divider_y), fill=(140, 190, 255, 45), width=max(1, S(1)))
    opens, likes = int(entry.get("opens", 0) or 0), int(entry.get("likes", 0) or 0)
    stats = [("eye", _num(opens), _plural(opens, "открытие", "открытия", "открытий"), 1.0),
             ("heart", _num(likes), _plural(likes, "лайк", "лайка", "лайков"), 0.9)]
    views = entry.get("post_views")
    if views is not None:                    # просмотры поста в канале — только если Telethon их получил
        views = int(views)
        label = "просмотров" if views >= 10_000 else _plural(views, "просмотр", "просмотра", "просмотров")
        stats.append(("channel", _compact(views), label, 1.0))   # «15.3K просмотров»
    col = tw / len(stats)
    compact = len(stats) == 3 and size == "m"
    # один кегль чисел и подписей на всю карточку, чтобы цифры не прыгали по размеру
    num_size, lab_size = P["snum"], P["lab"]
    for kind, num, label, k in stats:
        cw_ = col - S(26)
        while num_size > 12:
            icon = S(num_size) * 0.95 if compact else S(P["icon"] * k)
            if _text_w(num, _font("bold", num_size)) + icon * 1.38 <= cw_:
                break
            num_size -= 1
        while lab_size > 9 and _text_w(label, _font("regular", lab_size)) > (cw_ if compact else cw_ - S(P["icon"]) * 1.38):
            lab_size -= 0.5
    for i, (kind, num, label, k) in enumerate(stats):
        cx = tx + i * col + (S(14) if i else 0)
        if i:
            d = ImageDraw.Draw(img)
            d.line((tx + i * col, stats_y + S(2), tx + i * col, stats_y + stats_h - S(2)),
                   fill=(255, 255, 255, 40), width=S(1))
        _stat(img, cx, stats_y, col - S(14) - (S(12) if i < len(stats) - 1 else 0), kind, num, label,
              num_size, lab_size, S(P["icon"] * k), compact)


# ---------------------------------------------------------------- шапка и подвал
def _logo(img, cx, cy, r):
    _blurred(img, (cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5), r * 0.22,
             lambda d, ox, oy: d.ellipse((cx - r * 1.08 + ox, cy - r * 1.08 + oy, cx + r * 1.08 + ox,
                                          cy + r * 1.08 + oy), outline=(40, 150, 255, 140), width=int(r * 0.08)))
    src = None
    for path, crop in LOGO_SOURCES:
        if path.is_file():
            try:
                with Image.open(path) as im:
                    src = im.convert("RGB")
                    if crop:
                        src = src.crop(crop)
                break
            except Exception:
                continue
    d = ImageDraw.Draw(img)
    size = int(r * 2)
    if src is not None:
        side = min(src.size)
        l, t = (src.width - side) // 2, (src.height - side) // 2
        src = src.crop((l, t, l + side, t + side)).resize((size, size), Image.Resampling.LANCZOS)
        m = Image.new("L", (size, size), 0)
        ImageDraw.Draw(m).ellipse((0, 0, size - 1, size - 1), fill=255)
        img.paste(src, (int(cx - r), int(cy - r)), m)
    else:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(20, 70, 150, 255))
        d.text((cx, cy), "A", font=_font("bold", r / SS), fill=WHITE + (255,), anchor="mm")
    d = ImageDraw.Draw(img)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(120, 200, 255, 255), width=S(3))
    ro = r + S(7)
    d.ellipse((cx - ro, cy - ro, cx + ro, cy + ro), outline=(60, 140, 255, 150), width=S(1.5))


def _tracked(d, xy, text, font, fill, tracking):
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=font, fill=fill, anchor="ls")
        x += _text_w(ch, font) + tracking
    return x


def _header(img, updated: str):
    _logo(img, S(MARGIN + 78), S(108), S(76))
    d = ImageDraw.Draw(img)
    tx = S(MARGIN + 190)
    ft = _font("bold", 70)
    base = S(112)
    d = ImageDraw.Draw(img)
    d.text((tx, base), "Adasan ", font=ft, fill=WHITE + (255,), anchor="ls")
    lx = tx + _text_w("Adasan ", ft)
    lib_w = int(_text_w("Library", ft)) + S(4)
    grad = _hgradient((lib_w, S(90)), (90, 200, 255, 255), (40, 120, 255, 255))
    mask = Image.new("L", grad.size, 0)
    ImageDraw.Draw(mask).text((0, S(80)), "Library", font=ft, fill=255, anchor="ls")
    img.paste(grad, (int(lx), int(base - S(80))), mask)
    d = ImageDraw.Draw(img)
    _icon_book(d, tx + S(20), S(154), S(40), (110, 200, 255, 255))
    end = _tracked(d, (tx + S(56), S(164)), "TOP-5 ПОПУЛЯРНЫХ КНИГ", _font("semi", 24),
                   (196, 214, 240, 255), S(3.5))
    line = _hgradient((int(end - tx + S(60)), S(2)), (80, 170, 255, 200), (80, 170, 255, 0))
    img.alpha_composite(line, (int(tx), S(184)))

    # LIVE и дата обновления
    fw = _font("bold", 17)
    pw, ph = S(104), S(38)
    px1, py0 = S(W - MARGIN), S(44)
    px0 = px1 - pw
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((px0, py0, px1, py0 + ph), ph / 2, fill=(6, 52, 44, 235),
                        outline=(52, 222, 150, 220), width=S(1.4))
    dx, dy, dr = px0 + S(24), py0 + ph / 2, S(6)
    _blurred(img, (dx - dr * 3, dy - dr * 3, dx + dr * 3, dy + dr * 3), S(4), lambda dd, ox, oy: dd.ellipse(
        (dx - dr * 1.6 + ox, dy - dr * 1.6 + oy, dx + dr * 1.6 + ox, dy + dr * 1.6 + oy), fill=(60, 255, 160, 200)))
    d = ImageDraw.Draw(img)
    d.ellipse((dx - dr, dy - dr, dx + dr, dy + dr), fill=(90, 255, 170, 255))
    d.text((dx + S(16), dy), "LIVE", font=fw, fill=(120, 255, 190, 255), anchor="lm")
    d.text((px1, py0 + ph + S(22)), updated, font=_font("regular", 15), fill=MUTED + (255,), anchor="rm")


def _italic_text(img, xy, text, font, fill, shear=0.2):
    """Наклонная надпись: у DejaVu нет курсива в проекте, наклоняем аффинно."""
    w = int(_text_w(text, font)) + S(30)
    h = int(font.size * 1.5)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((S(4), h * 0.75), text, font=font, fill=fill, anchor="ls")
    layer = layer.transform(layer.size, Image.Transform.AFFINE, (1, shear, -shear * h * 0.75, 0, 1, 0),
                            resample=Image.Resampling.BICUBIC)
    x, y = xy
    img.alpha_composite(layer, (int(x - w), int(y - h * 0.75)))


def _footer(img, y0, total_books, total_opens):
    box = (S(MARGIN), y0, S(W - MARGIN), y0 + S(106))
    _glass_panel(img, box, S(22), BLUE, glow=0, fill_top=(20, 42, 86, 210), fill_bottom=(8, 20, 46, 225))
    d = ImageDraw.Draw(img)
    cy = y0 + S(53)
    lab, val = _font("regular", 18), _font("bold", 30)
    cols = [S(MARGIN + 36), S(MARGIN + 290), S(MARGIN + 560)]

    def block(x, icon, label, value):
        isz = S(48)
        icon(ImageDraw.Draw(img), x + isz / 2, cy, isz, (110, 200, 255, 255))
        dd = ImageDraw.Draw(img)
        dd.text((x + isz + S(20), cy - S(4)), label, font=lab, fill=MUTED + (255,), anchor="ls")
        dd.text((x + isz + S(20), cy + S(30)), value, font=val, fill=WHITE + (255,), anchor="ls")

    block(cols[0], _icon_book, "Всего книг", _num(total_books))
    block(cols[1], _icon_eye, "Всего открытий", _compact(total_opens))
    for sx in (cols[1] - S(34), cols[2] - S(34)):
        d.line((sx, cy - S(32), sx, cy + S(32)), fill=(255, 255, 255, 38), width=S(1))
    isz = S(40)
    x = cols[2]
    _icon_plane(ImageDraw.Draw(img), x + isz / 2, cy, isz, (110, 200, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((x + isz + S(18), cy), "@LIBRARY_ADASAN", font=_font("semi", 21), fill=WHITE + (255,), anchor="lm")
    rx = S(W - MARGIN - 36)
    _italic_text(img, (rx, cy + S(6)), "Учись. Исследуй. Развивайся.", _font("regular", 17), (205, 222, 245, 255))
    d = ImageDraw.Draw(img)
    swoosh = [(rx - S(240) + i * S(240) / 30, cy + S(20) - math.sin(i / 30 * math.pi) * S(4)) for i in range(31)]
    d.line(swoosh, fill=(90, 180, 255, 170), width=S(1.6))


# ---------------------------------------------------------------- сборка
def render(entries: list[dict[str, Any]], total_opens: int, total_books: int | None = None,
           updated_at: datetime | None = None) -> bytes:
    """PNG «TOP-5 популярных книг». entries — уже отсортированный рейтинг (до 5 книг):
    title, opens, likes, category, cover_message_id / cover_path."""
    entries = list(entries[:5])
    n = len(entries)
    header_h, row1_h, grid_h, gap, footer_h = 210, 384, 290, 22, 106
    k = max(0, n - 1)                       # места 2–5 в сетке по два в ряд
    grid_rows = (k + 1) // 2
    rows_h = row1_h + grid_rows * (gap + grid_h)
    H = header_h + rows_h + 28 + footer_h + 34
    img = _background(S(W), S(H))

    tz = timezone(timedelta(hours=5))                     # Алматы / Астана
    when = (updated_at or datetime.now(tz)).astimezone(tz)
    _header(img, f"обновлено {when:%d.%m.%Y %H:%M}")

    inner = W - 2 * MARGIN
    y = header_h
    if n:
        _book_card(img, (S(MARGIN), S(y), S(W - MARGIN), S(y + row1_h)), entries[0], 1, "xl")
    cw = (inner - gap) / 2
    for i in range(k):
        row, col = divmod(i, 2)
        x = MARGIN + col * (cw + gap)
        if i == k - 1 and k % 2:                          # одинокая карточка в последнем ряду — по центру
            x = MARGIN + (inner - cw) / 2
        yy = y + row1_h + gap + row * (grid_h + gap)
        _book_card(img, (S(x), S(yy), S(x + cw), S(yy + grid_h)), entries[1 + i], 2 + i, "m")

    _footer(img, S(header_h + rows_h + 28), total_books if total_books is not None else 0, total_opens)

    out = img.convert("RGB").resize((int(W * OUT_SCALE), int(H * OUT_SCALE)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
