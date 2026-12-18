"""Праздничное оформление картинок бота по календарю (время Казахстана, UTC+5).

Каждый стиль = частицы сверху (снег, сердечки, лепестки, золотые искры) + полоса внизу
(сугроб, трава, бирюзовая полоса с казахским орнаментом) + фигурка в правом углу
(снеговик, сердце, тюльпаны, цветы, юрта, солнце). На карточках с текстом
(TOP-5, избранное, профиль) в праздники снизу пишется поздравление на казахском и русском.

Переменная окружения FESTIVE: off — выключить; on — включить зиму вне сезона;
имя стиля (nauryz, march8, valentine…) — показывать его всегда, удобно для проверки.

festive_png(png)   — для картинок, которые бот рисует сам;
photo(path)        — для готовых фото (логотип, предметы): копия делается один раз
                     и лежит в festive_cache/<стиль>/.
"""

import io
import math
import os
import random
from functools import lru_cache
from datetime import datetime, timedelta, timezone

from aiogram.types import BufferedInputFile, FSInputFile
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from core import ADMIN_ID, BASE_DIR, CHANNEL, bot, logger

KZ_TZ = timezone(timedelta(hours=5))
CACHE_DIR = os.path.join(BASE_DIR, "festive_cache")
FONT_BOLD = os.path.join(BASE_DIR, "fonts", "DejaVuSans-Bold.ttf")
FONT_REG = os.path.join(BASE_DIR, "fonts", "DejaVuSans.ttf")
SS = 1                                   # без увеличения: на хостинге 512 МБ, слой в 2× съедал 270 МБ

# Стили: частицы, полоса внизу, фигурка, поздравление (казахский, русский) или None.
THEMES = {
    "newyear":      dict(particles="snow", ground="snow", mascot="snowman",
                         text=("Жаңа жылыңызбен!", "С Новым годом!")),
    "winter":       dict(particles="snow", ground="snow", mascot="snowman", text=None),
    "independence": dict(particles="snow", ground="kz", mascot="sun",
                         text=("Тәуелсіздік күні құтты болсын!", "С Днём Независимости!")),
    "valentine":    dict(particles="hearts", ground="pink", mascot="heart",
                         text=("Ғашықтар күні құтты болсын!", "С Днём влюблённых!")),
    "march8":       dict(particles="tulip_petals", ground="grass", mascot="tulips",
                         text=("8 Наурыз құтты болсын!", "С 8 Марта!")),
    "nauryz":       dict(particles="gold", ground="kz", mascot="yurt",
                         text=("Наурыз мейрамы құтты болсын!", "С праздником Наурыз!")),
    "spring":       dict(particles="petals", ground="grass", mascot="daisies", text=None),
    "unity":        dict(particles="gold", ground="kz", mascot="sun",
                         text=("Бірлік күні құтты болсын!", "С Днём единства народа Казахстана!")),
    "capital":      dict(particles="gold", ground="kz", mascot="sun",
                         text=("Астана күні құтты болсын!", "С Днём столицы!")),
    "constitution": dict(particles="gold", ground="kz", mascot="sun",
                         text=("Конституция күні құтты болсын!", "С Днём Конституции!")),
    "republic":     dict(particles="gold", ground="kz", mascot="sun",
                         text=("Республика күні құтты болсын!", "С Днём Республики!")),
}

# Календарь: (стиль, с (месяц, день), по (месяц, день) включительно). Первое совпадение
# побеждает, поэтому праздники стоят выше сезонов. Даты вне списка — обычные картинки.
CALENDAR = [
    ("independence", (12, 15), (12, 17)),    # 16 декабря — День Независимости
    ("newyear",      (12, 29), (1, 4)),       # поздравление с Новым годом
    ("winter",       (12, 18), (12, 28)),
    ("valentine",    (2, 12),  (2, 15)),      # 14 февраля
    ("march8",       (3, 5),   (3, 9)),       # 8 марта
    ("nauryz",       (3, 14),  (3, 25)),      # 14 марта Көрісу күні, 21–23 марта Наурыз
    ("winter",       (1, 5),   (3, 13)),
    ("unity",        (4, 30),  (5, 2)),       # 1 мая — День единства народа Казахстана
    ("spring",       (3, 26),  (5, 31)),
    ("capital",      (7, 5),   (7, 7)),       # 6 июля — День столицы
    ("constitution", (8, 29),  (8, 31)),      # 30 августа — День Конституции
    ("republic",     (10, 24), (10, 26)),     # 25 октября — День Республики
]


