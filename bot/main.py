import asyncio, logging
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from app.config import BOT_TOKEN, WEBAPP_URL, STORE_NAME, ADMIN_IDS
from app.db import init_db
logging.basicConfig(level=logging.INFO)
dp=Dispatcher()
@dp.message(CommandStart())
async def start(message:Message):
    if not WEBAPP_URL.startswith('https://'):
        await message.answer('Do‘kon hozir sozlanmoqda. Iltimos, keyinroq urinib ko‘ring.')
        return
    app_url = WEBAPP_URL.rstrip('/') + '/?v=20261210-2'
    rows=[[InlineKeyboardButton(text='🛍 Do‘konni ochish',web_app=WebAppInfo(url=app_url))]]
    if message.from_user and message.from_user.id in ADMIN_IDS:
        rows.append([InlineKeyboardButton(text='⚙️ Admin panel',web_app=WebAppInfo(url=WEBAPP_URL.rstrip('/')+'/admin?v=20261210-2'))])
    kb=InlineKeyboardMarkup(inline_keyboard=rows)
    await message.answer(f'🛍 <b>{STORE_NAME}</b> do‘koniga xush kelibsiz!\n\nKatalogni ko‘rish va buyurtma berish uchun quyidagi tugmani bosing.',reply_markup=kb,parse_mode='HTML')
async def main():
    if not BOT_TOKEN: raise RuntimeError('BOT_TOKEN .env faylida kiritilmagan')
    await init_db()
    bot=Bot(BOT_TOKEN)
    try: await dp.start_polling(bot)
    finally: await bot.session.close()
if __name__=='__main__': asyncio.run(main())
