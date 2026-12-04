"""Карточка /profile: аватар и имя пользователя, статистика, уровень, кнопки.

Рисуется программно на Pillow; общие приёмы (фон, стекло, свечение, шрифты)
берутся из top5_card, чтобы карточки бота были в одном стиле.
"""
from __future__ import annotations

import io
import math
import re
from typing import Any

from PIL import Image, ImageDraw

from stats_render.top5_card import (
    BASE_DIR, S, _background, _blurred, _font, _glass_panel, _hgradient, _icon_book,
    _logo, _rgba, _text_w, _vgradient, _wrap,
)

W, H = 1080, 1140
M = 36
OUT_SCALE = 1.25                  # итог 1350 px по ширине

# Палитра профиля
DEEP = (6, 21, 43)
ELECTRIC = (22, 139, 255)
CYAN = (53, 200, 255)
WHITE = (242, 247, 255)
MUTED = (156, 184, 216)
GOLD = (255, 209, 102)

_EMOJI = re.compile(r"[\U0001F000-\U0001FFFF←-⇿⌀-⏿☀-➿"
                    r"⬀-⯿︎️‍⃣]")

T = {
    "kz": {"title": "Менің профилім", "lang": "Тіл", "since": "Ботта: {since} бастап · {days} күн",
           "opened": "Ашылған кітаптар", "favs": "Таңдаулылар", "searches": "Іздеулер",
           "votes": "Бағалар", "wishes": "Күтілетін кітаптар", "users": "қолданушы",
           "subtitle": "Медициналық кітаптарды іздеу", "max": "Ең жоғары деңгейге жеттіңіз",
           "quote": "Білім — дәрігердің ең күшті құралы."},
    "ru": {"title": "Мой профиль", "lang": "Язык", "since": "В боте с {since} · {days} дн.",
           "opened": "Открыто книг", "favs": "В избранном", "searches": "Поисков",
           "votes": "Оценок", "wishes": "Жду книг", "users": "пользователей",
           "subtitle": "Поиск медицинских книг", "max": "Достигнут высший уровень",
           "quote": "Знание — главный инструмент врача."},
    "en": {"title": "My profile", "lang": "Language", "since": "With the bot since {since} · {days} days",
           "opened": "Books opened", "favs": "Favorites", "searches": "Searches",
           "votes": "Ratings", "wishes": "Waiting for books", "users": "users",
           "subtitle": "Medical book search", "max": "Top level reached",
           "quote": "Knowledge is a doctor's strongest tool."},
}


def clean(text: str) -> str:
    """Убирает эмодзи и HTML-теги: в DejaVu их нет, на картинке были бы квадратики."""
    text = re.sub(r"<[^>]+>", "", str(text or ""))
    return re.sub(r"\s+", " ", _EMOJI.sub("", text)).strip()


def _fit(text, kind, size, min_size, max_w):
    while size > min_size and _text_w(text, _font(kind, size)) > max_w:
        size -= 1
    font = _font(kind, size)
    while text and _text_w(text, font) > max_w:
        text = text[:-2] + "…"
    return text, font


# ---------------------------------------------------------------- иконки
def _i_person(d, cx, cy, s, c):
    r = s * 0.22
    d.ellipse((cx - r, cy - s * 0.42, cx + r, cy - s * 0.42 + 2 * r), fill=c)
    d.pieslice((cx - s * 0.42, cy - s * 0.02, cx + s * 0.42, cy + s * 0.8), 180, 360, fill=c)


def _i_people(d, cx, cy, s, c):
    _i_person(d, cx + s * 0.22, cy, s * 0.85, _rgba(c, 150))
    _i_person(d, cx - s * 0.12, cy + s * 0.04, s, c)


def _i_globe(d, cx, cy, s, c):
    r, w = s / 2, max(2, int(s * 0.08))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=c, width=w)
    d.ellipse((cx - r * 0.42, cy - r, cx + r * 0.42, cy + r), outline=c, width=w)
    d.line((cx - r, cy, cx + r, cy), fill=c, width=w)
    for k in (-0.5, 0.5):
        half = r * math.sqrt(1 - k * k) * 0.95
        d.line((cx - half, cy + k * r, cx + half, cy + k * r), fill=c, width=max(1, w - 1))


