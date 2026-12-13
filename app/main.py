import json, hashlib, hmac, time, asyncio, logging, os, uuid, re
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qsl
from fastapi import FastAPI, HTTPException, Header, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, desc, func, update, delete, or_, cast, String
from sqlalchemy.exc import IntegrityError
from app.config import BOT_TOKEN, ADMIN_IDS, CONTACT_TELEGRAM_URL
from aiogram import Bot, F
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.types import FSInputFile
from bot.main import dp as telegram_dp
from app.db import Session, init_db, User, Product, ProductVariant, DeliveryTariff, Order, Advertisement, PaymentMethod, PromoCode, PromoRedemption, StoreSetting, StockMovement, OrderTelegramMessage
BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR=BASE_DIR/'web'; UPLOAD_DIR=BASE_DIR/'uploads'; UPLOAD_DIR.mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO)
telegram_bot=None; telegram_task=None
@asynccontextmanager
async def lifespan(app: FastAPI):
    global telegram_bot, telegram_task
    await init_db()
    if BOT_TOKEN:
        telegram_bot=Bot(BOT_TOKEN)
        telegram_task=asyncio.create_task(telegram_dp.start_polling(telegram_bot,handle_signals=False,close_bot_session=False),name='telegram-polling')
        logging.info('Telegram polling background task started')
    else: logging.error('BOT_TOKEN is missing; Telegram bot polling is disabled')
    try: yield
    finally:
        if telegram_task:
            telegram_task.cancel()
            try: await telegram_task
            except asyncio.CancelledError: pass
        if telegram_bot: await telegram_bot.session.close()
app=FastAPI(title='OnlineXarid API',lifespan=lifespan)
class Checkout(BaseModel):
    full_name:str; phone:str; region:str; district:str; items:list[dict]; promo_code:str=''
class VariantIn(BaseModel):
    color:str=''; color_hex:str='#999999'; size:str=''; stock:int=Field(ge=0); image_url:str=''; images:list[str]=[]
class ProductIn(BaseModel):
    title:str; description:str=''; price:int=Field(ge=0); old_price:int=0; image_url:str=''; images:list[str]=[]; video_url:str=''; category:str='Boshqa'; stock:int=Field(ge=0); active:bool=True; variants:list[VariantIn]=[]
class TariffIn(BaseModel): min_items:int=Field(ge=1); price:int=Field(ge=0)
class AdIn(BaseModel): title:str=''; subtitle:str=''; image_url:str; product_code:str; active:bool=True; position:int=0
class ProfileIn(BaseModel): full_name:str; father_name:str=''; birth_date:str=''; gender:str=''; phone:str=''
def verify_init_data(raw:str):
    if not raw or not BOT_TOKEN: raise HTTPException(401,'Telegram sessiyasi topilmadi')
    data=dict(parse_qsl(raw,keep_blank_values=True)); received=data.pop('hash',None)
    if not received: raise HTTPException(401,'Noto‘g‘ri Telegram ma’lumoti')
    check='\n'.join(f'{k}={v}' for k,v in sorted(data.items())); secret=hmac.new(b'WebAppData',BOT_TOKEN.encode(),hashlib.sha256).digest(); expected=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,received): raise HTTPException(401,'Telegram tekshiruvi muvaffaqiyatsiz')
    auth_date=int(data.get('auth_date','0'))
    if time.time()-auth_date>86400: raise HTTPException(401,'Telegram sessiyasi eskirgan')
    try: return json.loads(data['user'])
    except Exception: raise HTTPException(401,'Foydalanuvchi ma’lumoti topilmadi')
async def current_user(raw:str):
    tg=verify_init_data(raw)
    async with Session() as s:
        u=await s.scalar(select(User).where(User.tg_id==tg['id']))
        if not u: u=User(tg_id=tg['id'],full_name='',username=tg.get('username',''),registered=False);s.add(u);await s.commit()
    return tg
async def require_admin(raw:str):
    u=await current_user(raw)
    allowed=set(ADMIN_IDS)
    async with Session() as s:
        row=await s.scalar(select(StoreSetting).where(StoreSetting.key=='admin_ids'))
        if row:
            try: allowed.update(int(x) for x in json.loads(row.value))
            except Exception: pass
    if u['id'] not in allowed: raise HTTPException(403,'Admin ruxsati kerak')
    return u

async def get_admin_chat_ids():
    ids=set(int(x) for x in ADMIN_IDS if str(x).isdigit())
    async with Session() as s:
        row=await s.scalar(select(StoreSetting).where(StoreSetting.key=='admin_ids'))
        if row:
            try: ids.update(int(x) for x in json.loads(row.value) if int(x)>0)
            except Exception: pass
    return sorted(ids)

def order_items_text(items):
    lines=[]
    for item in items:
        title=str(item.get('title') or 'Mahsulot')
        qty=int(item.get('quantity') or 1)
        price=int(item.get('unit_price') or 0)
        variant=' · '.join(x for x in [str(item.get('color') or ''),str(item.get('size') or '')] if x)
        lines.append(f"• {title} × {qty} — {price:,} so‘m"+(f" ({variant})" if variant else ''))
    return '\n'.join(lines) or 'Mahsulot ma’lumoti mavjud emas'

def payment_breakdown(order):
    total=max(0,int(order.product_total or 0)-int(order.discount_amount or 0)+int(order.delivery_fee or 0))
    if order.payment_status=='To‘liq to‘langan' or order.status=='Buyurtma bajarildi':
        paid=total
    elif order.payment_status in ('Yetkazish puli to‘langan','Faqat yetkazish puli to‘langan'):
        paid=min(total,max(0,int(order.delivery_fee or 0)))
    else:
        paid=0
    return {'total_amount':total,'paid_amount':paid,'remaining_amount':max(0,total-paid),'pay_now_amount':max(0,int(order.delivery_fee or 0))}

def payment_review_caption(order_id:int, order, approved:bool) -> str:
    totals = payment_breakdown(order)
    status = '✅ To‘lov tasdiqlandi' if approved else '❌ To‘lov rad etildi'
    return (
        f'🧾 Buyurtma #{order_id} — to‘lov cheki\n'
        f'📦 Pochta puli: {totals["pay_now_amount"]:,} so‘m\n'
        f'🚚 Mahsulot puli yetkazilganda to‘lanadi.\n\n'
        f'{status}'
    )

async def notify_admins_text(message:str):
    if not telegram_bot: return
    for admin_id in await get_admin_chat_ids():
        try: await telegram_bot.send_message(admin_id,message)
        except Exception as exc: logging.warning('Admin %s ga xabar yuborilmadi: %s',admin_id,exc)

async def notify_admins_photo(photo_value:str, caption:str, admin_ids=None, reply_markup=None):
    if not telegram_bot or not photo_value: return
    ids=admin_ids if admin_ids is not None else await get_admin_chat_ids()
    photo=str(photo_value)
    try:
        if photo.startswith(('http://','https://')):
            source=photo
        else:
            rel=photo.lstrip('/')
            path=(BASE_DIR/rel).resolve()
            if not path.exists() and photo.startswith('/uploads/'):
                path=(UPLOAD_DIR/Path(photo).name).resolve()
            if not path.exists(): return
            source=FSInputFile(path)
        for admin_id in ids:
            try: await telegram_bot.send_photo(admin_id,source,caption=caption[:1024],reply_markup=reply_markup)
            except Exception as exc: logging.warning('Admin %s ga rasm yuborilmadi: %s',admin_id,exc)
    except Exception as exc:
        logging.warning('Adminlarga rasm yuborishda xato: %s',exc)
async def save_order_telegram_message(order_id:int, chat_id:int, message_id:int, kind:str="admin_order"):
    async with Session() as s:
        row=await s.scalar(select(OrderTelegramMessage).where(
            OrderTelegramMessage.order_id==order_id,
            OrderTelegramMessage.chat_id==chat_id,
            OrderTelegramMessage.kind==kind))
        if row:
            row.message_id=message_id
        else:
            s.add(OrderTelegramMessage(order_id=order_id,chat_id=chat_id,message_id=message_id,kind=kind))
        await s.commit()

async def edit_order_telegram_messages(order_id:int, text_value:str, keyboard=None, kind:str="admin_order"):
    if not telegram_bot: return
    async with Session() as s:
        rows=(await s.scalars(select(OrderTelegramMessage).where(
            OrderTelegramMessage.order_id==order_id,
            OrderTelegramMessage.kind==kind))).all()
        refs=[(r.chat_id,r.message_id) for r in rows]
    for chat_id,message_id in refs:
        try:
            await telegram_bot.edit_message_caption(chat_id=chat_id,message_id=message_id,caption=text_value[:1024],reply_markup=keyboard)
        except Exception:
            try:
                await telegram_bot.edit_message_text(chat_id=chat_id,message_id=message_id,text=text_value[:4096],reply_markup=keyboard)
            except Exception as exc:
                logging.warning("Telegram buyurtma xabarini tahrirlashda xato: %s",exc)

