import json, hashlib, hmac, time, asyncio, logging, os, uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qsl
from fastapi import FastAPI, HTTPException, Header, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, desc, func
from app.config import BOT_TOKEN, ADMIN_IDS, CONTACT_TELEGRAM_URL
from aiogram import Bot
from bot.main import dp as telegram_dp
from app.db import Session, init_db, User, Product, ProductVariant, DeliveryTariff, Order, Advertisement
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
    full_name:str; phone:str; region:str; district:str; items:list[dict]
class VariantIn(BaseModel):
    color:str=''; color_hex:str='#999999'; size:str=''; stock:int=Field(ge=0); image_url:str=''
class ProductIn(BaseModel):
    title:str; description:str=''; price:int=Field(ge=0); old_price:int=0; image_url:str=''; category:str='Boshqa'; stock:int=Field(ge=0); variants:list[VariantIn]=[]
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
        if not u: u=User(tg_id=tg['id'],full_name=tg.get('first_name',''),username=tg.get('username',''));s.add(u);await s.commit()
    return tg
async def require_admin(raw:str):
    u=await current_user(raw)
    if u['id'] not in ADMIN_IDS: raise HTTPException(403,'Admin ruxsati kerak')
    return u
@app.post('/api/upload')
async def upload_image(file:UploadFile=File(...),x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    if not file.content_type or not file.content_type.startswith('image/'): raise HTTPException(400,'Faqat rasm fayli yuklang')
    ext=Path(file.filename or '').suffix.lower()
    if ext not in {'.jpg','.jpeg','.png','.webp','.gif'}: ext={ 'image/jpeg':'.jpg','image/png':'.png','image/webp':'.webp','image/gif':'.gif'}.get(file.content_type,'.jpg')
    data=await file.read()
    if not data or len(data)>8*1024*1024: raise HTTPException(400,'Rasm 8 MB dan kichik bo‘lishi kerak')
    name=f'{uuid.uuid4().hex}{ext}';(UPLOAD_DIR/name).write_bytes(data)
    return {'url':f'/uploads/{name}'}
@app.get('/api/products')
async def products(category:str|None=None):
    async with Session() as s:
        q=select(Product).where(Product.active==True).order_by(desc(Product.id))
        if category and category!='Barchasi': q=q.where(Product.category==category)
        rows=(await s.scalars(q)).all();out=[]
        for p in rows:
            vs=(await s.scalars(select(ProductVariant).where(ProductVariant.product_id==p.id))).all()
            out.append(dict(id=p.id,product_code=p.product_code,title=p.title,description=p.description,price=p.price,old_price=p.old_price,image_url=p.image_url,category=p.category,stock=p.stock,variants=[{'id':v.id,'color':v.color,'color_hex':v.color_hex,'size':v.size,'stock':v.stock,'image_url':v.image_url} for v in vs]))
        return out
@app.get('/api/settings/public')
async def public_settings():
    return {'contact_telegram_url': CONTACT_TELEGRAM_URL}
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
@app.get('/api/me')
async def me(x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    async with Session() as s:
        u=await s.scalar(select(User).where(User.tg_id==tg['id']))
        return {'id':tg['id'],'name':u.full_name or tg.get('first_name',''),'father_name':u.father_name,'birth_date':u.birth_date,'gender':u.gender,'phone':u.phone or tg.get('phone_number',''),'username':tg.get('username','')}
@app.put('/api/me')
async def update_me(data:ProfileIn,x_telegram_init_data:str=Header(default='')):
    tg=await current_user(x_telegram_init_data)
    async with Session() as s:
        u=await s.scalar(select(User).where(User.tg_id==tg['id']))
        u.full_name=data.full_name[:200];u.father_name=data.father_name[:100];u.birth_date=data.birth_date[:20];u.gender=data.gender[:20];u.phone=data.phone[:30];await s.commit()
    return {'ok':True}
@app.get('/api/tariffs')
async def tariffs():
    async with Session() as s:
        rows=(await s.scalars(select(DeliveryTariff).order_by(DeliveryTariff.min_items))).all();return [{'min_items':x.min_items,'price':x.price} for x in rows]
@app.post('/api/checkout')
async def checkout(data:Checkout,x_telegram_init_data:str=Header(default='')):
    u=await current_user(x_telegram_init_data)
    if not data.items: raise HTTPException(400,'Savat bo‘sh')
    async with Session() as s:
        product_total=0;count=0;clean=[]
        for item in data.items:
            p=await s.get(Product,int(item.get('product_id',0)));q=int(item.get('quantity',0))
            if not p or not p.active or q<1: raise HTTPException(400,'Mahsulot topilmadi')
            variant_id=item.get('variant_id');v=None
            if variant_id:
                v=await s.get(ProductVariant,int(variant_id))
                if not v or v.product_id!=p.id or v.stock<q: raise HTTPException(400,f'{p.title}: tanlangan rang/razmer omborda yetarli emas')
            elif p.stock<q: raise HTTPException(400,f'{p.title}: omborda yetarli mahsulot yo‘q')
            product_total+=p.price*q;count+=q;clean.append({'product_id':p.id,'variant_id':variant_id,'title':p.title,'quantity':q,'unit_price':p.price,'color':item.get('color',''),'size':item.get('size','')})
        tariff=await s.scalar(select(DeliveryTariff).where(DeliveryTariff.min_items==min(count,7)));fee=tariff.price if tariff else 0
        for item in clean:
            p=await s.get(Product,item['product_id']);p.stock-=item['quantity']
            if item.get('variant_id'):
                v=await s.get(ProductVariant,int(item['variant_id']));v.stock-=item['quantity']
        order=Order(user_tg_id=u['id'],full_name=data.full_name,phone=data.phone,region=data.region,district=data.district,items_json=json.dumps(clean,ensure_ascii=False),product_total=product_total,item_count=count,delivery_fee=fee)
        s.add(order);await s.commit();await s.refresh(order);return {'order_id':order.id,'product_total':product_total,'delivery_fee':fee,'pay_now':fee,'pay_on_delivery':product_total,'status':order.status}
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
        p=Product(title=data.title,description=data.description,price=data.price,old_price=data.old_price,image_url=data.image_url,category=data.category,stock=data.stock)
        s.add(p);await s.flush();p.product_code=f'PRD-{p.id:04d}'
        for v in data.variants:s.add(ProductVariant(product_id=p.id,color=v.color,color_hex=v.color_hex,size=v.size,stock=v.stock,image_url=v.image_url))
        if data.variants:p.stock=sum(v.stock for v in data.variants)
        await s.commit();return {'id':p.id,'product_code':p.product_code}
@app.get('/api/admin/products')
async def admin_products(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(Product).order_by(desc(Product.id)))).all()
        return [{'id':p.id,'product_code':p.product_code,'title':p.title,'category':p.category,'active':p.active,'stock':p.stock} for p in rows]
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
async def admin_orders(x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        rows=(await s.scalars(select(Order).order_by(desc(Order.id)).limit(200))).all()
        return [{'id':o.id,'user_tg_id':o.user_tg_id,'name':o.full_name,'phone':o.phone,'region':o.region,'district':o.district,'items':json.loads(o.items_json),'product_total':o.product_total,'delivery_fee':o.delivery_fee,'status':o.status,'payment_status':o.payment_status} for o in rows]
@app.put('/api/admin/orders/{order_id}')
async def update_order(order_id:int,data:dict,x_telegram_init_data:str=Header(default='')):
    await require_admin(x_telegram_init_data)
    async with Session() as s:
        o=await s.get(Order,order_id)
        if not o:raise HTTPException(404,'Buyurtma topilmadi')
        if 'status' in data:o.status=str(data['status'])[:60]
        if 'payment_status' in data:o.payment_status=str(data['payment_status'])[:40]
        await s.commit();return {'ok':True}
app.mount('/uploads',StaticFiles(directory=str(UPLOAD_DIR)),name='uploads')
app.mount('/static',StaticFiles(directory=str(WEB_DIR)),name='static')
@app.get('/')
async def home():return FileResponse(str(WEB_DIR/'index.html'),headers={'Cache-Control':'no-store, no-cache, must-revalidate, max-age=0','Pragma':'no-cache','Expires':'0'})
@app.get('/admin')
async def admin():return FileResponse(str(WEB_DIR/'admin.html'),headers={'Cache-Control':'no-store, no-cache, must-revalidate, max-age=0','Pragma':'no-cache','Expires':'0'})
