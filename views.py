"""Готовые «экраны»: избранное и «Популярное» (картинка топ-5 за всё время, пересобирается раз в неделю)."""

import asyncio
import json
import os
from datetime import timedelta
from aiogram import types
from aiogram.types import InlineKeyboardButton
from aiogram.types import InlineKeyboardMarkup

from books import BOOKS_DB, find_book_by_url
from core import API_HASH, API_ID, BASE_DIR, CHANNEL, TELETHON_READY, _telethon_lock, logger
from festive import current_theme, festive_png
from database import _mid_from_url, count_book_opens, get_favorites, get_top_books, get_votes, kv_get, kv_set, kz_today
from series import series_info
from keyboards import menu_button
from texts import LANG_FLAGS, tl, user_lang


def favorites_keyboard(favs, lang):
    """Строка на книгу: «📖 Название» (открыть) и «🗑» (удалить). Внизу — меню."""
    rows = []
    for favorite_id, sc, lg, bi, bn, bu in favs:
        rows.append([
            InlineKeyboardButton(text=f"{LANG_FLAGS.get(lg, '📖')} {bn[:34]}", callback_data=f"bm_{_mid_from_url(bu)}"),
            InlineKeyboardButton(text="🗑", callback_data=f"fav_del_id_{favorite_id}"),
        ])
    rows.append([menu_button(lang)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_favorites(message: types.Message, uid=None):
    """Показывает личную подборку пользователя, а не общий TOP библиотеки.
    uid нужен, когда вызываем из inline-кнопки: там message.from_user — это бот, а не пользователь."""
    uid = uid or message.from_user.id
    lang = user_lang(uid)
    favs = get_favorites(uid)
    if not favs:
        await message.answer(tl(lang, "fav_empty"), parse_mode="HTML",
                             reply_markup=InlineKeyboardMarkup(inline_keyboard=[[menu_button(lang)]]))
        return

    # Запись: id, subject_code, lang, book_idx, book_name, book_url
    entries = [{"title": row[4]} for row in favs]
    keyboard = favorites_keyboard(favs, lang)
    caption = tl(lang, "fav_caption", n=len(favs))
    try:
        png = await asyncio.to_thread(render_favorites_image, entries)
        await message.answer_photo(
            types.BufferedInputFile(png, filename="my_favorite_books.png"),
            caption=caption, parse_mode="HTML", reply_markup=keyboard,
        )
    except Exception as exc:
        logger.warning("Не удалось создать карточку избранного: %s", exc)
        await message.answer(caption, parse_mode="HTML", reply_markup=keyboard)

# ---------- Популярное ----------
def popular_week(today=None):
    """Прошлая полная неделя (пн–вс по времени Казахстана): ('YYYY-MM-DD' понедельника,
    'YYYY-MM-DD' следующего понедельника). Ключ кэша картинки: меняется в понедельник."""
    today = today or kz_today()
    this_monday = today - timedelta(days=today.weekday())
    return (this_monday - timedelta(days=7)).isoformat(), this_monday.isoformat()

def get_top_entries(limit=5, since=None, until=None):
    """Топ по открытиям (за всё время или за since <= day < until).
    Тома одной серии объединяются; сохраняем ID настоящей обложки."""
    merged = {}
    for url, name, opens in get_top_books(500, since, until):
        loc = find_book_by_url(url)
        if not loc:
            continue
        sc, lg, bi = loc
        book = BOOKS_DB.get(sc, {}).get(lg, [])[bi]
        info = series_info(book.get("message_id"))
        key = info["id"] if info else url
        title = info["title"] if info and info["title"] else name
        cover_id = book.get("photo_message_id")
        # лайки серии хранятся на первом томе (там же ⭐ и 👍/👎 карточки серии)
        vote_url = info["members"][0]["book"]["url"] if info else url
        e = merged.setdefault(key, {
            "title": title, "opens": 0, "loc": loc,
            "cover_message_id": cover_id,
            "likes": get_votes(vote_url)[0],
            "category": _book_category(book, sc, info),
            "post_mid": book.get("message_id"),      # пост книги в канале: для счётчика просмотров
        })
        e["opens"] += opens
        if not e.get("cover_message_id") and cover_id:
            e["cover_message_id"] = cover_id
    return sorted(merged.values(), key=lambda e: -e["opens"])[:limit]

def _book_category(book, subject_code, info=None):
    """Предмет для бейджа: хэштег поста (у серии — первого тома с подписью), иначе раздел каталога."""
    from stats_render.top5_card import subject_label
    caption = book.get("caption") or ""
    if not caption and info:
        caption = next((m["book"].get("caption") for m in info["members"] if m["book"].get("caption")), "")
    return subject_label(caption, subject_code)

def get_total_books():
    """Сколько файлов книг сейчас в каталоге (по уникальным постам канала)."""
    return len({b.get("message_id") or b.get("url")
                for langs in BOOKS_DB.values() for books in langs.values() for b in books})

def get_total_book_opens(since=None, until=None):
    """Сколько раз открывали карточки книг: за всё время или за since <= day < until."""
    return count_book_opens(since, until)

_cover_miss = set()      # посты без фото — повторно не запрашиваем

_post_views = {}         # message_id поста книги -> просмотры в канале (последнее известное значение)

def attach_post_views(entries):
    """Кладёт в записи топа просмотры постов из канала, если они уже известны."""
    for e in entries:
        views = _post_views.get(e.get("post_mid"))
        if views is not None:
            e["post_views"] = views

async def _cache_covers_impl(entries):
    """Скачивает настоящие фото обложек из канала в локальный кэш через Telethon
    и одним запросом берёт счётчики просмотров постов этих книг.

    Требует уже авторизованную Telethon-сессию (TELETHON_SESSION_STRING либо
    TELETHON_SESSION_PATH). Если сессии нет, бот продолжит работу с аккуратной
    заглушкой вместо выдуманной обложки.
    """
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    cache_dir = os.path.join(BASE_DIR, "covers", "cache")
    os.makedirs(cache_dir, exist_ok=True)
    missing = [e for e in entries if e.get("cover_message_id")
               and e["cover_message_id"] not in _cover_miss and not any(
        os.path.isfile(os.path.join(cache_dir, f"{e['cover_message_id']}.{ext}"))
        for ext in ("jpg", "png", "webp")
    )]
    view_ids = [int(e["post_mid"]) for e in entries if e.get("post_mid")]
    if not missing and not view_ids:
        return

    session_string = os.getenv("TELETHON_SESSION_STRING", "").strip()
    if session_string:
        session = StringSession(session_string)
    else:
        session = os.getenv("TELETHON_SESSION_PATH", os.path.join(BASE_DIR, "update_session"))
        if not os.path.isfile(str(session) + ".session"):
            logger.info("Обложки не загружены: авторизованная Telethon-сессия не найдена.")
            return

    client = TelegramClient(session, API_ID, API_HASH, lang_code="ru", system_lang_code="ru-RU")
    try:
        await client.connect()
        if not await client.is_user_authorized():
            logger.warning("Telethon-сессия не авторизована: обложки будут показаны при следующем запуске.")
            return
        if view_ids:
            try:                                   # один запрос на все 5 постов
                for msg in await client.get_messages(CHANNEL, ids=view_ids):
                    if msg is not None and getattr(msg, "views", None) is not None:
                        _post_views[msg.id] = int(msg.views)
            except Exception as views_error:
                logger.warning("Не удалось получить просмотры постов: %s", views_error)
        for entry in missing:
            message_id = int(entry["cover_message_id"])
            try:
                msg = await client.get_messages(CHANNEL, ids=message_id)
                if not msg or not msg.media:
                    _cover_miss.add(entry["cover_message_id"])
                    continue
                target = os.path.join(cache_dir, f"{message_id}.jpg")
                saved = await client.download_media(msg, file=target)
                if saved and os.path.isfile(saved):
                    logger.info("Обложка книги сохранена: %s", message_id)
            except Exception as cover_error:
                logger.warning("Не удалось получить обложку %s: %s", message_id, cover_error)
    finally:
        await client.disconnect()

async def cache_popular_book_covers(entries):
    """Обёртка: не мешает /update_books (общая сессия) и не вешает /popular дольше 45 секунд."""
    if not TELETHON_READY or _telethon_lock.locked():
        return                                  # нет ключей Telethon или сейчас идёт обновление каталога — обложки в следующий раз
    async with _telethon_lock:
        await asyncio.wait_for(_cache_covers_impl(entries), timeout=45)

def render_top_image(entries, total_opens=None):
    """Premium PNG через Pillow; никаких ИИ API или внешней генерации."""
    from stats_render.premium import render_top_image as _render
    return festive_png(_render(entries, get_total_book_opens() if total_opens is None else total_opens, get_total_books()))

def render_favorites_image(entries):
    """Личная карточка избранного — только названия, без обложек книг."""
    from stats_render.premium import render_favorites_image as _render
    return festive_png(_render(entries))

# Кэш готовой картинки: действует, пока не сменились неделя (popular_week) и праздничный стиль.
_popular_cache = {"week": None, "theme": None, "file_id": None, "keyboard": None, "caption": ""}

_popular_lock = asyncio.Lock()           # одновременные /popular не рисуют картинку по нескольку раз

_POPULAR_CAPTION = "📚 Adasan Library · TOP-5\n📊 Статистика за всё время"

_POPULAR_KV = "popular_cache"

def _save_popular_cache():
    """Готовая картинка хранится и в базе: после перезапуска бот не рисует её заново."""
    c = _popular_cache
    try:
        kv_set(_POPULAR_KV, json.dumps({
            "week": list(c["week"]), "theme": c["theme"], "file_id": c["file_id"], "caption": c["caption"],
            "keyboard": c["keyboard"].model_dump(exclude_none=True),
        }, ensure_ascii=False))
    except Exception as e:
        logger.warning("Кэш топ-5 не сохранён в базу: %s", e)

def _load_popular_cache():
    """Один раз после запуска достаёт картинку из базы (если она там есть)."""
    c = _popular_cache
    c["loaded"] = True
    try:
        raw = kv_get(_POPULAR_KV)
        if not raw:
            return
        d = json.loads(raw)
        c.update(week=tuple(d["week"]), theme=d["theme"], file_id=d["file_id"], caption=d["caption"],
                 keyboard=InlineKeyboardMarkup.model_validate(d["keyboard"]))
    except Exception as e:
        logger.warning("Кэш топ-5 из базы не прочитан: %s", e)

async def _send_popular_from_cache(bot, chat_id) -> bool:
    """Шлёт готовый топ-5 по file_id (без запросов к базе, без обложек и без рендера)."""
    c = _popular_cache
    if not c["file_id"] and not c.get("loaded"):
        _load_popular_cache()
    if not c["file_id"] or c["week"] != popular_week() or c["theme"] != current_theme():
        return False
    try:
        await bot.send_photo(chat_id, c["file_id"], caption=c["caption"])
        await bot.send_message(chat_id, "👇 Таңдаңыз / Выберите:", reply_markup=c["keyboard"])
        return True
    except Exception as e:
        logger.warning("Кэш топ-5 не сработал, строим заново: %s", e)
        c["file_id"] = None
        return False

_POPULAR_WAIT = ("⏳ Танымал кітаптар суреті дайындалуда, 1 минутқа дейін күтіңіз…\n"
                 "⏳ Готовлю картинку популярных книг, подождите до 1 минуты…")

_POPULAR_REFRESH = "♻️ Обновляю картинку популярных книг по свежей статистике, до 1 минуты…"

async def send_popular(message: types.Message, force: bool = False):
    """force=True (команда /popular от админа): кэш картинки не используется, рисуем заново,
    обложки, которые раньше не скачались, пробуем получить ещё раз."""
    bot, chat_id = message.bot, message.chat.id
    if not force and await _send_popular_from_cache(bot, chat_id):
        return
    # Картинки в кэше нет: сборка с обложками идёт до минуты — предупреждаем, что кнопка сработала.
    wait_msg = None
    try:
        wait_msg = await bot.send_message(chat_id, _POPULAR_REFRESH if force else _POPULAR_WAIT)
        await bot.send_chat_action(chat_id, "upload_photo")
    except Exception as e:
        logger.warning("Не удалось отправить сообщение ожидания: %s", e)
    try:
        await _send_popular_build(bot, chat_id, force)
    finally:
        if wait_msg:
            try:
                await wait_msg.delete()
            except Exception:
                pass

async def refresh_popular_weekly(bot, chat_id):
    """Вызывается раз в неделю (main.popular_weekly_loop): заново собирает топ по свежей статистике,
    присылает его админу и кладёт в кэш, чтобы пользователи сразу получали готовую картинку."""
    await bot.send_message(chat_id, "🗓 Новая неделя: обновил TOP-5 популярных книг 👇")
    await _send_popular_build(bot, chat_id, force=True)

async def _send_popular_build(bot, chat_id, force: bool = False):
    async with _popular_lock:
        if not force and await _send_popular_from_cache(bot, chat_id):   # пока ждали, кто-то уже обновил кэш
            return
        week, theme = popular_week(), current_theme()
        entries = get_top_entries(5)
        caption = _POPULAR_CAPTION
        if force:                                        # дать обложкам без фото ещё одну попытку
            for e in entries:
                _cover_miss.discard(e.get("cover_message_id"))
        if not entries:
            await bot.send_message(
                chat_id,
                "🔥 Әзірге танымал кітаптар жоқ / Пока нет популярных книг.\n\n"
                "Кітаптарды ашқан сайын тізім толады / Список наполнится, когда книги начнут открывать."
            )
            return

        photo_file_id = None
        try:
            # First run may fetch real cover photos from the existing Telegram channel.
            try:
                await cache_popular_book_covers(entries)
            except Exception as cover_error:
                logger.warning("Не удалось обновить кэш обложек: %s", cover_error)
            attach_post_views(entries)                   # без Telethon — последние известные или ничего

            png = await asyncio.to_thread(render_top_image, entries, get_total_book_opens())
            sent = await bot.send_photo(
                chat_id,
                types.BufferedInputFile(png, filename="adasan_library_top5.png"),
                caption=caption,
            )
            if sent.photo:
                photo_file_id = sent.photo[-1].file_id
        except Exception as e:
            logger.exception("Не удалось создать изображение рейтинга: %s", e)
            await bot.send_message(chat_id, "Не удалось сформировать изображение рейтинга. Попробуйте ещё раз позже.")

        buttons = []
        for e in entries:
            sc, lg, bi = e["loc"]
            buttons.append([InlineKeyboardButton(
                text=f"🔥 {e['opens']} · {e['title'][:30]}", callback_data=f"bk_{sc}_{lg}_{bi}")])
        buttons.append([menu_button()])
        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
        await bot.send_message(chat_id, "👇 Таңдаңыз / Выберите:", reply_markup=keyboard)

        if photo_file_id:                                  # кэшируем только удачный результат
            _popular_cache.update(week=week, theme=theme, file_id=photo_file_id, keyboard=keyboard, caption=caption)
            _save_popular_cache()
