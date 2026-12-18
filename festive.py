"""Новогоднее оформление картинок бота: снежинки, сугроб внизу и снеговик.

Включается само с 15 декабря по 15 марта (время Казахстана). Переменная окружения
FESTIVE=on / off включает или выключает его вручную в любое время года.

festive_png(png)   — для картинок, которые бот рисует сам (TOP-5, избранное, профиль);
photo(path)        — для готовых фото (логотип, картинки предметов): украшенная копия
                     делается один раз и лежит в festive_cache/.
"""

import io
import math
import os
import random
from datetime import datetime, timedelta, timezone

from aiogram.types import FSInputFile
from PIL import Image, ImageDraw, ImageFilter

from core import BASE_DIR, logger

KZ_TZ = timezone(timedelta(hours=5))
CACHE_DIR = os.path.join(BASE_DIR, "festive_cache")
SS = 2                                   # рисуем в 2 раза крупнее и уменьшаем: ровные края


def festive_on(now=None):
    flag = os.getenv("FESTIVE", "").strip().lower()
    if flag in ("on", "1", "yes"):
        return True
    if flag in ("off", "0", "no"):
        return False
    d = (now or datetime.now(KZ_TZ)).date()
    return (d.month == 12 and d.day >= 15) or d.month in (1, 2) or (d.month == 3 and d.day <= 15)


# ---------- рисование ----------
def _flake(draw, cx, cy, r, alpha, width):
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


def _snow_layer(w, h, seed, dots=90, flakes=14, dot_alpha=(110, 210), flake_zone=None, unit=None):
    """Прозрачный слой со снегом (снежинки + точки), размер w×h уже увеличенный.
    flake_zone(x, y) -> bool: где можно рисовать крупные снежинки (по умолчанию везде, чаще у краёв)."""
    rnd = random.Random(seed)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    unit = unit or min(w, h)
    area = w * h / (unit * unit)
    # мелкий снег — круглые точки
    for _ in range(int(area * dots)):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        r = rnd.uniform(0.0025, 0.006) * unit
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rnd.randint(*dot_alpha)))
    # снежинки, больше у краёв, чтобы меньше закрывать середину
    placed, tries = 0, 0
    while placed < int(area * flakes) and tries < 2000:
        tries += 1
        x = rnd.choice((rnd.uniform(0, 0.22), rnd.uniform(0.78, 1.0), rnd.uniform(0, 1.0))) * w
        y = rnd.uniform(0, 1.0) * h
        if flake_zone and not flake_zone(x, y):
            continue
        r = rnd.uniform(0.012, 0.03) * unit
        _flake(d, x, y, r, rnd.randint(150, 230), max(1, int(r / 7)))
        placed += 1
    glow = layer.filter(ImageFilter.GaussianBlur(unit * 0.004))
    return Image.alpha_composite(glow, layer)


def _drift(w, h, seed, height=0.05):
    """Сугроб вдоль нижнего края из перекрывающихся эллипсов."""
    rnd = random.Random(seed + 1)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    base = h * (1 - height)
    x = -w * 0.05
    while x < w * 1.05:
        rw = rnd.uniform(0.06, 0.13) * w
        rh = rnd.uniform(0.5, 1.0) * height * h
        d.ellipse((x - rw, base - rh * 0.6, x + rw, base + rh * 1.6), fill=(236, 244, 255, 255))
        x += rw * 0.9
    d.rectangle((0, base + height * h * 0.4, w, h), fill=(236, 244, 255, 255))
    # голубоватая тень над краем сугроба, чтобы он не сливался со светлым фоном
    shade = Image.new("RGBA", (w, h), (150, 175, 210, 0))
    shade.putalpha(layer.split()[3].point(lambda v: v * 0.6).filter(ImageFilter.GaussianBlur(h * 0.006)))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(shade, (0, int(-h * 0.004)))
    out.alpha_composite(layer)
    return out


