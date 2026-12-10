import json, hashlib, hmac, time, asyncio, logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qsl
from fastapi import FastAPI, HTTPException, Header, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, desc
from app.config import BOT_TOKEN, ADMIN_IDS
from aiogram import Bot, Dispatcher
from bot.main import dp as telegram_dp, start as telegram_start
from app.db import Session, init_db, User, Product, ProductVariant, DeliveryTariff, Order
BASE_DIR = Path(__file__).resolve().parent.parent
logging.basicConfig(level=logging.INFO)
telegram_bot = None
telegram_task = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global telegram_bot, telegram_task
    await init_db()
    if BOT_TOKEN:
        telegram_bot = Bot(BOT_TOKEN)
        telegram_task = asyncio.create_task(
            telegram_dp.start_polling(telegram_bot, handle_signals=False, close_bot_session=False),
            name='telegram-polling'
        )
        logging.info('Telegram polling background task started')
    else:
        logging.error('BOT_TOKEN is missing; Telegram bot polling is disabled')
    try:
        yield
    finally:
        if telegram_task:
            telegram_task.cancel()
            try:
                await telegram_task
            except asyncio.CancelledError:
                pass
        if telegram_bot:
            await telegram_bot.session.close()

app=FastAPI(title='OnlineXarid API', lifespan=lifespan)
class Checkout(BaseModel):
    full_name:str; phone:str; region:str; district:str
    items:list[dict]
class VariantIn(BaseModel):
    color:str=''
    size:str=''
    stock:int=Field(ge=0)
class ProductIn(BaseModel):
    title:str
    description:str=''
    price:int=Field(ge=0)
    old_price:int=0
    image_url:str=''
    category:str='Boshqa'
    stock:int=Field(ge=0)
    colors:list[str]=[]
    sizes:list[str]=[]
    variants:list[VariantIn]=[]
class TariffIn(BaseModel): min_items:int=Field(ge=1); price:int=Field(ge=0)
def verify_init_data(raw:str):
    if not raw or not BOT_TOKEN: raise HTTPException(401,'Telegram sessiyasi topilmadi')
    data=dict(parse_qsl(raw,keep_blank_values=True)); received=data.pop('hash',None)
    if not received: raise HTTPException(401,'Noto‘g‘ri Telegram ma’lumoti')
    check='\n'.join(f'{k}={v}' for k,v in sorted(data.items()))
    secret=hmac.new(b'WebAppData',BOT_TOKEN.encode(),hashlib.sha256).digest()
    expected=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,received): raise HTTPException(401,'Telegram tekshiruvi muvaffaqiyatsiz')
    auth_date=int(data.get('auth_date','0'))
    if time.time()-auth_date>86400: raise HTTPException(401,'Telegram sessiyasi eskirgan')
    try: return json.loads(data['user'])
    except Exception: raise HTTPException(401,'Foydalanuvchi ma’lumoti topilmadi')
async def current_user(init_data:str):
    tg=verify_init_data(init_data)
    async with Session() as s:
        u=await s.scalar(select(User).where(User.tg_id==tg['id']))
        if not u:
            u=User(tg_id=tg['id'],full_name=tg.get('first_name',''),username=tg.get('username',''));s.add(u);await s.commit()
        return tg
async def require_admin(init_data:str):
    u=await current_user(init_data)
    if u['id'] not in ADMIN_IDS: raise HTTPException(403,'Admin ruxsati kerak')
    return u
@app.get('/api/products')
async def products():
    async with Session() as s:
        rows=(await s.scalars(select(Product).where(Product.active==True).order_by(desc(Product.id)))).all()
        out=[]
        for x in rows:
            variants=(await s.scalars(select(ProductVariant).where(ProductVariant.product_id==x.id))).all()
            out.append(dict(id=x.id,title=x.title,description=x.description,price=x.price,old_price=x.old_price,image_url=x.image_url,category=x.category,stock=x.stock,variants=[{'id':v.id,'color':v.color,'size':v.size,'stock':v.stock} for v in variants]))
        return out
@app.get('/api/me')
async def me(x_telegram_init_data:str=Header(default='')):
    u=await current_user(x_telegram_init_data)
    return {'id':u['id'],'name':u.get('first_name',''),'phone':''}
@app.get('/api/tariffs')
async def tariffs():
    async with Session() as s:
        rows=(await s.scalars(select(DeliveryTariff).order_by(DeliveryTariff.min_items))).all()
        return [{'min_items':x.min_items,'price':x.price} for x in rows]