def _i_calendar(d, cx, cy, s, c):
    x0, y0, x1, y1 = cx - s * 0.45, cy - s * 0.36, cx + s * 0.45, cy + s * 0.44
    d.rounded_rectangle((x0, y0, x1, y1), s * 0.1, outline=c, width=max(2, int(s * 0.08)))
    d.rectangle((x0, y0, x1, y0 + s * 0.2), fill=c)
    for k in (-0.22, 0.22):
        d.line((cx + k * s, cy - s * 0.5, cx + k * s, cy - s * 0.26), fill=c, width=max(2, int(s * 0.1)))
    for row in range(2):
        for col in range(3):
            px, py = cx - s * 0.24 + col * s * 0.24, cy + s * 0.02 + row * s * 0.2
            d.rectangle((px - s * 0.05, py - s * 0.05, px + s * 0.05, py + s * 0.05), fill=c)


def _i_star(d, cx, cy, s, c):
    pts = []
    for i in range(10):
        r = s / 2 if i % 2 == 0 else s * 0.21
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a) + s * 0.04))
    d.polygon(pts, fill=c)


def _i_search(d, cx, cy, s, c):
    r, w = s * 0.3, max(2, int(s * 0.11))
    ox, oy = cx - s * 0.08, cy - s * 0.08
    d.ellipse((ox - r, oy - r, ox + r, oy + r), outline=c, width=w)
    d.line((ox + r * 0.7, oy + r * 0.7, cx + s * 0.44, cy + s * 0.44), fill=c, width=int(w * 1.4))


def _i_like(d, cx, cy, s, c):
    d.rounded_rectangle((cx - s * 0.46, cy - s * 0.04, cx - s * 0.24, cy + s * 0.44), s * 0.04, fill=c)
    d.rounded_rectangle((cx - s * 0.18, cy - s * 0.06, cx + s * 0.44, cy + s * 0.44), s * 0.12, fill=c)
    d.polygon([(cx - s * 0.18, cy), (cx - s * 0.02, cy - s * 0.46), (cx + s * 0.14, cy - s * 0.4),
               (cx + s * 0.1, cy - s * 0.06)], fill=c)


def _i_bell(d, cx, cy, s, c):
    d.pieslice((cx - s * 0.34, cy - s * 0.42, cx + s * 0.34, cy + s * 0.26), 180, 360, fill=c)
    d.polygon([(cx - s * 0.34, cy - s * 0.08), (cx + s * 0.34, cy - s * 0.08),
               (cx + s * 0.44, cy + s * 0.26), (cx - s * 0.44, cy + s * 0.26)], fill=c)
    r = s * 0.1
    d.ellipse((cx - r, cy + s * 0.3, cx + r, cy + s * 0.3 + 2 * r), fill=c)
    d.ellipse((cx - s * 0.05, cy - s * 0.5, cx + s * 0.05, cy - s * 0.4), fill=c)


def _i_bookmark(d, cx, cy, s, c):
    d.polygon([(cx - s * 0.3, cy - s * 0.5), (cx + s * 0.3, cy - s * 0.5), (cx + s * 0.3, cy + s * 0.5),
               (cx, cy + s * 0.24), (cx - s * 0.3, cy + s * 0.5)], fill=c)


def _i_bars(d, cx, cy, s, c):
    for k, h in ((-0.3, 0.45), (0, 0.7), (0.3, 0.95)):
        x = cx + k * s
        d.rounded_rectangle((x - s * 0.11, cy + s * 0.48 - h * s, x + s * 0.11, cy + s * 0.48), s * 0.04, fill=c)


def _i_chat(d, cx, cy, s, c):
    d.ellipse((cx - s * 0.5, cy - s * 0.4, cx + s * 0.5, cy + s * 0.34), fill=c)
    d.polygon([(cx - s * 0.32, cy + s * 0.18), (cx - s * 0.42, cy + s * 0.5), (cx - s * 0.06, cy + s * 0.3)], fill=c)
    for k in (-0.22, 0, 0.22):
        r = s * 0.065
        d.ellipse((cx + k * s - r, cy - s * 0.03 - r, cx + k * s + r, cy - s * 0.03 + r), fill=DEEP + (255,))