def _in_range(md, a, b):
    return a <= md <= b if a <= b else (md >= a or md <= b)


def current_theme(now=None):
    """Имя стиля на сегодня или None."""
    flag = os.getenv("FESTIVE", "").strip().lower()
    if flag in ("off", "0", "no"):
        return None
    if flag in THEMES:
        return flag
    d = (now or datetime.now(KZ_TZ)).date()
    for name, a, b in CALENDAR:
        if _in_range((d.month, d.day), a, b):
            return name
    return "winter" if flag in ("on", "1", "yes") else None


def festive_on(now=None):
    return current_theme(now) is not None


# ---------- фигуры ----------
def _ell(cx, cy, a, b, ang, n=28):
    """Точки эллипса с полуосями a, b, повёрнутого на ang."""
    ca, sa = math.cos(ang), math.sin(ang)
    return [(cx + a * math.cos(t) * ca - b * math.sin(t) * sa,
             cy + a * math.cos(t) * sa + b * math.sin(t) * ca)
            for t in (2 * math.pi * k / n for k in range(n))]


def _heart_pts(cx, cy, r, ang=0.0, n=60):
    pts = []
    ca, sa = math.cos(ang), math.sin(ang)
    for k in range(n):
        t = 2 * math.pi * k / n
        x = 16 * math.sin(t) ** 3 / 16 * r
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 16 * r
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return pts


def _flake(draw, cx, cy, r, alpha, width, rnd=None):
    """Снежинка из 6 лучей с двумя веточками на каждом."""
    col = (255, 255, 255, alpha)
    for k in range(6):
        a = math.pi / 3 * k + math.pi / 6
        ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
        draw.line((cx, cy, ex, ey), fill=col, width=width)
        for t in (0.5, 0.75):
            bx, by = cx + r * t * math.cos(a), cy + r * t * math.sin(a)
            br = r * (0.32 if t == 0.5 else 0.22)
            for s in (-1, 1):
                b = a + s * math.pi / 4
                draw.line((bx, by, bx + br * math.cos(b), by + br * math.sin(b)), fill=col, width=width)
    draw.ellipse((cx - width, cy - width, cx + width, cy + width), fill=col)


def _heart(draw, cx, cy, r, alpha, width, rnd):
    col = rnd.choice(((255, 90, 130), (255, 140, 170), (235, 50, 90), (255, 190, 210)))
    draw.polygon(_heart_pts(cx, cy, r * 0.9, rnd.uniform(-0.5, 0.5)), fill=col + (alpha,))


def _petal(draw, cx, cy, r, alpha, width, rnd, colors=((255, 210, 225), (255, 236, 242), (250, 185, 208))):
    draw.polygon(_ell(cx, cy, r * 0.55, r * 0.3, rnd.uniform(0, math.pi)), fill=rnd.choice(colors) + (alpha,))


def _tulip_petal(draw, cx, cy, r, alpha, width, rnd):
    if rnd.random() < 0.35:                                        # веточка мимозы: жёлтые шарики
        for _ in range(6):
            x, y, q = cx + rnd.uniform(-r, r) * 0.5, cy + rnd.uniform(-r, r) * 0.5, r * 0.14
            draw.ellipse((x - q, y - q, x + q, y + q), fill=(255, 215, 40, alpha))
    else:
        _petal(draw, cx, cy, r, alpha, width, rnd, ((235, 45, 70), (255, 120, 160), (255, 200, 60)))


def _sparkle(draw, cx, cy, r, alpha, width, rnd):
    col = rnd.choice(((255, 205, 70), (255, 225, 120), (60, 205, 220)))
    pts = []
    for k in range(8):
        rr = r * (0.9 if k % 2 == 0 else 0.25)
        a = math.pi / 4 * k - math.pi / 2
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    draw.polygon(pts, fill=col + (alpha,))