def _snowman(size):
    """Снеговик в шапке и шарфе, size — высота в пикселях (уже увеличенная)."""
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
    # шапка
    hy, hr = balls[2][0] * h, balls[2][1] * size
    d.rectangle((cx - hr * 0.95, hy - hr * 0.95, cx + hr * 0.95, hy - hr * 0.72), fill=(30, 34, 48, 255))
    d.rectangle((cx - hr * 0.62, hy - hr * 2.0, cx + hr * 0.62, hy - hr * 0.8), fill=(30, 34, 48, 255))
    d.rectangle((cx - hr * 0.62, hy - hr * 1.05, cx + hr * 0.62, hy - hr * 0.85), fill=(205, 40, 55, 255))
    # глаза, рот, нос-морковка
    er = hr * 0.11
    for ex in (-0.35, 0.35):
        d.ellipse((cx + ex * hr - er, hy - hr * 0.25 - er, cx + ex * hr + er, hy - hr * 0.25 + er), fill=(25, 25, 30, 255))
    for k in range(5):
        a = math.pi * (0.25 + 0.125 * k)
        mx, my = cx + hr * 0.55 * math.cos(a), hy + hr * 0.05 + hr * 0.45 * math.sin(a)
        d.ellipse((mx - er * 0.7, my - er * 0.7, mx + er * 0.7, my + er * 0.7), fill=(25, 25, 30, 255))
    d.polygon([(cx, hy - hr * 0.08), (cx, hy + hr * 0.14), (cx + hr * 0.75, hy + hr * 0.06)], fill=(245, 130, 30, 255))
    # шарф
    sy = (balls[2][0] + balls[2][1] * 0.9) * h
    d.rounded_rectangle((cx - hr * 1.0, sy - hr * 0.16, cx + hr * 1.0, sy + hr * 0.16), radius=hr * 0.12, fill=(205, 40, 55, 255))
    d.rounded_rectangle((cx + hr * 0.35, sy, cx + hr * 0.7, sy + hr * 0.9), radius=hr * 0.1, fill=(185, 30, 45, 255))
    # пуговицы
    by, br = balls[1][0] * h, balls[1][1] * size
    for t in (-0.35, 0.05, 0.45):
        d.ellipse((cx - er, by + t * br - er, cx + er, by + t * br + er), fill=(25, 25, 30, 255))
    # руки-веточки
    ax = br * 0.95
    d.line((cx - ax, by - br * 0.1, cx - ax - br * 0.9, by - br * 0.75), fill=(110, 70, 40, 255), width=lw * 2)
    d.line((cx + ax, by - br * 0.1, cx + ax + br * 0.9, by - br * 0.75), fill=(110, 70, 40, 255), width=lw * 2)
    shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 90), mask=im.split()[3])
    shadow = shadow.filter(ImageFilter.GaussianBlur(size * 0.02))
    out = Image.new("RGBA", (w + int(size * 0.06), h), (0, 0, 0, 0))
    out.alpha_composite(shadow, (int(size * 0.04), 0))
    out.alpha_composite(im, (0, 0))
    return out


def _scene(w, h, seed, snow_kw, drift_h, snowman_h, lift=0.35):
    """Снег + снеговик + сугроб (сугроб поверх ног снеговика) на прозрачном слое w×h."""
    over = _snow_layer(w, h, seed, **snow_kw)
    sm = _snowman(snowman_h)
    x = int(w - sm.width - min(w, h) * 0.04)
    y = int(h - sm.height - h * drift_h * lift)
    over.alpha_composite(sm, (max(0, x), max(0, y)))
    over.alpha_composite(_drift(w, h, seed, drift_h))
    return over


def decorate(img, seed=2027):
    """Фото (логотип, предмет): снег по всей картинке, сугроб и снеговик в правом нижнем углу."""
    base = img.convert("RGBA")
    W, H = base.size
    w, h = W * SS, H * SS
    over = _scene(w, h, seed, {}, 0.05, min(w, h) * 0.24)
    over = over.resize((W, H), Image.LANCZOS)
    return Image.alpha_composite(base, over).convert("RGB")


def decorate_card(img, seed=2027):
    """Карточка с текстом (TOP-5, избранное, профиль): поверх текста только редкий мелкий снег,
    а снизу добавляется отдельная снежная полоса со снеговиком — ничего не закрывает."""
    base = img.convert("RGBA")
    W, H = base.size
    band = int(min(W, H) * 0.16)
    # продолжаем фон вниз: цвет нижней строки картинки, плавно чуть темнее
    bottom = base.crop((0, H - 1, W, H)).resize((1, 1), Image.LANCZOS).getpixel((0, 0))
    canvas = Image.new("RGBA", (W, H + band), bottom)
    shade = Image.linear_gradient("L").resize((W, band)).point(lambda v: v * 0.35)
    canvas.paste((0, 0, 0, 255), (0, H, W, H + band), mask=shade)
    canvas.alpha_composite(base, (0, 0))
    w, h = W * SS, (H + band) * SS
    unit = min(W, H) * SS
    top_of_band = H * SS
    edge = 0.05 * w
    zone = lambda x, y: y > top_of_band or x < edge or x > w - edge            # noqa: E731
    over = _scene(w, h, seed, dict(dots=35, flakes=10, dot_alpha=(70, 150), flake_zone=zone, unit=unit),
                  band * SS * 0.45 / h, band * SS * 1.05, lift=1.0)
    over = over.resize((W, H + band), Image.LANCZOS)
    return Image.alpha_composite(canvas, over).convert("RGB")


# ---------- для бота ----------
def festive_png(png: bytes) -> bytes:
    """Готовая карточка бота → та же карточка со снегом (если сейчас праздники)."""
    if not festive_on():
        return png
    try:
        out = io.BytesIO()
        decorate_card(Image.open(io.BytesIO(png))).save(out, "PNG", optimize=True)
        return out.getvalue()
    except Exception as e:
        logger.warning(f"Новогоднее оформление не наложилось: {e}")
        return png


def photo(path):
    """FSInputFile для фото: в праздники — украшенная копия (делается один раз), иначе оригинал."""
    if not festive_on():
        return FSInputFile(path)
    try:
        name = os.path.splitext(os.path.basename(path))[0] + ".jpg"
        target = os.path.join(CACHE_DIR, name)
        if not os.path.isfile(target) or os.path.getmtime(target) < os.path.getmtime(path):
            os.makedirs(CACHE_DIR, exist_ok=True)
            decorate(Image.open(path)).save(target, "JPEG", quality=90)
        return FSInputFile(target)
    except Exception as e:
        logger.warning(f"Новогоднее фото не сделано ({path}): {e}")
        return FSInputFile(path)