def _i_home(d, cx, cy, s, c):
    d.polygon([(cx, cy - s * 0.5), (cx + s * 0.52, cy - s * 0.02), (cx - s * 0.52, cy - s * 0.02)], fill=c)
    d.rectangle((cx - s * 0.36, cy - s * 0.06, cx + s * 0.36, cy + s * 0.46), fill=c)
    d.rectangle((cx - s * 0.1, cy + s * 0.12, cx + s * 0.1, cy + s * 0.46), fill=DEEP + (255,))


def _glow_icon(img, fn, cx, cy, s, color):
    """Иконка с мягким свечением своего цвета."""
    _blurred(img, (cx - s, cy - s, cx + s, cy + s), s * 0.18,
             lambda d, ox, oy: fn(d, cx + ox, cy + oy, s, _rgba(color, 170)))
    fn(ImageDraw.Draw(img), cx, cy, s, color + (255,))


# ---------------------------------------------------------------- элементы
def _decor(img):
    """Фоновая атмосфера справа сверху: талисман Dr.Wolf, сильно приглушённый."""
    path = BASE_DIR / "adasan.jpg"
    if not path.is_file():
        return
    try:
        with Image.open(path) as im:
            art = im.convert("RGB").resize((S(560), S(560)), Image.Resampling.LANCZOS)
    except Exception:
        return
    size = art.size
    k = 8
    mask = Image.new("L", (size[0] // k, size[1] // k), 0)
    ImageDraw.Draw(mask).ellipse((size[0] // k * 0.12, size[1] // k * 0.08,
                                  size[0] // k * 0.95, size[1] // k * 0.9), fill=62)
    from PIL import ImageFilter
    mask = mask.filter(ImageFilter.GaussianBlur(size[0] / k * 0.12)).resize(size, Image.Resampling.BICUBIC)
    layer = art.convert("RGBA")
    layer.putalpha(mask)
    img.alpha_composite(layer, (S(W - 520), -S(70)))


def _avatar(img, cx, cy, r, data: bytes | None, name: str):
    _blurred(img, (cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5), r * 0.2,
             lambda d, ox, oy: d.ellipse((cx - r * 1.07 + ox, cy - r * 1.07 + oy, cx + r * 1.07 + ox,
                                          cy + r * 1.07 + oy), outline=CYAN + (230,), width=int(r * 0.1)))
    size = int(r * 2)
    src = None
    if data:
        try:
            with Image.open(io.BytesIO(data)) as im:
                src = im.convert("RGB")
        except Exception:
            src = None
    if src is not None:
        side = min(src.size)
        left, top = (src.width - side) // 2, (src.height - side) // 2
        src = src.crop((left, top, left + side, top + side)).resize((size, size), Image.Resampling.LANCZOS)
        src = src.convert("RGBA")
    else:                                       # фото скрыто или его нет: инициалы на градиенте
        src = _vgradient((size, size), (40, 150, 255, 255), (10, 50, 130, 255))
        letters = "".join(w[0] for w in name.split()[:2]).upper() or "?"
        ImageDraw.Draw(src).text((size / 2, size / 2), letters, font=_font("bold", r / S(1) * 0.72),
                                 fill=WHITE + (255,), anchor="mm")
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size - 1, size - 1), fill=255)
    img.paste(src, (int(cx - r), int(cy - r)), m)
    d = ImageDraw.Draw(img)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(130, 210, 255, 255), width=S(3))
    ro = r + S(8)
    d.ellipse((cx - ro, cy - ro, cx + ro, cy + ro), outline=ELECTRIC + (150,), width=S(1.5))


def _pill(img, box, accent=ELECTRIC, glow=0.25):
    x0, y0, x1, y1 = box
    _glass_panel(img, box, (y1 - y0) / 2, accent, glow=glow,
                 fill_top=(22, 52, 100, 215), fill_bottom=(8, 24, 54, 230), border_alpha=170)


def _header(img, p):
    t = T[p["lang"]]
    cx, cy, r = S(M + 104), S(M + 108), S(96)
    _avatar(img, cx, cy, r, p.get("avatar"), p["name"])
    # Значок бота на краю аватара, как отметка Telegram
    _logo(img, cx + r * 0.72, cy + r * 0.72, S(30))

    d = ImageDraw.Draw(img)
    tx = S(M + 236)
    max_w = S(W - M) - tx
    name, fname = _fit(p["name"], "bold", 54, 30, max_w)
    base = S(118) if p.get("username") else S(140)      # без @username имя ниже, высота шапки та же
    _blurred(img, (tx, base - S(48), tx + _text_w(name, fname), base + S(22)), S(10), lambda dd, ox, oy: dd.text(
        (tx + ox, base + oy), name, font=fname, fill=ELECTRIC + (170,), anchor="ls"))
    d = ImageDraw.Draw(img)
    d.text((tx, base), name, font=fname, fill=WHITE + (255,), anchor="ls")
    if p.get("username"):
        d.text((tx + S(2), S(154)), "@" + p["username"], font=_font("regular", 24), fill=MUTED + (255,), anchor="ls")
    y_line = S(176)
    line = _hgradient((int(max_w * 0.8), S(2)), CYAN + (210,), CYAN + (0,))
    img.alpha_composite(line, (int(tx), int(y_line)))

    # Плашка бота и число пользователей
    y0, h = y_line + S(20), S(48)
    f_b, f_r = _font("bold", 20), _font("regular", 19)
    sub = t["subtitle"]
    w1 = S(32) + _text_w("Dr.Wolf", f_b) + S(14) + _text_w(sub, f_r) + S(26)
    box1 = (tx, y0, tx + w1, y0 + h)
    _pill(img, box1)
    d = ImageDraw.Draw(img)
    d.text((tx + S(22), y0 + h / 2), "Dr.Wolf", font=f_b, fill=WHITE + (255,), anchor="lm")
    sx = tx + S(22) + _text_w("Dr.Wolf", f_b) + S(14)
    d.line((sx - S(7), y0 + S(14), sx - S(7), y0 + h - S(14)), fill=MUTED + (120,), width=S(1))
    d.text((sx + S(4), y0 + h / 2), sub, font=f_r, fill=(205, 225, 248, 255), anchor="lm")
    if p.get("total_users"):
        label = f"{p['total_users']} {t['users']}"
        x2 = box1[2] + S(14)
        w2 = S(62) + _text_w(label, f_b) + S(22)
        if x2 + w2 <= S(W - M):
            _pill(img, (x2, y0, x2 + w2, y0 + h), CYAN)
            _glow_icon(img, _i_people, x2 + S(34), y0 + h / 2 - S(2), S(24), CYAN)
            ImageDraw.Draw(img).text((x2 + S(56), y0 + h / 2), label, font=f_b, fill=WHITE + (255,), anchor="lm")
    return y0 + h


def _profile_panel(img, p, top):
    t = T[p["lang"]]
    box = (S(M), top, S(W - M), top + S(470))
    _glass_panel(img, box, S(30), CYAN, glow=0.45)
    d = ImageDraw.Draw(img)
    x0 = S(M + 34)
    # Заголовок
    hy = top + S(48)
    _glow_icon(img, _i_person, x0 + S(18), hy, S(34), ELECTRIC)
    d = ImageDraw.Draw(img)
    d.text((x0 + S(54), hy), t["title"], font=_font("bold", 36), fill=WHITE + (255,), anchor="lm")
    sep = _hgradient((S(560), S(2)), CYAN + (170,), CYAN + (0,))
    img.alpha_composite(sep, (x0, int(hy + S(34))))

    col_r = S(M + 628)
    lab, num = _font("regular", 25), _font("bold", 30)
    # Язык и дата входа
    rows = [(_i_globe, CYAN, f"{t['lang']}: {p['lang_name']}"),
            (_i_calendar, CYAN, t["since"].format(since=p["since"], days=p["days"]))]
    y = hy + S(80)
    for fn, col, text in rows:
        _glow_icon(img, fn, x0 + S(18), y, S(30), col)
        text, f = _fit(text, "regular", 25, 18, col_r - x0 - S(80))
        ImageDraw.Draw(img).text((x0 + S(54), y), text, font=f, fill=WHITE + (255,), anchor="lm")
        y += S(48)
    img.alpha_composite(_hgradient((S(560), S(2)), (255, 255, 255, 50), (255, 255, 255, 0)), (x0, int(y - S(16))))

    stats = [
        (_icon_book_wrap, CYAN, t["opened"], p["opened"]),
        (_i_star, GOLD, t["favs"], p["favs"]),
        (_i_search, CYAN, t["searches"], p["searches"]),
        (_i_like, GOLD, t["votes"], p["votes"]),
        (_i_bell, GOLD, t["wishes"], p["wishes"]),
    ]
    y += S(22)
    for i, (fn, col, label, value) in enumerate(stats):
        _glow_icon(img, fn, x0 + S(18), y, S(30), col)
        d = ImageDraw.Draw(img)
        label, f = _fit(label, "regular", 25, 18, col_r - x0 - S(170))
        d.text((x0 + S(54), y), label, font=f, fill=(222, 234, 250, 255), anchor="lm")
        d.text((col_r - S(40), y), f"{int(value):,}".replace(",", " "), font=num,
               fill=WHITE + (255,), anchor="rm")
        if i < len(stats) - 1:
            for k in range(int(x0 + S(54)), int(col_r - S(40)), S(10)):
                d.ellipse((k, y + S(22), k + S(2), y + S(24)), fill=(255, 255, 255, 30))
        y += S(46)

    # Вертикальный разделитель и правая колонка
    d = ImageDraw.Draw(img)
    d.line((col_r, top + S(30), col_r, top + S(440)), fill=(120, 190, 255, 60), width=S(1.5))
    rx0, rx1 = col_r + S(24), S(W - M - 24)
    rcx = (rx0 + rx1) / 2
    fq = _font("regular", 27)
    lines, _ = _wrap(t["quote"], fq, rx1 - rx0 - S(20), 3)
    qy = top + S(70)
    for ln in lines:
        _italic(img, (rcx, qy), ln, fq, (190, 222, 255, 255))
        qy += S(38)
    _pulse(img, rx0, rx1, top + S(222))
    _books(img, rx0, rx1, top + S(276))
    return box[3]


def _icon_book_wrap(d, cx, cy, s, c):
    _icon_book(d, cx, cy, s * 1.05, c)


def _italic(img, center, text, font, fill, shear=0.2):
    w = int(_text_w(text, font)) + S(30)
    h = int(font.size * 1.5)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((S(15), h * 0.72), text, font=font, fill=fill, anchor="ls")
    layer = layer.transform(layer.size, Image.Transform.AFFINE, (1, shear, -shear * h * 0.72, 0, 1, 0),
                            resample=Image.Resampling.BICUBIC)
    cx, cy = center
    img.alpha_composite(layer, (int(cx - w / 2), int(cy - h * 0.72)))


def _pulse(img, x0, x1, y):
    """Кардиограмма: прямая с одним комплексом QRS посередине."""
    mid = (x0 + x1) / 2
    pts = [(x0, y), (mid - S(60), y), (mid - S(44), y - S(10)), (mid - S(32), y), (mid - S(20), y),
           (mid - S(10), y - S(46)), (mid + S(4), y + S(30)), (mid + S(16), y - S(16)), (mid + S(26), y),
           (mid + S(40), y), (mid + S(52), y - S(12)), (mid + S(66), y), (x1, y)]
    _blurred(img, (x0, y - S(60), x1, y + S(40)), S(5),
             lambda d, ox, oy: d.line([(px + ox, py + oy) for px, py in pts], fill=CYAN + (200,), width=S(5)))
    ImageDraw.Draw(img).line(pts, fill=(170, 235, 255, 255), width=S(2.2), joint="curve")


def _books(img, x0, x1, y):
    """Стопка учебников с подписями на корешках."""
    titles = ("Anatomy", "Pathophysiology", "Internal Medicine")
    f = _font("semi", 19)
    bh, gap = S(44), S(8)
    for i, title in enumerate(titles):
        shift = S((1 - i) * 14)
        bx0, bx1 = x0 + S(20) + shift, x1 - S(10) + shift - S(20)
        by = y + i * (bh + gap)
        _blurred(img, (bx0, by, bx1, by + bh), S(6), lambda d, ox, oy, a=bx0, b=bx1, c=by: d.rounded_rectangle(
            (a + ox, c + S(6) + oy, b + ox, c + bh + S(6) + oy), S(6), fill=(0, 0, 0, 160)))
        body = _vgradient((int(bx1 - bx0), bh), (36, 74, 140, 255), (12, 30, 70, 255))
        m = Image.new("L", body.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, body.width - 1, bh - 1), S(6), fill=255)
        img.paste(body, (int(bx0), int(by)), m)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((bx0, by, bx1, by + bh), S(6), outline=(110, 180, 255, 150), width=S(1.2))
        for k in (S(14), int(bx1 - bx0) - S(14)):
            d.line((bx0 + k, by + S(6), bx0 + k, by + bh - S(6)), fill=GOLD + (150,), width=S(1.5))
        _plus(d, bx0 + S(38), by + bh / 2, S(16), (200, 225, 255, 230))
        d.text((bx0 + S(60), by + bh / 2), title, font=f, fill=(225, 238, 255, 255), anchor="lm")