PARTICLES = {     # крупная частица, цвета мелких точек
    "snow":         (_flake, ((255, 255, 255),)),
    "hearts":       (_heart, ((255, 170, 195), (255, 220, 230))),
    "petals":       (_petal, ((255, 225, 235), (255, 255, 255))),
    "tulip_petals": (_tulip_petal, ((255, 215, 40), (255, 160, 185))),
    "gold":         (_sparkle, ((255, 210, 90), (70, 210, 225))),
}


def _particles(kind, w, h, seed, dots=90, flakes=14, dot_alpha=(110, 210), flake_zone=None, unit=None):
    """Прозрачный слой с частицами, размер w×h уже увеличенный.
    flake_zone(x, y) -> bool: где можно рисовать крупные частицы (по умолчанию везде, чаще у краёв)."""
    big, dot_colors = PARTICLES[kind]
    rnd = random.Random(seed)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    unit = unit or min(w, h)
    area = w * h / (unit * unit)
    for _ in range(int(area * dots)):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        r = rnd.uniform(0.0025, 0.006) * unit
        d.ellipse((x - r, y - r, x + r, y + r), fill=rnd.choice(dot_colors) + (rnd.randint(*dot_alpha),))
    placed, tries = 0, 0
    while placed < int(area * flakes) and tries < 2000:
        tries += 1
        x = rnd.choice((rnd.uniform(0, 0.22), rnd.uniform(0.78, 1.0), rnd.uniform(0, 1.0))) * w
        y = rnd.uniform(0, 1.0) * h
        if flake_zone and not flake_zone(x, y):
            continue
        r = rnd.uniform(0.012, 0.03) * unit
        big(d, x, y, r, rnd.randint(150, 230), max(1, int(r / 7)), rnd)
        placed += 1
    glow = layer.filter(ImageFilter.GaussianBlur(unit * 0.004))
    glow.alpha_composite(layer)
    return glow