async def send_admin_payment_card(order_id:int, image_url:str, caption:str, keyboard):
    if not telegram_bot: return
    for admin_id in await get_admin_chat_ids():
        try:
            photo=str(image_url)
            if photo.startswith(("http://","https://")): source=photo
            else:
                path=(BASE_DIR/photo.lstrip("/")).resolve()
                if not path.exists() and photo.startswith("/uploads/"): path=(UPLOAD_DIR/Path(photo).name).resolve()
                if not path.exists(): continue
                source=FSInputFile(path)
            msg=await telegram_bot.send_photo(admin_id,source,caption=caption[:1024],reply_markup=keyboard)
            await save_order_telegram_message(order_id,admin_id,msg.message_id,"payment")
        except Exception as exc:
            logging.warning("Admin chek xabarini yuborishda xato: %s",exc)

async def send_admin_order_card(order_id:int, image_url:str, caption:str, keyboard):
    if not telegram_bot: return
    for admin_id in await get_admin_chat_ids():
        try:
            if image_url:
                photo=str(image_url)
                if photo.startswith(("http://","https://")): source=photo
                else:
                    path=(BASE_DIR/photo.lstrip("/")).resolve()
                    if not path.exists() and photo.startswith("/uploads/"): path=(UPLOAD_DIR/Path(photo).name).resolve()
                    if not path.exists(): continue
                    source=FSInputFile(path)
                msg=await telegram_bot.send_photo(admin_id,source,caption=caption[:1024],reply_markup=keyboard)
            else:
                msg=await telegram_bot.send_message(admin_id,caption[:4096],reply_markup=keyboard)
            await save_order_telegram_message(order_id,admin_id,msg.message_id,"admin_order")
        except Exception as exc:
            logging.warning("Admin buyurtma kartasini yuborishda xato: %s",exc)

