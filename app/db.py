from datetime import datetime
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import String, Integer, Boolean, DateTime, Text, ForeignKey, func, select, UniqueConstraint
from app.config import DATABASE_URL

engine=create_async_engine(DATABASE_URL, echo=False)
Session=async_sessionmaker(engine, expire_on_commit=False)
class Base(DeclarativeBase): pass
class User(Base):
    __tablename__='users'
    id:Mapped[int]=mapped_column(primary_key=True)
    tg_id:Mapped[int]=mapped_column(Integer,unique=True,index=True)
    full_name:Mapped[str]=mapped_column(String(200),default='')
    username:Mapped[str]=mapped_column(String(100),default='')
    phone:Mapped[str]=mapped_column(String(30),default='')
    father_name:Mapped[str]=mapped_column(String(100),default='')
    birth_date:Mapped[str]=mapped_column(String(20),default='')
    gender:Mapped[str]=mapped_column(String(20),default='')
    registered:Mapped[bool]=mapped_column(Boolean,default=True)
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())
class Product(Base):
    __tablename__='products'
    id:Mapped[int]=mapped_column(primary_key=True)
    product_code:Mapped[str]=mapped_column(String(40),unique=True,index=True,default='')
    title:Mapped[str]=mapped_column(String(200))
    description:Mapped[str]=mapped_column(Text,default='')
    price:Mapped[int]=mapped_column(Integer)
    old_price:Mapped[int]=mapped_column(Integer,default=0)
    image_url:Mapped[str]=mapped_column(Text,default='')
    images_json:Mapped[str]=mapped_column(Text,default='[]')
    video_url:Mapped[str]=mapped_column(Text,default='')
    category:Mapped[str]=mapped_column(String(100),default='Boshqa')
    stock:Mapped[int]=mapped_column(Integer,default=0)
    active:Mapped[bool]=mapped_column(Boolean,default=True)
class ProductVariant(Base):
    __tablename__='product_variants'
    id:Mapped[int]=mapped_column(primary_key=True)
    product_id:Mapped[int]=mapped_column(ForeignKey('products.id'),index=True)
    color:Mapped[str]=mapped_column(String(60),default='')
    color_hex:Mapped[str]=mapped_column(String(12),default='#999999')
    size:Mapped[str]=mapped_column(String(30),default='')
    stock:Mapped[int]=mapped_column(Integer,default=0)
    image_url:Mapped[str]=mapped_column(Text,default='')
    images_json:Mapped[str]=mapped_column(Text,default='[]')
class DeliveryTariff(Base):
    __tablename__='delivery_tariffs'
    id:Mapped[int]=mapped_column(primary_key=True)
    min_items:Mapped[int]=mapped_column(Integer,unique=True)
    price:Mapped[int]=mapped_column(Integer,default=0)
class Advertisement(Base):
    __tablename__='advertisements'
    id:Mapped[int]=mapped_column(primary_key=True)
    title:Mapped[str]=mapped_column(String(200),default='')
    subtitle:Mapped[str]=mapped_column(String(300),default='')
    image_url:Mapped[str]=mapped_column(Text,default='')
    product_code:Mapped[str]=mapped_column(String(40),index=True)
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    position:Mapped[int]=mapped_column(Integer,default=0)
    views:Mapped[int]=mapped_column(Integer,default=0)
    clicks:Mapped[int]=mapped_column(Integer,default=0)
class Order(Base):
    __tablename__='orders'
    id:Mapped[int]=mapped_column(primary_key=True)
    user_tg_id:Mapped[int]=mapped_column(Integer,index=True)
    full_name:Mapped[str]=mapped_column(String(200))
    phone:Mapped[str]=mapped_column(String(30))
    region:Mapped[str]=mapped_column(String(100))
    district:Mapped[str]=mapped_column(String(100))
    items_json:Mapped[str]=mapped_column(Text)
    product_total:Mapped[int]=mapped_column(Integer)
    item_count:Mapped[int]=mapped_column(Integer)
    delivery_fee:Mapped[int]=mapped_column(Integer)
    status:Mapped[str]=mapped_column(String(60),default='To‘lov tasdiqlanishi kutilmoqda')
    payment_status:Mapped[str]=mapped_column(String(40),default='Kutilmoqda')
    receipt_file_id:Mapped[str]=mapped_column(Text,default='')
    promo_code:Mapped[str]=mapped_column(String(40),default='')
    discount_amount:Mapped[int]=mapped_column(Integer,default=0)
    checkout_key:Mapped[str|None]=mapped_column(String(64),unique=True,nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())