# ---------- полоса внизу ----------
def _hills(w, h, seed, height, color, shade_color):
    """Холмы вдоль нижнего края (сугроб, трава) из перекрывающихся эллипсов.
    Рисуется только нижняя полоса: возвращает (слой высотой hh, base внутри слоя, y слоя в картинке)."""
    rnd = random.Random(seed + 1)
    hh = int(h * height * 1.9) + 2
    layer = Image.new("RGBA", (w, hh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    base = hh - h * height
    x = -w * 0.05
    while x < w * 1.05:
        rw = rnd.uniform(0.06, 0.13) * w
        rh = rnd.uniform(0.5, 1.0) * height * h
        d.ellipse((x - rw, base - rh * 0.6, x + rw, base + rh * 1.6), fill=color + (255,))
        x += rw * 0.9
    d.rectangle((0, base + height * h * 0.4, w, hh), fill=color + (255,))
    # тень над краем, чтобы полоса не сливалась со светлым фоном
    shade = Image.new("RGBA", (w, hh), shade_color + (0,))
    shade.putalpha(layer.split()[3].point(lambda v: v * 0.6).filter(ImageFilter.GaussianBlur(h * 0.006)))
    out = Image.new("RGBA", (w, hh), (0, 0, 0, 0))
    out.alpha_composite(shade, (0, int(-h * 0.004)))
    out.alpha_composite(layer)
    return out, base, h - hh


def _meadow_flowers(layer, w, h, base, seed, unit):
    """Мелкие цветы на траве (h — высота слоя полосы, unit — размер всей картинки)."""
    rnd = random.Random(seed + 7)
    d = ImageDraw.Draw(layer)
    for _ in range(int(w / unit * 40)):
        x = rnd.uniform(0, w)
        y = rnd.uniform(base + (h - base) * 0.25, h - unit * 0.01)
        r = rnd.uniform(0.006, 0.011) * unit
        col = rnd.choice(((255, 255, 255), (255, 220, 60), (255, 150, 190), (190, 150, 255)))
        for k in range(5):
            a = 2 * math.pi * k / 5
            px, py = x + r * math.cos(a), y + r * math.sin(a)
            d.ellipse((px - r * 0.6, py - r * 0.6, px + r * 0.6, py + r * 0.6), fill=col + (255,))
        d.ellipse((x - r * 0.45, y - r * 0.45, x + r * 0.45, y + r * 0.45), fill=(255, 190, 40, 255))


def _ram_horn(d, cx, cy, s, col, lw):
    """Мотив «қошқар мүйіз»: стебель и два завитка-рога в стороны."""
    d.line((cx, cy + s * 0.45, cx, cy - s * 0.05), fill=col, width=lw)
    for side in (1, -1):
        ox = cx + side * s * 0.32
        oy = cy - s * 0.05
        base_a = math.pi if side == 1 else 0.0
        pts = []
        for k in range(60):
            t = 2.1 * math.pi * k / 59
            r = s * 0.32 * (1 - t / (2.6 * math.pi))
            a = base_a + side * t
            pts.append((ox + r * math.cos(a), oy + r * math.sin(a)))
        d.line(pts, fill=col, width=lw, joint="curve")


def _kz_band(w, h, seed, height):
    """Бирюзовая полоса с золотым орнаментом, как на национальных узорах. Возвращает (слой, y слоя)."""
    band_h = h * height
    full_h = h
    h = int(band_h * 1.25) + 2
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    base = h - band_h
    d.rectangle((0, base, w, h), fill=(0, 160, 190, 255))
    gold = (255, 200, 60, 255)
    lw = max(2, int(band_h * 0.045))
    d.rectangle((0, base, w, base + lw * 1.6), fill=gold)
    d.rectangle((0, h - lw * 1.6, w, h), fill=gold)
    s = band_h * 0.62
    step = s * 1.35
    x = step / 2
    while x < w:
        _ram_horn(d, x, base + band_h * 0.5, s, gold, lw)
        x += step
    shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(shade).rectangle((0, base - band_h * 0.08, w, base), fill=(0, 0, 0, 70))
    out = shade.filter(ImageFilter.GaussianBlur(band_h * 0.06))
    out.alpha_composite(layer)
    return out, full_h - h


def _ground(kind, w, h, seed, height):
    """Полоса внизу: (слой, y слоя в картинке)."""
    if kind == "snow":
        layer, _, y = _hills(w, h, seed, height, (236, 244, 255), (150, 175, 210))
        return layer, y
    if kind == "pink":
        layer, _, y = _hills(w, h, seed, height, (255, 205, 222), (220, 120, 160))
        return layer, y
    if kind == "grass":
        layer, base, y = _hills(w, h, seed, height, (105, 185, 85), (40, 110, 40))
        _meadow_flowers(layer, w, layer.height, base, seed, min(w, h))
        return layer, y
    if kind == "kz":
        return _kz_band(w, h, seed, height)
    raise ValueError(kind)


# ---------- фигурки (рисуются на своём холсте высотой size) ----------
def _shadowed(im, size):
    shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 90), mask=im.split()[3])
    shadow = shadow.filter(ImageFilter.GaussianBlur(size * 0.02))
    out = Image.new("RGBA", (im.width + int(size * 0.06), im.height), (0, 0, 0, 0))
    out.alpha_composite(shadow, (int(size * 0.04), 0))
    out.alpha_composite(im, (0, 0))
    return out


