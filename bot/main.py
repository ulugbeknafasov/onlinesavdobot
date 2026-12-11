import asyncio, logging, json
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from app.config import BOT_TOKEN, WEBAPP_URL, STORE_NAME, ADMIN_IDS
from app.db import init_db, Session, StoreSetting, Order
logging.basicConfig(level=logging.INFO)
dp=Dispatcher()

async def is_admin_user(user_id:int)->bool:
    if user_id in ADMIN_IDS: return True
    from sqlalchemy import select
    async with Session() as session:
        row=await session.scalar(select(StoreSetting).where(StoreSetting.key=='admin_ids'))
        if not row: return False
        try: return int(user_id) in {int(x) for x in json.loads(row.value)}
        except Exception: return False

@dp.callback_query(lambda c: c.data and (c.data.startswith('payment_ok:') or c.data.startswith('payment_no:')))
async def payment_decision(callback:CallbackQuery):
    if not callback.from_user or not await is_admin_user(callback.from_user.id):
        await callback.answer('Ruxsat yo‘q',show_alert=True); return
    action,raw_id=callback.data.split(':',1)
    try: order_id=int(raw_id)
    except ValueError: await callback.answer('Noto‘g‘ri buyurtma'); return
    approved=action=='payment_ok'; user_id=None; changed=False
    async with Session() as session:
        order=await session.get(Order,order_id)
        if not order: await callback.answer('Buyurtma topilmadi',show_alert=True); return
        if order.payment_status in ('Yetkazish puli to‘langan','To‘liq to‘langan','Tasdiqlandi','Rad etildi'):
            await callback.answer('Bu to‘lov avval ko‘rib chiqilgan',show_alert=True); return
        order.payment_status='Yetkazish puli to‘langan' if approved else 'Rad etildi'
        order.status='Buyurtma yig‘ilmoqda' if approved else 'To‘lov tasdiqlanishi kutilmoqda'
        user_id=order.user_tg_id; name=order.full_name; phone=order.phone; region=order.region; district=order.district
        fee=order.delivery_fee; total=order.product_total-order.discount_amount; items=json.loads(order.items_json or '[]')
        await session.commit(); changed=True
    await callback.answer('To‘lov tasdiqlandi' if approved else 'To‘lov bekor qilindi')
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.edit_caption(caption=(callback.message.caption or '')+'\n\n'+('✅ TO‘LOV TASDIQLANDI' if approved else '❌ TO‘LOV BEKOR QILINDI')) if callback.message.photo else await callback.message.edit_text((callback.message.text or '')+'\n\n'+('✅ TO‘LOV TASDIQLANDI' if approved else '❌ TO‘LOV BEKOR QILINDI'))
    except Exception: pass
    try:
        if not approved:
            await callback.bot.send_message(user_id,f'❌ Buyurtma #{order_id}: To‘lovingiz tasdiqlanmadi. Chekni tekshirib qayta yuboring.')
        else:
            await callback.bot.send_message(user_id,f'✅ Buyurtma #{order_id}: to‘lovingiz tasdiqlandi. Buyurtmangiz tayyorlanmoqda.')
            details=(f'📦 TASDIQLANGAN BUYURTMA #{order_id}\nXaridor: {name}\nTelefon: {phone}\nManzil: {region}, {district}\nMahsulotlar jami: {total:,} so‘m\nYetkazish: {fee:,} so‘m\n\nMahsulotlar:\n'+'\n'.join(f'• {i.get("title","Mahsulot")} × {i.get("quantity",1)} ({i.get("color","")} {i.get("size","")})' for i in items))
            kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Buyurtma tayyor',callback_data=f'order_ready:{order_id}')]])
            ids=set(ADMIN_IDS)
            async with Session() as session:
                row=await session.scalar(__import__('sqlalchemy').select(StoreSetting).where(StoreSetting.key=='admin_ids'))
                if row:
                    try: ids.update(int(x) for x in json.loads(row.value))
                    except Exception: pass
            for aid in ids:
                try: await callback.bot.send_message(aid,details,reply_markup=kb)
                except Exception: pass
            for item in items:
                if item.get('image_url'):
                    for aid in ids:
                        try:
                            photo=item['image_url']; photo=(WEBAPP_URL.rstrip('/')+photo if photo.startswith('/') else photo)
                            await callback.bot.send_photo(aid,photo,caption=f'Buyurtma #{order_id} · {item.get("title","Mahsulot")} · {item.get("color","")} {item.get("size","")} · {item.get("quantity",1)} dona')
                        except Exception: pass
    except Exception: pass

@dp.callback_query(lambda c: c.data and c.data.startswith('order_ready:'))
async def mark_order_ready(callback:CallbackQuery):
    if not callback.from_user or not await is_admin_user(callback.from_user.id):
        await callback.answer('Ruxsat yo‘q',show_alert=True); return
    try: order_id=int(callback.data.split(':',1)[1])
    except ValueError: await callback.answer('Noto‘g‘ri buyurtma'); return
    user_id=None; changed=False
    async with Session() as session:
        order=await session.get(Order,order_id)
        if not order: await callback.answer('Buyurtma topilmadi',show_alert=True); return
        if order.status!='Buyurtma yo‘lda':
            if order.status in ('Buyurtma bajarildi','Buyurtma qaytarildi','Bekor qilindi'):
                await callback.answer('Buyurtma yakunlangan',show_alert=True); return
            order.status='Buyurtma yo‘lda'; user_id=order.user_tg_id; changed=True
            await session.commit()
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.edit_text((callback.message.text or '')+'\n\n🚚 Buyurtma yo‘lda')
    except Exception: pass
    if changed and user_id:
        try: await callback.bot.send_message(user_id,f'🚚 Buyurtmangiz yo‘lda. Buyurtma #{order_id}.')
        except Exception: pass
    await callback.answer('Buyurtma yo‘lda' if changed else 'Holat avval yangilangan')

@dp.message(CommandStart())
async def start(message:Message):
    if not WEBAPP_URL.startswith('https://'):
        await message.answer('Do‘kon hozir sozlanmoqda. Iltimos, keyinroq urinib ko‘ring.')
        return
    app_url = WEBAPP_URL.rstrip('/') + '/?v=20261211-4'
    rows=[[InlineKeyboardButton(text='🛍 Do‘konni ochish',web_app=WebAppInfo(url=app_url))]]
    if message.from_user and await is_admin_user(message.from_user.id):
        rows.append([InlineKeyboardButton(text='⚙️ Admin panel',web_app=WebAppInfo(url=WEBAPP_URL.rstrip('/')+'/admin?v=20261211-4'))])
    kb=InlineKeyboardMarkup(inline_keyboard=rows)
    await message.answer(f'🛍 <b>{STORE_NAME}</b> do‘koniga xush kelibsiz!\n\nKatalogni ko‘rish va buyurtma berish uchun quyidagi tugmani bosing.',reply_markup=kb,parse_mode='HTML')
async def main():
    if not BOT_TOKEN: raise RuntimeError('BOT_TOKEN .env faylida kiritilmagan')
    await init_db()
    bot=Bot(BOT_TOKEN)
    try: await dp.start_polling(bot)
    finally: await bot.session.close()
if __name__=='__main__': asyncio.run(main())