@app.post('/api/upload')
async def upload_media(file:UploadFile=File(...),x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    content_type=(file.content_type or '').lower()
    ext=Path(file.filename or '').suffix.lower()
    image_exts={'.jpg','.jpeg','.png','.webp','.gif'}
    video_exts={'.mp4','.webm','.mov'}
    if content_type.startswith('image/'):
        if ext not in image_exts: ext={'image/jpeg':'.jpg','image/png':'.png','image/webp':'.webp','image/gif':'.gif'}.get(content_type,'.jpg')
        limit=8*1024*1024
        label='Rasm 8 MB dan kichik bo‘lishi kerak'
    elif content_type.startswith('video/') or ext in video_exts:
        if ext not in video_exts: ext={'video/mp4':'.mp4','video/webm':'.webm','video/quicktime':'.mov'}.get(content_type,'')
        if ext not in video_exts: raise HTTPException(400,'Faqat MP4, WEBM yoki MOV video yuklang')
        limit=50*1024*1024
        label='Video 50 MB dan kichik bo‘lishi kerak'
    else:
        raise HTTPException(400,'Faqat rasm yoki MP4, WEBM, MOV video yuklang')
    data=await file.read(limit+1)
    if not data or len(data)>limit: raise HTTPException(400,label)
    name=f'{uuid.uuid4().hex}{ext}';(UPLOAD_DIR/name).write_bytes(data)
    return {'url':f'/uploads/{name}'}
@app.get('/api/store-stats')
async def store_stats():
    async with Session() as s:
        users_count=await s.scalar(select(func.count(User.id))) or 0
        orders_count=await s.scalar(select(func.count(Order.id))) or 0
        setting=await s.scalar(select(StoreSetting).where(StoreSetting.key=="store_established_date"))
        if not setting:
            from datetime import datetime
            setting=StoreSetting(key="store_established_date",value=datetime.now().strftime("%B %Y"))
            s.add(setting); await s.commit()
        return {"users":int(users_count),"orders":int(orders_count),"established":setting.value or ""}
@app.get('/api/products')
async def products(category:str|None=None):
    async with Session() as s:
        q=select(Product).where(Product.active==True).order_by(desc(Product.id))
        if category and category!='Barchasi': q=q.where(Product.category==category)
        rows=(await s.scalars(q)).all()
        if not rows: return []
        ids=[p.id for p in rows]
        variant_rows=(await s.scalars(select(ProductVariant).where(ProductVariant.product_id.in_(ids)))).all()
        variants_by_product={pid:[] for pid in ids}
        for v in variant_rows:
            variants_by_product.setdefault(v.product_id,[]).append({'id':v.id,'color':v.color,'color_hex':v.color_hex,'size':v.size,'stock':v.stock,'image_url':v.image_url,'images':json.loads(v.images_json or '[]')})
        out=[]
        for p in rows:
            vs=variants_by_product.get(p.id,[])
            if vs and sum(max(0,int(v['stock'] or 0)) for v in vs)<=0: continue
            if not vs and int(p.stock or 0)<=0: continue
            out.append(dict(id=p.id,title=p.title,description=p.description,price=p.price,old_price=p.old_price,image_url=p.image_url,images=json.loads(p.images_json or '[]'),video_url=p.video_url or '',category=p.category,stock=p.stock,variants=vs))
        return out
@app.get('/api/settings/public')
async def public_settings():
    async with Session() as s:
        rows=(await s.scalars(select(StoreSetting).where(StoreSetting.key.in_(['return_policy','warranty_text','contact_telegram_url','support_telegram_url','support_channel_url'])))).all()
        vals={x.key:x.value for x in rows}
        return {'contact_telegram_url':vals.get('support_telegram_url') or vals.get('contact_telegram_url') or CONTACT_TELEGRAM_URL,'support_telegram_url':vals.get('support_telegram_url') or vals.get('contact_telegram_url') or CONTACT_TELEGRAM_URL,'support_channel_url':vals.get('support_channel_url',''),'return_policy':vals.get('return_policy',''),'warranty_text':vals.get('warranty_text','')}
@app.get('/api/categories')
async def categories():
    async with Session() as s:
        rows=(await s.execute(select(Product.category,func.count(Product.id)).where(Product.active==True).group_by(Product.category).order_by(Product.category))).all()
        return [{'name':r[0],'count':r[1]} for r in rows if r[1]>0]
@app.get('/api/ads')
async def ads():
    async with Session() as s:
        rows=(await s.scalars(select(Advertisement).where(Advertisement.active==True).order_by(Advertisement.position,Advertisement.id).limit(25))).all()
        return [{'id':a.id,'title':a.title,'subtitle':a.subtitle,'image_url':a.image_url,'product_code':a.product_code} for a in rows]
@app.post('/api/ads/{ad_id}/view')
async def ad_view(ad_id:int):
    async with Session() as s:
        a=await s.get(Advertisement,ad_id)
        if a and a.active: a.views+=1;await s.commit()
    return {'ok':True}
@app.post('/api/ads/{ad_id}/click')
async def ad_click(ad_id:int):
    async with Session() as s:
        a=await s.get(Advertisement,ad_id)
        if not a or not a.active: raise HTTPException(404,'Reklama topilmadi')
        p=await s.scalar(select(Product).where(Product.product_code==a.product_code,Product.active==True))
        if not p: raise HTTPException(404,'Reklama mahsuloti mavjud emas')
        a.clicks+=1;await s.commit();return {'product_id':p.id}
@app.get('/api/store/stats')
async def store_stats():
    async with Session() as s:
        users=await s.scalar(select(func.count(User.id))) or 0
        orders=await s.scalar(select(func.count(Order.id))) or 0
        setting=await s.scalar(select(StoreSetting).where(StoreSetting.key=='established_at'))
        established='13 dekabr 2026'
        return {'users':users,'orders':orders,'established_at':established,'service':'24/7'}

@app.get('/api/me')
async def me(x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    async with Session() as s:
        u=await s.scalar(select(User).where(User.tg_id==tg['id']))
        return {'id':tg['id'],'name':u.full_name or '', 'registered':bool(u.registered),'father_name':u.father_name,'birth_date':u.birth_date,'gender':u.gender,'phone':u.phone or tg.get('phone_number',''),'username':tg.get('username','')}
@app.post('/api/register')
async def register_user(data:dict,x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    name=str(data.get('name','')).strip()
    surname=str(data.get('surname','')).strip()
    phone=str(data.get('phone','')).strip()
    # Uzbek/Latin/Cyrillic letters with apostrophe or hyphen separators; minimum 3 letters.
    name_re=re.compile(r"^[^\W\d_]+(?:[ \u2018\u2019ʻʼ'-]+[^\W\d_]+)*$",re.UNICODE)
    def valid_person(value):
        letters=sum(ch.isalpha() for ch in value)
        return letters>=3 and bool(name_re.fullmatch(value))
    if not valid_person(name): raise HTTPException(400,'Ism qabul qilinmadi. Qaytadan kiriting.')
    if surname and not valid_person(surname): raise HTTPException(400,'Familiya qabul qilinmadi. Qaytadan kiriting.')
    if phone:
        digits=phone[4:] if phone.startswith('+998') else phone
        if not digits.isdigit() or len(digits)!=9: raise HTTPException(400,'Telefon raqami qabul qilinmadi. Qaytadan kiriting.')
        phone='+998'+digits
    full_name=(name+' '+surname).strip()
    async with Session() as s:
        u=await s.scalar(select(User).where(User.tg_id==tg['id']))
        if not u: raise HTTPException(404,'Foydalanuvchi topilmadi')
        u.full_name=full_name;u.phone=phone;u.registered=True;u.username=tg.get('username','')
        await s.commit()
    return {'ok':True,'name':full_name,'phone':phone,'registered':True}

def valid_person_name(value:str)->bool:
    value=(value or '').strip()
    return bool(re.fullmatch(r"[\w\u00C0-\u024F\u0400-\u04FFʻʼ‘’'-]+(?:[ \u00A0]+[\w\u00C0-\u024F\u0400-\u04FFʻʼ‘’'-]+)*",value,re.UNICODE)) and sum(ch.isalpha() for ch in value)>=3 and not any(ch.isdigit() or ch=='_' for ch in value)
def valid_uz_phone(value:str, required:bool=False)->str:
    value=(value or '').strip().replace(' ','').replace('-','').replace('(','').replace(')','')
    if not value and not required:return ''
    digits=value[4:] if value.startswith('+998') else value
    if not digits.isdigit() or len(digits)!=9: raise HTTPException(400,'Telefon raqami 9 ta raqamdan iborat bo‘lishi kerak.')
    return '+998'+digits
@app.put('/api/me')
async def update_me(data:ProfileIn,x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    parts=(data.full_name or '').strip().split()
    first=parts[0] if parts else ''; surname=' '.join(parts[1:])
    if not valid_person_name(first): raise HTTPException(400,'Ism qabul qilinmadi. Qaytadan kiriting.')
    if surname and not valid_person_name(surname): raise HTTPException(400,'Familiya qabul qilinmadi. Qaytadan kiriting.')
    phone=valid_uz_phone(data.phone,False)
    async with Session() as s:
        u=await s.scalar(select(User).where(User.tg_id==tg['id']))
        u.full_name=data.full_name[:200];u.father_name=data.father_name[:100];u.birth_date=data.birth_date[:20];u.gender=data.gender[:20];u.phone=phone;u.registered=True;await s.commit()
    return {'ok':True}
@app.get('/api/tariffs')
async def tariffs():
    async with Session() as s:
        rows=(await s.scalars(select(DeliveryTariff).order_by(DeliveryTariff.min_items))).all();return [{'min_items':x.min_items,'price':x.price} for x in rows]
async def build_checkout_quote(s, data:Checkout, telegram_id:int):
    parts=(data.full_name or '').strip().split()
    first=parts[0] if parts else ''; surname=' '.join(parts[1:])
    if not valid_person_name(first): raise HTTPException(400,'Ism qabul qilinmadi. Qaytadan kiriting.')
    if surname and not valid_person_name(surname): raise HTTPException(400,'Familiya qabul qilinmadi. Qaytadan kiriting.')
    phone=valid_uz_phone(data.phone,True)
    if not data.region.strip() or not data.district.strip(): raise HTTPException(400,'Viloyat va tuman tanlanishi shart')
    if not data.items: raise HTTPException(400,'Savat bo‘sh')
    product_total=0;count=0;clean=[]
    for item in data.items:
        p=await s.get(Product,int(item.get('product_id',0)));q=int(item.get('quantity',0))
        if not p or not p.active or q<1: raise HTTPException(400,'Mahsulot topilmadi')
        variant_id=item.get('variant_id');v=None
        variants_exist=await s.scalar(select(func.count(ProductVariant.id)).where(ProductVariant.product_id==p.id))
        if variants_exist and not variant_id: raise HTTPException(400,f'{p.title}: rang va razmerni tanlang')
        if variant_id:
            v=await s.get(ProductVariant,int(variant_id))
            if not v or v.product_id!=p.id or v.stock<q: raise HTTPException(400,f'{p.title}: tanlangan rang/razmer omborda yetarli emas')
            if item.get('color') and item.get('color')!=v.color: raise HTTPException(400,'Tanlangan rang mos emas')
            if item.get('size') and item.get('size')!=v.size: raise HTTPException(400,'Tanlangan razmer mos emas')
        elif p.stock<q: raise HTTPException(400,f'{p.title}: omborda yetarli mahsulot yo‘q')
        product_total+=p.price*q;count+=q
        clean.append({'product_id':p.id,'variant_id':variant_id,'title':p.title,'image_url':(v.image_url if v and v.image_url else p.image_url),'quantity':q,'unit_price':p.price,'color':item.get('color',''),'size':item.get('size','')})
    tariff=await s.scalar(select(DeliveryTariff).where(DeliveryTariff.min_items==min(count,10)));fee=tariff.price if tariff else 0
    discount=0;promo_code=''
    if data.promo_code.strip():
        promo_code=data.promo_code.strip().upper()
        promo=await s.scalar(select(PromoCode).where(PromoCode.code==promo_code,PromoCode.active==True))
        if not promo or (promo.max_uses and promo.used>=promo.max_uses): raise HTTPException(400,'Promokod yaroqsiz yoki limiti tugagan')
        if promo.expires_at and promo.expires_at < time.strftime('%Y-%m-%d'): raise HTTPException(400,'Promokod muddati tugagan')
        used=await s.scalar(select(PromoRedemption.id).where(PromoRedemption.user_tg_id==telegram_id,PromoRedemption.promo_code==promo.code))
        if used: raise HTTPException(400,'Siz bu promokoddan avval foydalanib bo‘lgansiz')
        discount=min(product_total,round(product_total*promo.value/100) if promo.kind=='percent' else promo.value)
    return {'full_name':data.full_name,'phone':phone,'region':data.region,'district':data.district,'items':clean,'item_count':count,'product_total':product_total,'delivery_fee':fee,'discount_amount':discount,'promo_code':promo_code}

@app.post('/api/checkout')
async def checkout(data:Checkout,x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    async with Session() as s:
        q=await build_checkout_quote(s,data,tg['id'])
    total=q['product_total']-q['discount_amount']+q['delivery_fee']
    # This endpoint only calculates a quote. It deliberately creates no order, reserves no stock,
    # consumes no promo code, and sends no admin notification.
    return {'product_total':q['product_total'],'delivery_fee':q['delivery_fee'],'pay_now':q['delivery_fee'],'pay_on_delivery':q['product_total']-q['discount_amount'],'discount_amount':q['discount_amount'],'total_amount':total,'paid_amount':0,'remaining_amount':total,'promo_code':q['promo_code']}

@app.post('/api/orders/{order_id}/cancel-draft')
async def cancel_order_draft(order_id:int,x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    async with Session() as s:
        o=await s.get(Order,order_id)
        if not o or o.user_tg_id!=tg['id']:
            raise HTTPException(404,'Buyurtma topilmadi')
        if o.receipt_file_id or o.payment_status!='Yetkazish puli kutilmoqda' or o.status!='To‘lov tasdiqlanishi kutilmoqda':
            raise HTTPException(409,'Bu buyurtmani orqaga qaytarib bo‘lmaydi')
        items=json.loads(o.items_json or '[]')
        for item in items:
            q=int(item.get('quantity',0) or 0)
            pid=int(item.get('product_id',0) or 0)
            vid=item.get('variant_id')
            if q>0 and pid:
                if vid:
                    await s.execute(update(ProductVariant).where(ProductVariant.id==int(vid),ProductVariant.product_id==pid).values(stock=ProductVariant.stock+q))
                await s.execute(update(Product).where(Product.id==pid).values(stock=Product.stock+q))
                s.add(StockMovement(product_id=pid,variant_id=int(vid) if vid else None,delta=q,reason='To‘lovdan oldin orqaga qaytish',actor_tg_id=tg['id']))
        if o.promo_code:
            promo=await s.scalar(select(PromoCode).where(PromoCode.code==o.promo_code))
            if promo and promo.used>0: promo.used-=1
        await s.delete(o)
        await s.commit()
    return {'ok':True,'deleted':True}

@app.get('/api/orders')
async def my_orders(x_telegram_init_data:str=Header(default='')):
    u=await current_user(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(Order).where(Order.user_tg_id==u['id']).order_by(desc(Order.id)))).all()
        return [{'id':o.id,'product_total':o.product_total,'discount_amount':o.discount_amount,'promo_code':o.promo_code,'delivery_fee':o.delivery_fee,'status':('To‘lov rad etildi' if o.payment_status=='Rad etildi' and o.status=='To‘lov tasdiqlanishi kutilmoqda' else o.status),'payment_status':o.payment_status,'created_at':str(o.created_at),'full_name':o.full_name,'phone':o.phone,'region':o.region,'district':o.district,'items':json.loads(o.items_json),'receipt_url':o.receipt_file_id,'created_at':str(o.created_at),**payment_breakdown(o)} for o in rows]
@app.get('/api/admin/summary')
async def admin_summary(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        users=await s.scalar(select(func.count(User.id))) or 0
        products=await s.scalar(select(func.count(Product.id))) or 0
        orders=(await s.scalars(select(Order).order_by(desc(Order.created_at)))).all()
        paid=lambda o: o.payment_status in ('Yetkazish puli to‘langan','To‘liq to‘langan','Tasdiqlandi') or o.status in ('Buyurtma bajarildi','Yetkazilmoqda (yo‘lda)')
        sales=sum(max(0,o.product_total-o.discount_amount) for o in orders if paid(o))
        today=(datetime.utcnow()+timedelta(hours=5)).date()
        today_orders=[o for o in orders if o.created_at and (o.created_at+timedelta(hours=5)).date()==today]
        today_sales=sum(max(0,o.product_total-o.discount_amount) for o in today_orders if paid(o))
        statuses={}
        for o in orders: statuses[o.status]=statuses.get(o.status,0)+1
        last7=[]
        for offset in range(6,-1,-1):
            day=today-timedelta(days=offset)
            day_orders=[o for o in orders if o.created_at and (o.created_at+timedelta(hours=5)).date()==day]
            last7.append({'date':day.strftime('%d.%m'),'orders':len(day_orders),'sales':sum(max(0,o.product_total-o.discount_amount) for o in day_orders if paid(o))})
        recent=[{'id':o.id,'name':o.full_name,'amount':o.product_total-o.discount_amount+o.delivery_fee,'status':o.status,'date':(o.created_at+timedelta(hours=5)).strftime('%d.%m.%Y') if o.created_at else ''} for o in orders[:8]]
        return {'users':users,'products':products,'sales':sales,'orders':len(orders),'today_orders':len(today_orders),'today_sales':today_sales,'pending_payments':sum(1 for o in orders if o.payment_status=='Tekshiruvda' or o.payment_status=='Kutilmoqda'),'delivered':sum(1 for o in orders if o.status in ('Buyurtma bajarildi','Yetkazildi')),'on_the_way':sum(1 for o in orders if o.status=='Yetkazilmoqda (yo‘lda)'),'cancelled':sum(1 for o in orders if o.status in ('Bekor qilindi','To‘lov rad etildi','Buyurtma qaytarildi')),'status_counts':statuses,'chart':last7,'recent':recent}
@app.post('/api/admin/products')
async def add_product(data:ProductIn,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        p=Product(title=data.title,description=data.description,price=data.price,old_price=data.old_price,image_url=data.image_url,images_json=json.dumps(data.images or [data.image_url],ensure_ascii=False),video_url=data.video_url or '',category=data.category,stock=data.stock,active=data.active)
        s.add(p);await s.flush()
        used=set((await s.scalars(select(Product.product_code))).all());n=1
        while f'PRD-{n:04d}' in used:n+=1
        p.product_code=f'PRD-{n:04d}'
        for v in data.variants:s.add(ProductVariant(product_id=p.id,color=v.color,color_hex=v.color_hex,size=v.size,stock=v.stock,image_url=v.image_url,images_json=json.dumps(v.images or ([v.image_url] if v.image_url else []),ensure_ascii=False)))
        if data.variants:p.stock=sum(v.stock for v in data.variants)
        await s.commit();return {'id':p.id,'product_code':p.product_code}
@app.put('/api/admin/products/{product_id}')
async def edit_product(product_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        p=await s.get(Product,product_id)
        if not p:raise HTTPException(404,'Mahsulot topilmadi')
        for k in ('title','description','price','old_price','image_url','video_url','category','active'):
            if k in data:setattr(p,k,data[k])
        if 'images' in data:p.images_json=json.dumps(data['images'],ensure_ascii=False)
        if 'variants' in data:
            old=(await s.scalars(select(ProductVariant).where(ProductVariant.product_id==p.id))).all()
            for v in old: await s.delete(v)
            for v in data['variants']:
                s.add(ProductVariant(product_id=p.id,color=str(v.get('color','')),color_hex=str(v.get('color_hex','#999999')),size=str(v.get('size','')),stock=max(0,int(v.get('stock',0))),image_url=str(v.get('image_url','')),images_json=json.dumps(v.get('images') or ([v.get('image_url')] if v.get('image_url') else []),ensure_ascii=False)))
            p.stock=sum(max(0,int(v.get('stock',0))) for v in data['variants'])
        elif 'stock' in data: p.stock=max(0,int(data['stock']))
        await s.commit();return {'ok':True}
@app.get('/api/admin/products')
async def admin_products(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(Product).order_by(desc(Product.id)))).all()
        if not rows: return []
        ids=[p.id for p in rows]
        variant_rows=(await s.scalars(select(ProductVariant).where(ProductVariant.product_id.in_(ids)))).all()
        variants_by_product={pid:[] for pid in ids}
        for v in variant_rows:
            variants_by_product.setdefault(v.product_id,[]).append({'id':v.id,'color':v.color,'color_hex':v.color_hex,'size':v.size,'stock':v.stock,'image_url':v.image_url,'images':json.loads(v.images_json or '[]')})
        return [{'id':p.id,'product_code':p.product_code,'title':p.title,'description':p.description,'price':p.price,'old_price':p.old_price,'image_url':p.image_url,'images':json.loads(p.images_json or '[]'),'video_url':p.video_url or '', 'category':p.category,'active':p.active,'stock':p.stock,'variants':variants_by_product.get(p.id,[])} for p in rows]
@app.put('/api/admin/products/{product_id}/active')
async def product_active(product_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        p=await s.get(Product,product_id)
        if not p:raise HTTPException(404,'Mahsulot topilmadi')
        p.active=bool(data.get('active'));await s.commit();return {'ok':True}
@app.post('/api/admin/ads')
async def add_ad(data:AdIn,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        count=await s.scalar(select(func.count(Advertisement.id)))
        if count>=25:raise HTTPException(400,'25 ta reklama limiti to‘lgan')
        p=await s.scalar(select(Product).where(Product.product_code==data.product_code,Product.active==True))
        if not p:raise HTTPException(400,'Faol mahsulot kodi topilmadi')
        a=Advertisement(**data.model_dump());s.add(a);await s.commit();return {'id':a.id}
@app.get('/api/admin/ads')
async def admin_ads(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(Advertisement).order_by(Advertisement.position,Advertisement.id))).all()
        return [{'id':a.id,'title':a.title,'subtitle':a.subtitle,'image_url':a.image_url,'product_code':a.product_code,'active':a.active,'position':a.position,'views':a.views,'clicks':a.clicks} for a in rows]
@app.put('/api/admin/ads/{ad_id}')
async def edit_ad(ad_id:int,data:AdIn,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        a=await s.get(Advertisement,ad_id)
        if not a:raise HTTPException(404,'Reklama topilmadi')
        p=await s.scalar(select(Product).where(Product.product_code==data.product_code,Product.active==True))
        if not p:raise HTTPException(400,'Faol mahsulot kodi topilmadi')
        for k,v in data.model_dump().items():setattr(a,k,v)
        await s.commit();return {'ok':True}
@app.delete('/api/admin/ads/{ad_id}')
async def delete_ad(ad_id:int,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        a=await s.get(Advertisement,ad_id)
        if a:await s.delete(a);await s.commit()
        return {'ok':True}
@app.put('/api/admin/tariffs')
async def set_tariff(data:TariffIn,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        row=await s.scalar(select(DeliveryTariff).where(DeliveryTariff.min_items==data.min_items))
        if not row:row=DeliveryTariff(min_items=data.min_items);s.add(row)
        row.price=data.price;await s.commit();return {'ok':True}
@app.get('/api/admin/orders')
async def admin_orders(q:str='',x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        stmt=select(Order).order_by(desc(Order.id))
        if q.strip():
            term=q.strip()
            stmt=stmt.where(or_(cast(Order.id,String).contains(term),Order.full_name.ilike(f'%{term}%'),Order.phone.contains(term)))
        rows=(await s.scalars(stmt.limit(500))).all()
        return [{'id':o.id,'user_tg_id':o.user_tg_id,'name':o.full_name,'phone':o.phone,'region':o.region,'district':o.district,'items':json.loads(o.items_json),'product_total':o.product_total,'discount_amount':o.discount_amount,'delivery_fee':o.delivery_fee,'status':('To‘lov rad etildi' if o.payment_status=='Rad etildi' and o.status=='To‘lov tasdiqlanishi kutilmoqda' else o.status),'payment_status':o.payment_status,'receipt_url':o.receipt_file_id,'created_at':str(o.created_at)} for o in rows]
@app.put('/api/admin/orders/{order_id}')
async def update_order(order_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    user_id=None; new_status=None
    async with Session() as s:
        o=await s.get(Order,order_id)
        if not o: raise HTTPException(404,'Buyurtma topilmadi')
        old_status=o.status
        if 'status' in data:
            requested=str(data['status'])
            transitions={'Buyurtma yig‘ilmoqda': {'Yetkazilmoqda (yo‘lda)'},'Yetkazilmoqda (yo‘lda)': {'Buyurtma bajarildi','Buyurtma qaytarildi'}}
            if requested==old_status: return {'ok':True,'unchanged':True,'status':old_status}
            if requested not in transitions.get(old_status,set()):
                raise HTTPException(409,'Buyurtmani faqat keyingi bosqichga o‘tkazish mumkin')
            if requested=='Buyurtma qaytarildi' and o.payment_status not in ('Yetkazish puli to‘langan','To‘liq to‘langan'):
                raise HTTPException(409,'To‘lov holati mos emas')
            values={'status':requested}
            if requested=='Buyurtma bajarildi': values['payment_status']='To‘liq to‘langan'
            elif requested=='Buyurtma qaytarildi': values['payment_status']='Yetkazish puli to‘langan'
            result=await s.execute(update(Order).where(Order.id==order_id,Order.status==old_status).values(**values))
            if result.rowcount!=1:
                await s.rollback(); raise HTTPException(409,'Buyurtma boshqa admin tomonidan yangilandi. Sahifani yangilang.')
            new_status=requested; user_id=o.user_tg_id
        await s.commit()
    if telegram_bot and new_status:
        async with Session() as s:
            current=await s.get(Order,order_id)
            totals=payment_breakdown(current) if current else {'paid_amount':0,'remaining_amount':0}
            caption=(f'📦 BUYURTMA №{order_id}\nHolat: {new_status}\n💰 To‘langan: {totals["paid_amount"]:,} so‘m\n⏳ Qolgan to‘lov: {totals["remaining_amount"]:,} so‘m')
        try:
            await edit_order_telegram_messages(order_id,caption,None,kind='admin_order')
            if new_status=='Yetkazilmoqda (yo‘lda)':
                customer=f'🚚 Buyurtmangiz #{order_id} yo‘lga chiqdi!\nMahsulotlaringiz kuryerga topshirildi. Buyurtmangiz 1–2 kun ichida yetkazilishi kutilmoqda. Kuryer siz bilan bog‘lanadi.\n\n💰 To‘langan: {totals["paid_amount"]:,} so‘m\n⏳ Qolgan to‘lov: {totals["remaining_amount"]:,} so‘m\n\n📌 Qolgan summa mahsulotni qabul qilib olganingizda to‘lanadi.'
            elif new_status=='Buyurtma bajarildi':
                customer=f'🎉 Buyurtmangiz #{order_id} muvaffaqiyatli yetkazildi!\n\n💰 To‘langan: {totals["paid_amount"]:,} so‘m\n✅ Qolgan to‘lov: {totals["remaining_amount"]:,} so‘m\n\n🛍️ Yana xaridlaringizni kutib qolamiz!'
            else: customer=f'↩️ Buyurtmangiz #{order_id} qaytarildi.'
            await telegram_bot.send_message(user_id,customer)
        except Exception as exc: logging.warning('Buyurtma xabari yangilanmadi: %s',exc)
    return {'ok':True,'status':new_status or old_status}

# --- Extended store/admin workflows ---
@app.post('/api/checkout/receipt')
async def submit_checkout_receipt(file:UploadFile=File(...),checkout_json:str=Form(...),checkout_key:str=Form(...),x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    if not file.content_type or not file.content_type.startswith('image/'): raise HTTPException(400,'Chek rasmi yuklang')
    image_data=await file.read()
    if not image_data or len(image_data)>8*1024*1024: raise HTTPException(400,'Fayl 8 MB dan kichik bo‘lsin')
    if not checkout_key or len(checkout_key)>64: raise HTTPException(400,'To‘lov sessiyasi noto‘g‘ri')
    try: payload=Checkout(**json.loads(checkout_json))
    except Exception: raise HTTPException(400,'Buyurtma ma’lumotlari noto‘g‘ri')
    async with Session() as s:
        existing=await s.scalar(select(Order).where(Order.checkout_key==checkout_key,Order.user_tg_id==tg['id']))
        if existing:
            return {'ok':True,'order_id':existing.id,'duplicate':True}
        q=await build_checkout_quote(s,payload,tg['id'])
        # Deduct inventory only after the customer has selected and submitted a receipt.
        for item in q['items']:
            if item.get('variant_id'):
                result=await s.execute(update(ProductVariant).where(ProductVariant.id==int(item['variant_id']),ProductVariant.product_id==item['product_id'],ProductVariant.stock>=item['quantity']).values(stock=ProductVariant.stock-item['quantity']))
                if result.rowcount!=1: await s.rollback(); raise HTTPException(409,'Mahsulot ayni paytda tugagan. Savatni yangilang.')
                aggregate=await s.execute(update(Product).where(Product.id==item['product_id'],Product.stock>=item['quantity']).values(stock=Product.stock-item['quantity']))
                if aggregate.rowcount!=1: await s.rollback(); raise HTTPException(409,'Mahsulot qoldig‘i yangilandi, savatni qayta tekshiring.')
            else:
                result=await s.execute(update(Product).where(Product.id==item['product_id'],Product.stock>=item['quantity']).values(stock=Product.stock-item['quantity']))
                if result.rowcount!=1: await s.rollback(); raise HTTPException(409,'Mahsulot ayni paytda tugagan. Savatni yangilang.')
        promo=None
        if q['promo_code']:
            promo=await s.scalar(select(PromoCode).where(PromoCode.code==q['promo_code'],PromoCode.active==True))
            if not promo or (promo.max_uses and promo.used>=promo.max_uses): await s.rollback(); raise HTTPException(409,'Promokod limiti tugagan yoki faol emas')
            used=await s.scalar(select(PromoRedemption.id).where(PromoRedemption.user_tg_id==tg['id'],PromoRedemption.promo_code==promo.code))
            if used: await s.rollback(); raise HTTPException(409,'Siz bu promokoddan avval foydalanib bo‘lgansiz')
            promo.used+=1
        order=Order(user_tg_id=tg['id'],full_name=q['full_name'],phone=q['phone'],region=q['region'],district=q['district'],items_json=json.dumps(q['items'],ensure_ascii=False),product_total=q['product_total'],item_count=q['item_count'],delivery_fee=q['delivery_fee'],discount_amount=q['discount_amount'],promo_code=q['promo_code'],checkout_key=checkout_key,status='To‘lov tasdiqlanishi kutilmoqda',payment_status='Tekshiruvda')
        s.add(order)
        saved_path=None
        try:
            await s.flush()
            if promo: s.add(PromoRedemption(user_tg_id=tg['id'],promo_code=promo.code,order_id=order.id))
            for item in q['items']:
                s.add(StockMovement(product_id=item['product_id'],variant_id=item.get('variant_id'),delta=-item['quantity'],reason='Chek yuborilgan buyurtma',actor_tg_id=tg['id']))
            ext=Path(file.filename or '').suffix.lower() or '.jpg';name=f'{uuid.uuid4().hex}{ext}'
            saved_path=UPLOAD_DIR/name; saved_path.write_bytes(image_data);order.receipt_file_id=f'/uploads/{name}'
            await s.commit();await s.refresh(order)
        except IntegrityError:
            await s.rollback()
            try:
                if saved_path: saved_path.unlink(missing_ok=True)
            except Exception: pass
            existing=await s.scalar(select(Order).where(Order.checkout_key==checkout_key,Order.user_tg_id==tg['id']))
            if existing: return {'ok':True,'order_id':existing.id,'duplicate':True}
            raise HTTPException(409,'Chek yuborish vaqtida ma’lumot yangilandi. Qaytadan urinib ko‘ring.')
        except Exception:
            await s.rollback()
            try:
                if saved_path: saved_path.unlink(missing_ok=True)
            except Exception: pass
            raise
        order_id=order.id;receipt_url=order.receipt_file_id;totals=payment_breakdown(order)
        receipt_caption=(f'🧾 Buyurtma #{order_id} — to‘lov cheki\n📦 Pochta puli to‘landi: {totals["pay_now_amount"]:,} so‘m\n🚚 Mahsulot puli yetkazilganda to‘lanadi.')
    keyboard=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Tasdiqlash ✅️',callback_data=f'payment_approve:{order_id}'),InlineKeyboardButton(text='Rad etish ❌️',callback_data=f'payment_reject:{order_id}')]])
    await send_admin_payment_card(order_id,receipt_url,receipt_caption,keyboard)
    return {'ok':True,'order_id':order_id}

@app.post('/api/orders/{order_id}/receipt')
async def upload_order_receipt(order_id:int,file:UploadFile=File(...),x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    if not file.content_type or not file.content_type.startswith('image/'): raise HTTPException(400,'Chek rasmi yuklang')
    data=await file.read()
    if not data or len(data)>8*1024*1024: raise HTTPException(400,'Fayl 8 MB dan kichik bo‘lsin')
    async with Session() as s:
        o=await s.get(Order,order_id)
        if not o or o.user_tg_id!=tg['id']: raise HTTPException(404,'Buyurtma topilmadi')
        if o.payment_status in ('Yetkazish puli to‘langan','To‘liq to‘langan','Rad etildi'):
            raise HTTPException(409,'Ushbu buyurtma to‘lovi bo‘yicha qaror qabul qilingan')
        ext=Path(file.filename or '').suffix.lower() or '.jpg';name=f'{uuid.uuid4().hex}{ext}'
        (UPLOAD_DIR/name).write_bytes(data);o.receipt_file_id=f'/uploads/{name}';o.payment_status='Tekshiruvda';o.status='To‘lov tasdiqlanishi kutilmoqda'
        await s.commit(); receipt_url=o.receipt_file_id
        totals=payment_breakdown(o)
        receipt_caption=(f'🧾 Buyurtma #{order_id} — to‘lov cheki\n'
                         f'📦 Pochta puli to‘landi: {totals["pay_now_amount"]:,} so‘m\n'
                         f'🚚 Mahsulot puli yetkazilganda to‘lanadi.')
    admin_ids=await get_admin_chat_ids()
    keyboard=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Tasdiqlash ✅️',callback_data=f'payment_approve:{order_id}'),InlineKeyboardButton(text='Rad etish ❌️',callback_data=f'payment_reject:{order_id}')]])
    if telegram_bot:
        await send_admin_payment_card(order_id,receipt_url,receipt_caption,keyboard)
        if not receipt_url: await notify_admins_text(receipt_caption+'\nChek rasmi mavjud emas')
    return {'ok':True}
@app.get('/api/payment-methods')
async def public_payment_methods():
    async with Session() as s:
        rows=(await s.scalars(select(PaymentMethod).where(PaymentMethod.active==True))).all()
        return [{'id':x.id,'title':x.title,'provider':x.provider,'card_number':x.card_number,'holder':x.holder,'account_label':x.account_label} for x in rows]
@app.post('/api/promo/validate')
async def validate_promo(data:dict,x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    code=str(data.get('code','')).strip().upper();total=max(0,int(data.get('total',0)))
    async with Session() as s:
        p=await s.scalar(select(PromoCode).where(PromoCode.code==code,PromoCode.active==True))
        if not p or (p.max_uses and p.used>=p.max_uses) or (p.expires_at and p.expires_at<time.strftime('%Y-%m-%d')): raise HTTPException(400,'Promokod yaroqsiz yoki muddati tugagan')
        used=await s.scalar(select(PromoRedemption.id).where(PromoRedemption.user_tg_id==tg['id'],PromoRedemption.promo_code==p.code))
        if used: raise HTTPException(400,'Siz bu promokoddan avval foydalanib bo‘lgansiz')
        amount=min(total,round(total*p.value/100) if p.kind=='percent' else p.value)
        return {'code':p.code,'discount':amount}
@app.get('/api/orders')
async def my_orders(x_telegram_init_data:str=Header(default='')):
    u=await current_user(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(Order).where(Order.user_tg_id==u['id']).order_by(desc(Order.id)))).all()
        return [{'id':o.id,'product_total':o.product_total,'discount_amount':o.discount_amount,'promo_code':o.promo_code,'delivery_fee':o.delivery_fee,'status':('To‘lov rad etildi' if o.payment_status=='Rad etildi' and o.status=='To‘lov tasdiqlanishi kutilmoqda' else o.status),'payment_status':o.payment_status,'created_at':str(o.created_at),'full_name':o.full_name,'phone':o.phone,'region':o.region,'district':o.district,'items':json.loads(o.items_json),'receipt_url':o.receipt_file_id,**payment_breakdown(o)} for o in rows]
@app.get('/api/admin/payments')
async def admin_payments(q:str='',x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        stmt=select(Order).where(Order.receipt_file_id!='').order_by(desc(Order.id))
        if q.strip():
            term=q.strip(); stmt=stmt.where(or_(cast(Order.id,String).contains(term),Order.full_name.ilike(f'%{term}%'),Order.phone.contains(term)))
        rows=(await s.scalars(stmt.limit(500))).all()
        return [{'order_id':o.id,'name':o.full_name,'phone':o.phone,'region':o.region,'district':o.district,
                 'amount':o.delivery_fee,'product_total':o.product_total,'discount_amount':o.discount_amount,
                 'payment_status':o.payment_status,'receipt_url':o.receipt_file_id,'status':o.status,
                 'items':json.loads(o.items_json or '[]'),'created_at':str(o.created_at),**payment_breakdown(o)} for o in rows]
@app.put('/api/admin/payments/{order_id}')
async def review_payment(order_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    approved=bool(data.get('approved')); user_id=None; image_url=''; caption=''; review_caption=''; changed=False
    async with Session() as s:
        o=await s.get(Order,order_id)
        if not o: raise HTTPException(404,'Buyurtma topilmadi')
        payment_status='Yetkazish puli to‘langan' if approved else 'Rad etildi'
        order_status='Buyurtma yig‘ilmoqda' if approved else 'To‘lov rad etildi'
        result=await s.execute(update(Order).where(Order.id==order_id,Order.payment_status=='Tekshiruvda').values(payment_status=payment_status,status=order_status))
        if result.rowcount==1 and not approved:
            rejected_items=json.loads(o.items_json or '[]')
            for item in rejected_items:
                qty=int(item.get('quantity') or 0)
                if qty<=0: continue
                if item.get('variant_id'):
                    await s.execute(update(ProductVariant).where(ProductVariant.id==int(item['variant_id'])).values(stock=ProductVariant.stock+qty))
                    await s.execute(update(Product).where(Product.id==int(item['product_id'])).values(stock=Product.stock+qty))
                    s.add(StockMovement(product_id=int(item['product_id']),variant_id=int(item['variant_id']),delta=qty,reason='To‘lov rad etildi — omborga qaytarildi',actor_tg_id=0))
                else:
                    await s.execute(update(Product).where(Product.id==int(item['product_id'])).values(stock=Product.stock+qty))
                    s.add(StockMovement(product_id=int(item['product_id']),variant_id=None,delta=qty,reason='To‘lov rad etildi — omborga qaytarildi',actor_tg_id=0))
        if result.rowcount!=1:
            return {'ok':True,'unchanged':True,'payment_status':o.payment_status,'status':o.status}
        changed=True; user_id=o.user_tg_id; items=json.loads(o.items_json or '[]')
        review_caption=payment_review_caption(order_id,o,approved)
        if approved:
            first=items[0] if items else {}; image_url=str(first.get('image_url') or '')
            totals=payment_breakdown(o); lines=[f'📦 BUYURTMA №{o.id}',f'Xaridor: {o.full_name}',f'Telefon: {o.phone or "Kiritilmagan"}',f'Manzil: {o.region}, {o.district}',f'Mahsulotlar: {order_items_text(items)}',f'Jami: {totals["total_amount"]:,} so‘m',f'To‘landi: {totals["paid_amount"]:,} so‘m',f'Qoldi: {totals["remaining_amount"]:,} so‘m','Holat: Tovar yig‘ilmoqda']
            caption='\n'.join(lines)
        await s.commit()
    if telegram_bot and changed:
        try:
            await edit_order_telegram_messages(order_id, review_caption, None, kind='payment')
            if approved:
                await telegram_bot.send_message(user_id,f'✅ To‘lovingiz tasdiqlandi! Buyurtmangiz yig‘ilmoqda. Buyurtma №{order_id}.')
                admin_ids=await get_admin_chat_ids(); keyboard=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Buyurtma tayyor ⏳️',callback_data=f'order_ready:{order_id}')]])
                await send_admin_order_card(order_id,image_url,caption,keyboard)
            else: await telegram_bot.send_message(user_id,f'❌ Buyurtma №{order_id}: to‘lovingiz tasdiqlanmadi. Buyurtma bekor qilindi.')
        except Exception as exc: logging.warning('To‘lov natijasi xabari yuborilmadi: %s',exc)
    return {'ok':True,'payment_status':payment_status,'status':order_status}

@telegram_dp.callback_query(F.data.startswith('order_ready:'))
async def telegram_order_ready(callback:CallbackQuery):
    if not callback.from_user or not await is_admin_callback(callback.from_user.id):
        await callback.answer('Ruxsat yo‘q',show_alert=True); return
    order_id=int(callback.data.split(':',1)[1]); user_id=None; changed=False
    async with Session() as s:
        o=await s.get(Order,order_id)
        if o:
            result=await s.execute(update(Order).where(Order.id==order_id,Order.status=='Buyurtma yig‘ilmoqda').values(status='Yetkazilmoqda (yo‘lda)'))
            changed=result.rowcount==1; user_id=o.user_tg_id
            await s.commit()
    if changed:
        try: await telegram_bot.send_message(user_id,f'🚚 Buyurtmangiz #{order_id} yo‘lga chiqdi! Mahsulotlaringiz kuryerga topshirildi. Buyurtmangiz 1–2 kun ichida yetkazilishi kutilmoqda. Kuryer siz bilan bog‘lanadi.')
        except Exception as exc: logging.warning('Buyurtma yo‘lda xabari yuborilmadi: %s',exc)
        try:
            await edit_order_telegram_messages(order_id,f'📦 BUYURTMA №{order_id}\n🚚 Tovar yo‘lda',None,kind='admin_order')
        except Exception: pass
        await callback.answer('Buyurtma yo‘lga chiqarildi')
    else: await callback.answer('Bu buyurtma allaqachon keyingi bosqichda',show_alert=True)

@telegram_dp.callback_query(F.data.startswith('payment_'))
async def telegram_payment_review(callback:CallbackQuery):
    if not callback.from_user or not await is_admin_callback(callback.from_user.id):
        await callback.answer('Ruxsat yo‘q',show_alert=True); return
    action,raw_id=callback.data.split(':',1); approved=action=='payment_approve'; order_id=int(raw_id)
    user_id=None; changed=False; image_url=''; caption=''; review_caption=''
    async with Session() as s:
        o=await s.get(Order,order_id)
        if o:
            payment_status='Yetkazish puli to‘langan' if approved else 'Rad etildi'; order_status='Buyurtma yig‘ilmoqda' if approved else 'To‘lov rad etildi'
            result=await s.execute(update(Order).where(Order.id==order_id,Order.payment_status=='Tekshiruvda').values(payment_status=payment_status,status=order_status))
            changed=result.rowcount==1; user_id=o.user_tg_id
            if changed: review_caption=payment_review_caption(order_id,o,approved)
            if changed and not approved:
                for item in json.loads(o.items_json or '[]'):
                    qty=int(item.get('quantity') or 0)
                    if qty<=0: continue
                    if item.get('variant_id'):
                        await s.execute(update(ProductVariant).where(ProductVariant.id==int(item['variant_id'])).values(stock=ProductVariant.stock+qty))
                        await s.execute(update(Product).where(Product.id==int(item['product_id'])).values(stock=Product.stock+qty))
                    else:
                        await s.execute(update(Product).where(Product.id==int(item['product_id'])).values(stock=Product.stock+qty))
                    s.add(StockMovement(product_id=int(item['product_id']),variant_id=item.get('variant_id'),delta=qty,reason='To‘lov rad etildi — omborga qaytarildi',actor_tg_id=callback.from_user.id))
            if changed and approved:
                items=json.loads(o.items_json or '[]'); first=items[0] if items else {}; image_url=str(first.get('image_url') or '')
                totals=payment_breakdown(o); caption=(f'📦 BUYURTMA №{o.id}\nXaridor: {o.full_name}\nTelefon: {o.phone}\nManzil: {o.region}, {o.district}\n{order_items_text(items)}\nJami: {totals["total_amount"]:,} so‘m\nTo‘landi: {totals["paid_amount"]:,} so‘m\nQoldi: {totals["remaining_amount"]:,} so‘m\nHolat: Tovar yig‘ilmoqda')
            await s.commit()
    if not changed:
        await callback.answer('Bu chek bo‘yicha qaror allaqachon qabul qilingan',show_alert=True); return
    try:
        if approved:
            await telegram_bot.send_message(user_id,f'✅ To‘lovingiz tasdiqlandi! Buyurtmangiz yig‘ilmoqda. Buyurtma №{order_id}.')
            admins=await get_admin_chat_ids(); kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Buyurtma tayyor ⏳️',callback_data=f'order_ready:{order_id}')]])
            await send_admin_order_card(order_id,image_url,caption,kb)
        else: await telegram_bot.send_message(user_id,f'❌ Buyurtma №{order_id}: to‘lovingiz tasdiqlanmadi. Buyurtma bekor qilindi.')
    except Exception as exc: logging.warning('Callback to‘lov xabari: %s',exc)
    # Bitta admin qaror qilsa, shu chek bo‘yicha barcha adminlardagi xabarlar yangilanadi.
    await edit_order_telegram_messages(order_id,review_caption,None,kind='payment')
    await callback.answer('To‘lov tasdiqlandi' if approved else 'To‘lov rad etildi')

async def is_admin_callback(user_id:int)->bool:
    return user_id in await get_admin_chat_ids()

@app.post('/api/admin/payment-methods')
async def create_payment_method(data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        x=PaymentMethod(title=str(data.get('title','Karta'))[:100],provider=str(data.get('provider','Uzcard'))[:50],card_number=str(data.get('card_number',''))[:40],holder=str(data.get('holder',''))[:120],account_label=str(data.get('account_label',''))[:100],active=True)
        s.add(x);await s.commit();return {'id':x.id}
@app.get('/api/admin/payment-methods')
async def admin_payment_methods(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(PaymentMethod).order_by(desc(PaymentMethod.id)))).all()
        return [{'id':x.id,'title':x.title,'provider':x.provider,'card_number':x.card_number,'holder':x.holder,'account_label':x.account_label,'active':x.active} for x in rows]
@app.put('/api/admin/payment-methods/{method_id}')
async def edit_payment_method(method_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        x=await s.get(PaymentMethod,method_id)
        if not x: raise HTTPException(404,'To‘lov usuli topilmadi')
        for k in ('title','provider','card_number','holder','account_label','active'):
            if k in data:setattr(x,k,data[k])
        await s.commit();return {'ok':True}
@app.delete('/api/admin/payment-methods/{method_id}')
async def delete_payment_method(method_id:int,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        x=await s.get(PaymentMethod,method_id)
        if x:await s.delete(x);await s.commit()
        return {'ok':True}
@app.get('/api/admin/promos')
async def admin_promos(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(PromoCode).order_by(desc(PromoCode.id)))).all()
        return [{'id':x.id,'code':x.code,'kind':x.kind,'value':x.value,'max_uses':x.max_uses,'used':x.used,'active':x.active,'expires_at':x.expires_at} for x in rows]
@app.post('/api/admin/promos')
async def create_promo(data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        code=str(data.get('code','')).strip().upper()
        if not code: raise HTTPException(400,'Promokod kiriting')
        if await s.scalar(select(PromoCode).where(PromoCode.code==code)): raise HTTPException(400,'Bu kod mavjud')
        kind='percent' if data.get('kind')=='percent' else 'fixed'
        x=PromoCode(code=code,kind=kind,value=max(0,int(data.get('value',0))),max_uses=max(0,int(data.get('max_uses',0))),expires_at=str(data.get('expires_at','')),active=True)
        s.add(x);await s.commit();return {'id':x.id}
@app.put('/api/admin/promos/{promo_id}')
async def toggle_promo(promo_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        x=await s.get(PromoCode,promo_id)
        if not x:raise HTTPException(404,'Promokod topilmadi')
        x.active=bool(data.get('active',x.active));await s.commit();return {'ok':True}
@app.delete('/api/admin/promos/{promo_id}')
async def delete_promo(promo_id:int,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        x=await s.get(PromoCode,promo_id)
        if x:await s.delete(x);await s.commit()
        return {'ok':True}
@app.put('/api/admin/tariffs')
async def set_tariff(data:TariffIn,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    if data.min_items>10: raise HTTPException(400,'Tarif 1–10 dona oralig‘ida bo‘lishi kerak')
    async with Session() as s:
        row=await s.scalar(select(DeliveryTariff).where(DeliveryTariff.min_items==data.min_items))
        if not row:row=DeliveryTariff(min_items=data.min_items);s.add(row)
        row.price=data.price;await s.commit();return {'ok':True}
@app.get('/api/admin/settings')
async def admin_settings(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(StoreSetting))).all()
        return {x.key:x.value for x in rows}
@app.put('/api/admin/settings')
async def save_admin_settings(data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        for key in ('return_policy','warranty_text','contact_telegram_url','support_telegram_url','support_channel_url'):
            if key in data:
                x=await s.scalar(select(StoreSetting).where(StoreSetting.key==key))
                if not x:x=StoreSetting(key=key);s.add(x)
                x.value=str(data[key])
        await s.commit();return {'ok':True}
@app.get('/api/settings/public')
async def public_settings():
    async with Session() as s:
        rows=(await s.scalars(select(StoreSetting).where(StoreSetting.key.in_(['return_policy','warranty_text','contact_telegram_url','support_telegram_url','support_channel_url'])))).all()
        vals={x.key:x.value for x in rows}
        return {'contact_telegram_url':vals.get('support_telegram_url') or vals.get('contact_telegram_url') or CONTACT_TELEGRAM_URL,'support_telegram_url':vals.get('support_telegram_url') or vals.get('contact_telegram_url') or CONTACT_TELEGRAM_URL,'support_channel_url':vals.get('support_channel_url',''),'return_policy':vals.get('return_policy',''),'warranty_text':vals.get('warranty_text','')}
@app.get('/api/admin/summary')
async def admin_summary(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        orders=(await s.scalars(select(Order))).all()
        return {'users':await s.scalar(select(func.count(User.id))),'products':await s.scalar(select(func.count(Product.id))),'sales':sum(o.product_total-o.discount_amount for o in orders if o.payment_status in ('Yetkazish puli to‘langan','To‘liq to‘langan','Tasdiqlandi') or o.status=='Buyurtma bajarildi'),'orders':len(orders),'pending_payments':await s.scalar(select(func.count(Order.id)).where(Order.payment_status=='Tekshiruvda')),'delivered':await s.scalar(select(func.count(Order.id)).where(Order.status=='Yetkazildi'))}
@app.put('/api/admin/categories')
async def rename_category(data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    old=str(data.get('old_name','')).strip();new=str(data.get('new_name','')).strip()
    if not old or not new: raise HTTPException(400,'Katalog nomlarini kiriting')
    async with Session() as s:
        await s.execute(update(Product).where(Product.category==old).values(category=new))
        await s.commit();return {'ok':True}
@app.get('/api/admin/customers')
async def admin_customers(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        users=(await s.scalars(select(User).order_by(desc(User.id)).limit(500))).all()
        out=[]
        for u in users:
            count=await s.scalar(select(func.count(Order.id)).where(Order.user_tg_id==u.tg_id))
            out.append({'tg_id':u.tg_id,'name':u.full_name,'phone':u.phone,'orders':count or 0})
        return out
@app.get('/api/admin/analytics')
async def admin_analytics(period:str='all',x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        q=select(Order).order_by(desc(Order.id))
        now=datetime.utcnow()
        if period=='today': q=q.where(Order.created_at>=datetime(now.year,now.month,now.day))
        elif period=='week': q=q.where(Order.created_at>=now-timedelta(days=7))
        elif period=='month': q=q.where(Order.created_at>=now-timedelta(days=30))
        elif period=='year': q=q.where(Order.created_at>=now-timedelta(days=365))
        orders=(await s.scalars(q)).all()
        statuses=['To‘lov tasdiqlanishi kutilmoqda','Buyurtma yig‘ilmoqda','Yetkazilmoqda (yo‘lda)','Buyurtma bajarildi','Buyurtma qaytarildi']
        status_counts={key:sum(1 for o in orders if o.status==key) for key in statuses}
        return {'orders':[{'id':o.id,'date':str(o.created_at),'amount':o.product_total-o.discount_amount+o.delivery_fee,'status':o.status,'payment_status':o.payment_status,'name':o.full_name} for o in orders[:200]],'products':await s.scalar(select(func.count(Product.id))),'users':await s.scalar(select(func.count(User.id))),'status_counts':status_counts,'total_amount':sum(o.product_total-o.discount_amount+o.delivery_fee for o in orders),'completed_amount':sum(o.product_total-o.discount_amount for o in orders if o.status=='Buyurtma bajarildi'),'pending_payment':sum(1 for o in orders if o.status=='To‘lov tasdiqlanishi kutilmoqda'),'completed':status_counts['Buyurtma bajarildi'],'returned':status_counts['Buyurtma qaytarildi']}
@app.put('/api/admin/products/{product_id}/inventory')
async def inventory_update(product_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        p=await s.get(Product,product_id)
        if not p:raise HTTPException(404,'Mahsulot topilmadi')
        if data.get('variant_id'):
            v=await s.get(ProductVariant,int(data['variant_id']))
            if not v or v.product_id!=p.id:raise HTTPException(404,'Variant topilmadi')
            old=v.stock;v.stock=max(0,int(data.get('stock',v.stock)))
            if v.stock!=old:s.add(StockMovement(product_id=p.id,variant_id=v.id,delta=v.stock-old,reason=str(data.get('reason','Admin ombor tuzatishi'))[:120],actor_tg_id=0))
        else:
            old=p.stock;p.stock=max(0,int(data.get('stock',p.stock)))
            if p.stock!=old:s.add(StockMovement(product_id=p.id,delta=p.stock-old,reason=str(data.get('reason','Admin ombor tuzatishi'))[:120],actor_tg_id=0))
        vs=(await s.scalars(select(ProductVariant).where(ProductVariant.product_id==p.id))).all()
        if vs:p.stock=sum(v.stock for v in vs)
        await s.commit();return {'ok':True,'stock':p.stock}
@app.get('/api/admin/products/{product_id}/stock-history')
async def stock_history(product_id:int,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(StockMovement).where(StockMovement.product_id==product_id).order_by(desc(StockMovement.id)).limit(100))).all()
        return [{'delta':x.delta,'reason':x.reason,'created_at':str(x.created_at),'variant_id':x.variant_id} for x in rows]
@app.get('/api/admin/products/{product_id}/variants')
async def inventory_variants(product_id:int,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        p=await s.get(Product,product_id)
        if not p:raise HTTPException(404,'Mahsulot topilmadi')
        vs=(await s.scalars(select(ProductVariant).where(ProductVariant.product_id==p.id))).all()
        return [{'id':v.id,'color':v.color,'color_hex':v.color_hex,'size':v.size,'stock':v.stock} for v in vs]
@app.delete('/api/admin/products/{product_id}')
async def delete_product(product_id:int,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        p=await s.get(Product,product_id)
        if not p:raise HTTPException(404,'Mahsulot topilmadi')
        await s.execute(delete(ProductVariant).where(ProductVariant.product_id==p.id))
        await s.execute(delete(Advertisement).where(Advertisement.product_code==p.product_code))
        await s.delete(p);await s.commit();return {'ok':True,'released_code':p.product_code}
@app.get('/api/admin/orders')
async def admin_orders(q:str='',x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        stmt=select(Order).order_by(desc(Order.id))
        if q.strip():
            term=q.strip(); stmt=stmt.where(or_(cast(Order.id,String).contains(term),Order.full_name.ilike(f'%{term}%'),Order.phone.contains(term)))
        rows=(await s.scalars(stmt.limit(500))).all()
        return [{'id':o.id,'user_tg_id':o.user_tg_id,'name':o.full_name,'phone':o.phone,'region':o.region,'district':o.district,'items':json.loads(o.items_json),'product_total':o.product_total,'discount_amount':o.discount_amount,'delivery_fee':o.delivery_fee,'status':('To‘lov rad etildi' if o.payment_status=='Rad etildi' and o.status=='To‘lov tasdiqlanishi kutilmoqda' else o.status),'payment_status':o.payment_status,'receipt_url':o.receipt_file_id,'created_at':str(o.created_at)} for o in rows]

app.mount('/uploads',StaticFiles(directory=str(UPLOAD_DIR)),name='uploads')
app.mount('/static',StaticFiles(directory=str(WEB_DIR)),name='static')

@app.get('/api/admin/admins')
async def list_admin_users(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    configured={int(x) for x in ADMIN_IDS if str(x).isdigit()}
    async with Session() as s:
        row=await s.scalar(select(StoreSetting).where(StoreSetting.key=='admin_ids'))
        dynamic=[]
        if row:
            try: dynamic=[int(x) for x in json.loads(row.value) if int(x)>0]
            except Exception: dynamic=[]
        ids=sorted(configured.union(dynamic))
        users=(await s.scalars(select(User).where(User.tg_id.in_(ids)))).all() if ids else []
        by_id={u.tg_id:u for u in users}
        return [{'telegram_id':i,'name':by_id[i].full_name if i in by_id else '',
                 'username':by_id[i].username if i in by_id else '',
                 'protected':i in configured,'active':True} for i in ids]

@app.delete('/api/admin/admins/{telegram_id}')
async def remove_admin_user(telegram_id:int,x_telegram_init_data:str=Header(default='')):
    actor=await require_admin(x_telegram_init_data)
    protected={int(x) for x in ADMIN_IDS if str(x).isdigit()}
    if telegram_id in protected:
        raise HTTPException(403,'Asosiy Super Adminni o‘chirib bo‘lmaydi')
    if telegram_id==actor['id']:
        raise HTTPException(400,'O‘zingizni adminlikdan o‘chira olmaysiz')
    async with Session() as s:
        row=await s.scalar(select(StoreSetting).where(StoreSetting.key=='admin_ids'))
        ids=[]
        if row:
            try: ids=[int(x) for x in json.loads(row.value)]
            except Exception: ids=[]
        if telegram_id not in ids:
            raise HTTPException(404,'Admin topilmadi')
        ids=[x for x in ids if x!=telegram_id]
        row.value=json.dumps(ids)
        await s.commit()
    return {'ok':True,'admin_ids':ids}

@app.post('/api/admin/admins')
async def add_admin_user(data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    try: new_id=int(data.get('telegram_id',0))
    except Exception: raise HTTPException(400,'Telegram ID raqam bo‘lishi kerak')
    if new_id<=0: raise HTTPException(400,'Telegram ID kiriting')
    async with Session() as s:
        row=await s.scalar(select(StoreSetting).where(StoreSetting.key=='admin_ids'))
        ids=[]
        if row:
            try: ids=[int(x) for x in json.loads(row.value)]
            except Exception: ids=[]
        if new_id not in ids: ids.append(new_id)
        if not row: row=StoreSetting(key='admin_ids');s.add(row)
        row.value=json.dumps(ids)
        await s.commit()
    return {'ok':True,'admin_ids':ids}

@app.post('/api/admin/broadcast')
async def broadcast_message(data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    if not telegram_bot: raise HTTPException(503,'Telegram bot ishga tushmagan')
    message=str(data.get('message','')).strip()
    image_url=str(data.get('image_url','')).strip()
    buttons=data.get('buttons') or []
    if not message and not image_url: raise HTTPException(400,'Xabar matni yoki rasm kiriting')
    rows=[]
    for b in buttons:
        label=str(b.get('text','')).strip(); url=str(b.get('url','')).strip()
        if label and url.startswith(('https://','http://')):
            rows.append([InlineKeyboardButton(text=label[:64],url=url)])
    markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
    async with Session() as s: ids=(await s.scalars(select(User.tg_id))).all()
    sent=0; failed=0
    photo_path=UPLOAD_DIR/Path(image_url).name if image_url else None
    if photo_path and not photo_path.is_file(): raise HTTPException(400,'Yuklangan rasm topilmadi')
    for uid in ids:
        try:
            if photo_path:
                await telegram_bot.send_photo(uid,FSInputFile(photo_path),caption=message[:1024] or None,reply_markup=markup)
            else:
                await telegram_bot.send_message(uid,message,reply_markup=markup)
            sent+=1
        except Exception: failed+=1
    return {'ok':True,'sent':sent,'failed':failed}

@app.get('/')
async def home():return FileResponse(str(WEB_DIR/'index.html'),headers={'Cache-Control':'no-store, no-cache, must-revalidate, max-age=0','Pragma':'no-cache','Expires':'0'})
@app.get('/admin')
async def admin():return FileResponse(str(WEB_DIR/'admin.html'),headers={'Cache-Control':'no-store, no-cache, must-revalidate, max-age=0','Pragma':'no-cache','Expires':'0'})