def _snowman(size):
    """Снеговик в шапке и шарфе."""
    w, h = int(size * 0.8), int(size)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = w / 2
    white, edge = (250, 252, 255, 255), (170, 195, 225, 255)
    lw = max(2, int(size * 0.012))
    balls = [(0.80, 0.20), (0.53, 0.155), (0.30, 0.12)]        # (центр по высоте, радиус) в долях size
    for cyf, rf in balls:
        cy, r = cyf * h, rf * size
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=white, outline=edge, width=lw)
    hy, hr = balls[2][0] * h, balls[2][1] * size
    d.rectangle((cx - hr * 0.95, hy - hr * 0.95, cx + hr * 0.95, hy - hr * 0.72), fill=(30, 34, 48, 255))
    d.rectangle((cx - hr * 0.62, hy - hr * 2.0, cx + hr * 0.62, hy - hr * 0.8), fill=(30, 34, 48, 255))
    d.rectangle((cx - hr * 0.62, hy - hr * 1.05, cx + hr * 0.62, hy - hr * 0.85), fill=(205, 40, 55, 255))
    er = hr * 0.11
    for ex in (-0.35, 0.35):
        d.ellipse((cx + ex * hr - er, hy - hr * 0.25 - er, cx + ex * hr + er, hy - hr * 0.25 + er), fill=(25, 25, 30, 255))
    for k in range(5):
        a = math.pi * (0.25 + 0.125 * k)
        mx, my = cx + hr * 0.55 * math.cos(a), hy + hr * 0.05 + hr * 0.45 * math.sin(a)
        d.ellipse((mx - er * 0.7, my - er * 0.7, mx + er * 0.7, my + er * 0.7), fill=(25, 25, 30, 255))
    d.polygon([(cx, hy - hr * 0.08), (cx, hy + hr * 0.14), (cx + hr * 0.75, hy + hr * 0.06)], fill=(245, 130, 30, 255))
    sy = (balls[2][0] + balls[2][1] * 0.9) * h
    d.rounded_rectangle((cx - hr * 1.0, sy - hr * 0.16, cx + hr * 1.0, sy + hr * 0.16), radius=hr * 0.12, fill=(205, 40, 55, 255))
    d.rounded_rectangle((cx + hr * 0.35, sy, cx + hr * 0.7, sy + hr * 0.9), radius=hr * 0.1, fill=(185, 30, 45, 255))
    by, br = balls[1][0] * h, balls[1][1] * size
    for t in (-0.35, 0.05, 0.45):
        d.ellipse((cx - er, by + t * br - er, cx + er, by + t * br + er), fill=(25, 25, 30, 255))
    ax = br * 0.95
    d.line((cx - ax, by - br * 0.1, cx - ax - br * 0.9, by - br * 0.75), fill=(110, 70, 40, 255), width=lw * 2)
    d.line((cx + ax, by - br * 0.1, cx + ax + br * 0.9, by - br * 0.75), fill=(110, 70, 40, 255), width=lw * 2)
    return _shadowed(im, size)


def _big_heart(size):
    w = h = int(size)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.polygon(_heart_pts(w * 0.36, h * 0.5, size * 0.3, -0.25), fill=(255, 150, 185, 255))
    d.polygon(_heart_pts(w * 0.58, h * 0.58, size * 0.38, 0.15), fill=(225, 35, 75, 255),
              outline=(170, 20, 50, 255), width=max(2, int(size * 0.012)))
    return _shadowed(im, size)