async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # create_all does not add columns to an existing installation; these small migrations keep old databases usable.
        def migrate(sync_conn):
            from sqlalchemy import inspect, text
            insp=inspect(sync_conn)
            dialect=sync_conn.dialect.name
            additions={
              'products': {'product_code': "VARCHAR(40) DEFAULT ''", 'images_json': "TEXT DEFAULT '[]'", 'video_url': "TEXT DEFAULT ''"},
              'product_variants': {'color_hex': "VARCHAR(12) DEFAULT '#999999'", 'image_url': "TEXT DEFAULT ''", 'images_json': "TEXT DEFAULT '[]'"},
              'orders': {'promo_code': "VARCHAR(40) DEFAULT ''", 'discount_amount': "INTEGER DEFAULT 0", 'checkout_key': "VARCHAR(64)"},
              'users': {'father_name': "VARCHAR(100) DEFAULT ''", 'birth_date': "VARCHAR(20) DEFAULT ''", 'gender': "VARCHAR(20) DEFAULT ''", 'registered': "BOOLEAN DEFAULT TRUE"},
            }
            for table, cols in additions.items():
                if table not in insp.get_table_names(): continue
                existing={c['name'] for c in insp.get_columns(table)}
                for col, spec in cols.items():
                    if col not in existing:
                        sync_conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {col} {spec}'))
            if 'orders' in insp.get_table_names():
                try: sync_conn.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS ix_orders_checkout_key ON orders (checkout_key)'))
                except Exception: pass
                try: sync_conn.execute(text("INSERT INTO promo_redemptions (user_tg_id, promo_code, order_id) SELECT o.user_tg_id, o.promo_code, o.id FROM orders o WHERE COALESCE(o.promo_code,'') != '' AND COALESCE(o.receipt_file_id,'') != '' AND NOT EXISTS (SELECT 1 FROM promo_redemptions r WHERE r.user_tg_id=o.user_tg_id AND r.promo_code=o.promo_code)"))
                except Exception: pass
            if 'products' in insp.get_table_names():
                sync_conn.execute(text("UPDATE products SET product_code = 'PRD-' || printf('%04d', id) WHERE product_code IS NULL OR product_code = ''" if dialect == 'sqlite' else "UPDATE products SET product_code = 'PRD-' || LPAD(id::text, 4, '0') WHERE product_code IS NULL OR product_code = ''"))
                try: sync_conn.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS ix_products_product_code ON products (product_code)'))
                except Exception: pass
        await conn.run_sync(migrate)
    async with Session() as s:
        for n in range(1,11):
            exists=await s.scalar(select(DeliveryTariff).where(DeliveryTariff.min_items==n))
            if not exists: s.add(DeliveryTariff(min_items=n,price=0))
        await s.commit()


class PaymentMethod(Base):
    __tablename__='payment_methods'
    id:Mapped[int]=mapped_column(primary_key=True)
    title:Mapped[str]=mapped_column(String(100))
    card_number:Mapped[str]=mapped_column(String(40),default='')
    holder:Mapped[str]=mapped_column(String(120),default='')
    provider:Mapped[str]=mapped_column(String(50),default='Uzcard')
    account_label:Mapped[str]=mapped_column(String(100),default='')
    active:Mapped[bool]=mapped_column(Boolean,default=True)
class PromoCode(Base):
    __tablename__='promo_codes'
    id:Mapped[int]=mapped_column(primary_key=True)
    code:Mapped[str]=mapped_column(String(40),unique=True,index=True)
    kind:Mapped[str]=mapped_column(String(10),default='percent')
    value:Mapped[int]=mapped_column(Integer,default=0)
    max_uses:Mapped[int]=mapped_column(Integer,default=0)
    used:Mapped[int]=mapped_column(Integer,default=0)
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    expires_at:Mapped[str]=mapped_column(String(30),default='')
class PromoRedemption(Base):
    __tablename__='promo_redemptions'
    __table_args__=(UniqueConstraint('user_tg_id','promo_code',name='uq_promo_user_once'),)
    id:Mapped[int]=mapped_column(primary_key=True)
    user_tg_id:Mapped[int]=mapped_column(Integer,index=True)
    promo_code:Mapped[str]=mapped_column(String(40),index=True)
    order_id:Mapped[int]=mapped_column(Integer,index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())

class StoreSetting(Base):
    __tablename__='store_settings'
    id:Mapped[int]=mapped_column(primary_key=True)
    key:Mapped[str]=mapped_column(String(80),unique=True,index=True)
    value:Mapped[str]=mapped_column(Text,default='')


class StockMovement(Base):
    __tablename__='stock_movements'
    id:Mapped[int]=mapped_column(primary_key=True)
    product_id:Mapped[int]=mapped_column(Integer,index=True)
    variant_id:Mapped[int]=mapped_column(Integer,nullable=True)
    delta:Mapped[int]=mapped_column(Integer)
    reason:Mapped[str]=mapped_column(String(120),default='')
    actor_tg_id:Mapped[int]=mapped_column(Integer,default=0)
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())


class OrderTelegramMessage(Base):
    __tablename__='order_telegram_messages'
    __table_args__=(UniqueConstraint('order_id','chat_id','kind',name='uq_order_tg_message'),)
    id:Mapped[int]=mapped_column(primary_key=True)
    order_id:Mapped[int]=mapped_column(ForeignKey('orders.id'),index=True)
    chat_id:Mapped[int]=mapped_column(Integer,index=True)
    message_id:Mapped[int]=mapped_column(Integer)
    kind:Mapped[str]=mapped_column(String(30),default='admin_order')
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())
