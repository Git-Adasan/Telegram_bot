"""Обработчики каталога (/catalog)."""

from aiogram import types
from aiogram.filters import Command

from catalog import catalog_keyboard, catalog_text, send_catalog
from core import bot, dp
from texts import user_lang


@dp.message(Command("catalog"))
async def catalog_command(message: types.Message):
    await send_catalog(message)

@dp.callback_query(lambda c: c.data == "catalog_open")
async def catalog_open_callback(callback: types.CallbackQuery):
    lang = user_lang(callback.from_user.id)
    await bot.send_message(callback.message.chat.id, catalog_text(lang), reply_markup=catalog_keyboard(lang))
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.answer()