def _bouquet(size, kind):
    """Букет из трёх цветков: тюльпаны (8 Марта) или ромашки (весна)."""
    w, h = int(size * 0.8), int(size)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = max(3, int(size * 0.03))
    green, dark = (70, 160, 70, 255), (45, 120, 50, 255)
    bx, by = w * 0.5, h * 0.95
    heads = [(w * 0.25, h * 0.32), (w * 0.52, h * 0.18), (w * 0.76, h * 0.34)]
    colors = [(235, 45, 70), (255, 120, 165), (255, 200, 50)]
    for i, (hx, hy) in enumerate(heads):
        d.line((bx, by, hx, hy), fill=green, width=lw)
        lx, ly = (bx + hx) / 2, (by + hy) / 2 + h * 0.08
        side = -1 if hx < bx else 1
        d.polygon(_ell(lx + side * w * 0.07, ly, size * 0.11, size * 0.035, side * 0.9 - 0.4), fill=dark)
    for (hx, hy), col in zip(heads, colors):
        if kind == "tulips":
            cw, ch = size * 0.2, size * 0.24
            c = col + (255,)
            d.ellipse((hx - cw / 2, hy - ch * 0.55, hx + cw / 2, hy + ch * 0.4), fill=c)
            d.polygon([(hx - cw / 2, hy - ch * 0.05), (hx - cw / 2, hy - ch * 0.7), (hx - cw / 4, hy - ch * 0.4),
                       (hx, hy - ch * 0.8), (hx + cw / 4, hy - ch * 0.4), (hx + cw / 2, hy - ch * 0.7),
                       (hx + cw / 2, hy - ch * 0.05)], fill=c)
            d.line((hx, hy - ch * 0.55, hx, hy + ch * 0.3), fill=tuple(int(v * 0.8) for v in col) + (255,), width=lw)
        else:
            r = size * 0.1
            for k in range(10):
                a = 2 * math.pi * k / 10
                d.polygon(_ell(hx + r * 0.75 * math.cos(a), hy + r * 0.75 * math.sin(a), r * 0.55, r * 0.2, a),
                          fill=(255, 255, 255, 255))
            d.ellipse((hx - r * 0.38, hy - r * 0.38, hx + r * 0.38, hy + r * 0.38), fill=(255, 195, 40, 255))
    # лента на букете
    d.polygon(_ell(bx, h * 0.8, size * 0.09, size * 0.05, 0), fill=(230, 60, 110, 255))
    d.polygon([(bx, h * 0.8), (bx - size * 0.1, h * 0.95), (bx - size * 0.04, h * 0.95)], fill=(200, 40, 90, 255))
    d.polygon([(bx, h * 0.8), (bx + size * 0.1, h * 0.95), (bx + size * 0.04, h * 0.95)], fill=(200, 40, 90, 255))
    return _shadowed(im, size)


def _yurt(size):
    """Юрта (киіз үй) с шаңыраком, красным поясом и дверью."""
    w, h = int(size * 1.15), int(size)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    felt, edge = (248, 240, 222, 255), (180, 160, 130, 255)
    red, gold, wood = (190, 40, 50, 255), (255, 200, 60, 255), (150, 95, 50, 255)
    lw = max(2, int(size * 0.012))
    x0, x1 = w * 0.08, w * 0.92
    top, wall_top, bottom = h * 0.22, h * 0.56, h * 0.96
    d.pieslice((x0, top, x1, wall_top + (wall_top - top)), 180, 360, fill=felt, outline=edge, width=lw)
    d.rectangle((x0, wall_top, x1, bottom), fill=felt, outline=edge, width=lw)
    cx = w / 2
    for k in range(1, 8):                                   # уықтар — жерди купола
        t = k / 8
        ex = x0 + (x1 - x0) * t
        ey = wall_top - math.sqrt(max(0.0, 1 - (2 * t - 1) ** 2)) * (wall_top - top) * 0.15
        d.line((cx, top + (wall_top - top) * 0.12, ex, ey), fill=(205, 185, 150, 255), width=lw)
    d.ellipse((cx - w * 0.1, top - h * 0.02, cx + w * 0.1, top + h * 0.07), fill=wood, outline=gold, width=lw)
    d.rectangle((x0, wall_top, x1, wall_top + h * 0.07), fill=red)
    step = (x1 - x0) / 9
    for k in range(9):
        px = x0 + step * (k + 0.5)
        r = h * 0.015
        d.ellipse((px - r, wall_top + h * 0.035 - r, px + r, wall_top + h * 0.035 + r), fill=gold)
    d.rectangle((cx - w * 0.1, h * 0.7, cx + w * 0.1, bottom), fill=(200, 90, 40, 255), outline=gold, width=lw * 2)
    d.line((cx, h * 0.7, cx, bottom), fill=gold, width=lw)
    return _shadowed(im, size)


def _sun(size):
    """Золотое солнце с 32 лучами, как на флаге Казахстана."""
    w = h = int(size)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = w / 2, h / 2
    gold = (255, 200, 40, 255)
    for k in range(32):
        a = 2 * math.pi * k / 32
        da = math.pi / 32 * 0.7
        d.polygon([(cx + size * 0.3 * math.cos(a - da), cy + size * 0.3 * math.sin(a - da)),
                   (cx + size * 0.48 * math.cos(a), cy + size * 0.48 * math.sin(a)),
                   (cx + size * 0.3 * math.cos(a + da), cy + size * 0.3 * math.sin(a + da))], fill=gold)
    r = size * 0.26
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=gold, outline=(230, 160, 20, 255), width=max(2, int(size * 0.01)))
    glow = im.filter(ImageFilter.GaussianBlur(size * 0.04))
    return Image.alpha_composite(glow, im)