def _plus(d, cx, cy, s, c):
    a, b = s * 0.16, s * 0.5
    d.rectangle((cx - a, cy - b, cx + a, cy + b), fill=c)
    d.rectangle((cx - b, cy - a, cx + b, cy + a), fill=c)


def _level_panel(img, p, top):
    box = (S(M), top, S(W - M), top + S(112))
    _glass_panel(img, box, S(26), ELECTRIC, glow=0.35)
    x0 = S(M + 30)
    cy = top + S(56)
    _glow_icon(img, _i_bookmark, x0 + S(14), cy, S(38), ELECTRIC)
    d = ImageDraw.Draw(img)
    head, name = p["level_head"], p["level_name"]
    fr, fb = _font("regular", 28), _font("bold", 28)
    tx = x0 + S(48)
    d.text((tx, cy - S(6)), head + ": ", font=fr, fill=WHITE + (255,), anchor="ls")
    name_x = tx + _text_w(head + ": ", fr)
    name, fb = _fit(name, "bold", 28, 20, S(M + 560) - name_x)
    d.text((name_x, cy - S(6)), name, font=fb, fill=WHITE + (255,), anchor="ls")
    note, fn = _fit(p["level_next"], "regular", 21, 16, S(M + 560) - tx)
    _italic(img, (tx + _text_w(note, fn) / 2 + S(8), cy + S(28)), note, fn, MUTED + (255,), shear=0.18)

    # Прогресс-бар внутри текущего уровня
    bx0, bx1, bh = S(M + 600), S(W - M - 150), S(22)
    by = cy - bh / 2
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((bx0, by, bx1, by + bh), bh / 2, fill=(12, 30, 62, 255), outline=(90, 150, 230, 120),
                        width=S(1))
    frac = max(0.0, min(1.0, p["progress"]))
    if frac > 0:
        fw = max(int(bh), int((bx1 - bx0) * frac))
        _blurred(img, (bx0, by, bx0 + fw, by + bh), S(7), lambda dd, ox, oy: dd.rounded_rectangle(
            (bx0 + ox, by + oy, bx0 + fw + ox, by + bh + oy), bh / 2, fill=CYAN + (170,)))
        bar = _hgradient((fw, int(bh)), ELECTRIC + (255,), CYAN + (255,))
        bar.alpha_composite(_vgradient((fw, int(bh) // 2), (255, 255, 255, 70), (255, 255, 255, 0)))
        m = Image.new("L", bar.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, fw - 1, int(bh) - 1), bh / 2, fill=255)
        img.paste(bar, (int(bx0), int(by)), m)
    # Процент в отдельной капсуле
    px0, px1 = S(W - M - 128), S(W - M - 26)
    _pill(img, (px0, cy - S(26), px1, cy + S(26)), CYAN, glow=0.2)
    ImageDraw.Draw(img).text(((px0 + px1) / 2, cy), f"{round(frac * 100)}%", font=_font("bold", 24),
                             fill=WHITE + (255,), anchor="mm")
    return box[3]


def _buttons(img, p, top):
    gap = S(14)
    total = S(W - 2 * M)
    bw = (total - 3 * gap) / 4
    bh = S(70)
    specs = [(_i_star, GOLD, p["btn_fav"]), (_i_bars, CYAN, p["btn_history"]),
             (_i_globe, CYAN, p["btn_lang"]), (_i_chat, CYAN, p["btn_feedback"])]
    for i, (fn, col, label) in enumerate(specs):
        x0 = S(M) + i * (bw + gap)
        box = (x0, top, x0 + bw, top + bh)
        _glass_panel(img, box, S(20), ELECTRIC, glow=0.2, fill_top=(20, 48, 96, 210),
                     fill_bottom=(8, 22, 50, 225), border_alpha=160)
        label, f = _fit(label, "semi", 20, 14, bw - S(70))
        content = S(34) + S(10) + _text_w(label, f)
        sx = x0 + (bw - content) / 2
        _glow_icon(img, fn, sx + S(17), top + bh / 2, S(28), col)
        ImageDraw.Draw(img).text((sx + S(44), top + bh / 2), label, font=f, fill=WHITE + (255,), anchor="lm")
    y = top + bh + S(16)
    box = (S(M), y, S(W - M), y + bh)
    _glass_panel(img, box, S(22), CYAN, glow=0.3, fill_top=(22, 54, 104, 210), fill_bottom=(8, 22, 50, 225))
    f = _font("bold", 28)
    content = S(40) + S(16) + _text_w(p["btn_menu"], f)
    sx = S(W / 2) - content / 2
    _glow_icon(img, _i_home, sx + S(20), y + bh / 2, S(36), CYAN)
    ImageDraw.Draw(img).text((sx + S(56), y + bh / 2), p["btn_menu"], font=f, fill=WHITE + (255,), anchor="lm")
    return y + bh


def _footer(img, top):
    d = ImageDraw.Draw(img)
    f = _font("semi", 24)
    text = "@LIBRARY_ADASAN"
    cx, cy = S(W / 2), top + S(36)
    tw = _text_w(text, f) + S(4) * (len(text) - 1)
    x = cx - tw / 2
    for ch in text:
        d.text((x, cy), ch, font=f, fill=(120, 200, 255, 255), anchor="lm")
        x += _text_w(ch, f) + S(4)
    ln = S(160)
    img.alpha_composite(_hgradient((ln, S(2)), CYAN + (0,), CYAN + (200,)), (int(cx - tw / 2 - S(24) - ln), int(cy)))
    img.alpha_composite(_hgradient((ln, S(2)), CYAN + (200,), CYAN + (0,)), (int(cx + tw / 2 + S(24)), int(cy)))


def render(p: dict[str, Any]) -> bytes:
    """p: name, username, avatar (bytes|None), lang, lang_name, since, days, opened, favs, searches,
    votes, wishes, total_users, level_head, level_name, level_next, progress (0..1), btn_* подписи."""
    p = dict(p)
    p["name"] = clean(p.get("name")) or ("@" + p["username"] if p.get("username") else "User")
    for key in ("lang_name", "level_head", "level_name", "level_next",
                "btn_fav", "btn_history", "btn_lang", "btn_feedback", "btn_menu"):
        p[key] = clean(p.get(key, ""))
    img = _background(S(W), S(H))
    _decor(img)
    y = _header(img, p)
    y = _profile_panel(img, p, y + S(34))
    y = _level_panel(img, p, y + S(22))
    y = _buttons(img, p, y + S(24))
    _footer(img, y + S(8))
    out = img.convert("RGB").resize((int(W * OUT_SCALE), int(H * OUT_SCALE)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()