@app.post('/api/checkout')
async def checkout(data:Checkout,x_telegram_init_data:str=Header(default='')):
    u=await current_user(x_telegram_init_data)
    if not data.items: raise HTTPException(400,'Savat bo‘sh')
    async with Session() as s:
        product_total=0; count=0; clean=[]
        for item in data.items:
            p=await s.get(Product,int(item.get('product_id',0))); q=int(item.get('quantity',0))
            if not p or not p.active or q<1: raise HTTPException(400,'Mahsulot topilmadi')
            variant_id=item.get('variant_id')
            variant=None
            if variant_id:
                variant=await s.get(ProductVariant,int(variant_id))
                if not variant or variant.product_id!=p.id: raise HTTPException(400,'Mahsulot varianti topilmadi')
                if variant.stock<q: raise HTTPException(400,f'{p.title}: tanlangan rang/razmer omborda yetarli emas')
            elif p.stock<q: raise HTTPException(400,f'{p.title}: omborda yetarli mahsulot yo‘q')
            product_total+=p.price*q;count+=q
            clean.append({'product_id':p.id,'variant_id':variant_id,'title':p.title,'quantity':q,'unit_price':p.price,'color':item.get('color',''),'size':item.get('size','')})
        tariff=await s.scalar(select(DeliveryTariff).where(DeliveryTariff.min_items==min(count,7)))
        fee=tariff.price if tariff else 0
        for item in clean:
            p=await s.get(Product,item['product_id']);p.stock-=item['quantity']
            if item.get('variant_id'):
                v=await s.get(ProductVariant,int(item['variant_id']));v.stock-=item['quantity']
        order=Order(user_tg_id=u['id'],full_name=data.full_name,phone=data.phone,region=data.region,district=data.district,items_json=json.dumps(clean,ensure_ascii=False),product_total=product_total,item_count=count,delivery_fee=fee)
        s.add(order);await s.commit();await s.refresh(order)
        return {'order_id':order.id,'product_total':product_total,'delivery_fee':fee,'pay_now':fee,'pay_on_delivery':product_total,'status':order.status}
@app.post('/api/order/{order_id}/receipt')
async def upload_receipt(order_id:int,file:UploadFile=File(...),x_telegram_init_data:str=Header(default='')):
    u=await current_user(x_telegram_init_data)
    if not file.content_type or not file.content_type.startswith('image/'): raise HTTPException(400,'Faqat chek rasmi yuboring')
    data=await file.read()
    if len(data)>5*1024*1024: raise HTTPException(400,'Rasm 5 MB dan kichik bo‘lishi kerak')
    # MVP: Telegram file_id upload is handled by bot in production; store a receipt marker for admin review.
    async with Session() as s:
        o=await s.get(Order,order_id)
        if not o or o.user_tg_id!=u['id']: raise HTTPException(404,'Buyurtma topilmadi')
        o.receipt_file_id=f'uploaded:{file.filename}:{len(data)}';o.status='Chek admin tekshiruvida';await s.commit()
    return {'ok':True,'message':'Chek qabul qilindi. Admin tekshiradi.'}
@app.get('/api/orders')
async def my_orders(x_telegram_init_data:str=Header(default='')):
    u=await current_user(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(Order).where(Order.user_tg_id==u['id']).order_by(desc(Order.id)))).all()
        return [{'id':o.id,'product_total':o.product_total,'delivery_fee':o.delivery_fee,'status':o.status,'payment_status':o.payment_status,'created_at':str(o.created_at)} for o in rows]
@app.get('/api/admin/summary')
async def admin_summary(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        return {'users':len((await s.scalars(select(User))).all()),'products':len((await s.scalars(select(Product))).all()),'sales':sum(o.product_total for o in (await s.scalars(select(Order))).all()),'orders':len((await s.scalars(select(Order))).all())}
@app.post('/api/admin/products')
async def add_product(data:ProductIn,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        payload=data.model_dump(exclude={'colors','sizes','variants'})
        p=Product(**payload);s.add(p);await s.flush()
        for v in data.variants:
            s.add(ProductVariant(product_id=p.id,color=v.color,size=v.size,stock=v.stock))
        if data.variants:
            p.stock=sum(v.stock for v in data.variants)
        await s.commit();await s.refresh(p);return {'id':p.id}
@app.put('/api/admin/tariffs')
async def set_tariff(data:TariffIn,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        row=await s.scalar(select(DeliveryTariff).where(DeliveryTariff.min_items==data.min_items))
        if not row: row=DeliveryTariff(min_items=data.min_items);s.add(row)
        row.price=data.price;await s.commit();return {'ok':True}
@app.get('/api/admin/orders')
async def admin_orders(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(Order).order_by(desc(Order.id)).limit(200))).all()
        return [{'id':o.id,'user_tg_id':o.user_tg_id,'name':o.full_name,'phone':o.phone,'region':o.region,'district':o.district,'items':json.loads(o.items_json),'product_total':o.product_total,'delivery_fee':o.delivery_fee,'status':o.status,'payment_status':o.payment_status,'receipt':o.receipt_file_id} for o in rows]
@app.put('/api/admin/orders/{order_id}')
async def update_order(order_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        o=await s.get(Order,order_id)
        if not o: raise HTTPException(404,'Buyurtma topilmadi')
        if 'status' in data: o.status=str(data['status'])[:60]
        if 'payment_status' in data: o.payment_status=str(data['payment_status'])[:40]
        await s.commit();return {'ok':True}
app.mount('/static',StaticFiles(directory=str(BASE_DIR/'web')),name='static')
@app.get('/')
async def home():
    return FileResponse(
        str(BASE_DIR/'web'/'index.html'),
        headers={'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0', 'Pragma': 'no-cache', 'Expires': '0'}
    )
@app.get('/admin')
async def admin():
    return FileResponse(
        str(BASE_DIR/'web'/'admin.html'),
        headers={'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0', 'Pragma': 'no-cache', 'Expires': '0'}
    )