MASCOTS = {
    "snowman": _snowman,
    "heart": _big_heart,
    "tulips": lambda s: _bouquet(s, "tulips"),
    "daisies": lambda s: _bouquet(s, "daisies"),
    "yurt": _yurt,
    "sun": _sun,
}


# ---------- сборка ----------
def _scene(theme, w, h, seed, part_kw, ground_h, mascot_h, lift=0.35):
    """Частицы + фигурка + полоса внизу (полоса закрывает низ фигурки)."""
    t = THEMES[theme]
    over = _particles(t["particles"], w, h, seed, **part_kw)
    sm = MASCOTS[t["mascot"]](mascot_h)
    x = int(w - sm.width - min(w, h) * 0.04)
    y = int(h - sm.height - h * ground_h * lift)
    over.alpha_composite(sm, (max(0, x), max(0, y)))
    layer, y0 = _ground(t["ground"], w, h, seed, ground_h)
    over.alpha_composite(layer, (0, max(0, y0)))
    return over


def decorate(img, theme="winter", seed=2027):
    """Фото (логотип, предмет): частицы по всей картинке, полоса и фигурка в правом нижнем углу."""
    base = img.convert("RGBA")
    W, H = base.size
    w, h = W * SS, H * SS
    ground_h = 0.085 if THEMES[theme]["ground"] == "kz" else 0.05
    over = _scene(theme, w, h, seed, {}, ground_h, min(w, h) * 0.24)
    if SS != 1:
        over = over.resize((W, H), Image.LANCZOS)
    return Image.alpha_composite(base, over).convert("RGB")


def decorate_card(img, theme="winter", seed=2027):
    """Карточка с текстом (TOP-5, избранное, профиль): поверх текста только редкие мелкие частицы,
    снизу добавляется отдельная полоса с фигуркой и поздравлением — ничего не закрывает."""
    t = THEMES[theme]
    base = img.convert("RGBA")
    W, H = base.size
    band = int(min(W, H) * (0.22 if t["text"] else 0.16))
    bottom = base.crop((0, H - 1, W, H)).resize((1, 1), Image.LANCZOS).getpixel((0, 0))
    canvas = Image.new("RGBA", (W, H + band), bottom)
    shade = Image.linear_gradient("L").resize((W, band)).point(lambda v: v * 0.35)
    canvas.paste((0, 0, 0, 255), (0, H, W, H + band), mask=shade)
    canvas.alpha_composite(base, (0, 0))
    out = Image.alpha_composite(canvas, _card_overlay(theme, W, H, band, seed))
    if t["text"]:
        _greeting(out, t["text"], H, band, theme)
    return out.convert("RGB")


@lru_cache(maxsize=3)                    # ~10 МБ на слой: TOP-5, избранное, профиль
def _card_overlay(theme, W, H, band, seed):
    """Праздничный слой карточки зависит только от стиля и размера: рисуем его один раз
    (около секунды), дальше карточки того же размера украшаются мгновенно."""
    t = THEMES[theme]
    w, h = W * SS, (H + band) * SS
    unit = min(W, H) * SS
    top_of_band = H * SS
    edge = 0.05 * w
    text_right = 0.62 * w if t["text"] else 0

    def zone(x, y):
        if y > top_of_band:
            return x > text_right
        return x < edge or x > w - edge

    ground_frac = band * SS * (0.22 if t["text"] else 0.45) / h
    over = _scene(theme, w, h, seed, dict(dots=35, flakes=10, dot_alpha=(70, 150), flake_zone=zone, unit=unit),
                  ground_frac, band * SS * 1.0, lift=1.0)
    return over if SS == 1 else over.resize((W, H + band), Image.LANCZOS)


def _greeting(img, text, top, band, theme):
    """Поздравление в полосе карточки: казахский крупно, русский ниже."""
    kz, ru = text
    d = ImageDraw.Draw(img)
    x = int(img.width * 0.05)
    area = band * 0.68                                   # верх полосы, над холмами
    big = ImageFont.truetype(FONT_BOLD, max(12, int(area * 0.38)))
    small = ImageFont.truetype(FONT_REG, max(10, int(area * 0.24)))
    y = top + band * 0.06
    color = (255, 215, 90) if THEMES[theme]["ground"] == "kz" else (255, 255, 255)
    for font, line, col in ((big, kz, color), (small, ru, (225, 232, 245))):
        d.text((x + 2, y + 2), line, font=font, fill=(0, 0, 0, 140))
        d.text((x, y), line, font=font, fill=col)
        y += font.size * 1.25


# ---------- для бота ----------
def festive_png(png: bytes) -> bytes:
    """Готовая карточка бота → та же карточка в оформлении текущего праздника."""
    theme = current_theme()
    if not theme:
        return png
    try:
        out = io.BytesIO()
        decorate_card(Image.open(io.BytesIO(png)), theme).save(out, "PNG", optimize=True)
        return out.getvalue()
    except Exception as e:
        logger.warning(f"Праздничное оформление ({theme}) не наложилось: {e}")
        return png


def photo(path):
    """FSInputFile для фото: в праздник — украшенная копия (делается один раз), иначе оригинал."""
    theme = current_theme()
    if not theme:
        return FSInputFile(path)
    try:
        name = os.path.splitext(os.path.basename(path))[0] + ".jpg"
        target = os.path.join(CACHE_DIR, theme, name)
        if not os.path.isfile(target) or os.path.getmtime(target) < os.path.getmtime(path):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            decorate(Image.open(path), theme).save(target, "JPEG", quality=90)
        return FSInputFile(target)
    except Exception as e:
        logger.warning(f"Праздничное фото ({theme}) не сделано ({path}): {e}")
        return FSInputFile(path)


# ---------- обложки книг из канала ----------
_cover_file_ids = {}        # (стиль, id поста с обложкой) -> file_id украшенного фото в Telegram


async def _cover_bytes(cover_id):
    """Фото обложки: из кэша Telethon (covers/cache), иначе через Bot API. Боту фото поста
    недоступно напрямую, поэтому пост на миг пересылается админу (без звука) и сразу удаляется."""
    for ext in ("jpg", "png", "webp"):
        path = os.path.join(BASE_DIR, "covers", "cache", f"{cover_id}.{ext}")
        if os.path.isfile(path):
            with open(path, "rb") as f:
                return f.read()
    fwd = await bot.forward_message(ADMIN_ID, f"@{CHANNEL.lstrip('@')}", int(cover_id), disable_notification=True)
    try:
        if not fwd.photo:
            return None
        buf = await bot.download(fwd.photo[-1].file_id)
        return buf.read()
    finally:
        try:
            await fwd.delete()
        except Exception:
            pass


async def send_cover(chat_id, cover_id, caption, keyboard):
    """В праздник присылает обложку книги в оформлении стиля. True — отправлено;
    False — праздника нет или не получилось (тогда вызывающий копирует пост как обычно)."""
    import asyncio
    theme = current_theme()
    if not theme or not cover_id:
        return False
    key = (theme, int(cover_id))
    try:
        file_id = _cover_file_ids.get(key)
        if file_id:
            await bot.send_photo(chat_id, file_id, caption=caption, parse_mode="HTML", reply_markup=keyboard)
            return True
        raw = await _cover_bytes(cover_id)
        if not raw:
            return False

        def _make():
            out = io.BytesIO()
            decorate(Image.open(io.BytesIO(raw)), theme).save(out, "JPEG", quality=90)
            return out.getvalue()

        jpg = await asyncio.to_thread(_make)
        sent = await bot.send_photo(chat_id, BufferedInputFile(jpg, filename=f"cover_{cover_id}.jpg"),
                                    caption=caption, parse_mode="HTML", reply_markup=keyboard)
        if sent.photo:
            _cover_file_ids[key] = sent.photo[-1].file_id
        return True
    except Exception as e:
        logger.warning(f"Праздничная обложка {cover_id} не отправлена: {e}")
        return False
