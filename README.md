# OnlineXaridBot — yangilangan MVP

## Render arxitekturasi (tavsiya)
Bitta repository’dan ikkita Render service yarating:
1. **Web Service** — Build: `pip install -r requirements.txt`; Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
2. **Background Worker** — Build: `pip install -r requirements.txt`; Start: `python -m bot.main`

Ikkala service’da ham bir xil Environment Variables bo‘lishi kerak:
- `BOT_TOKEN`
- `BOT_USERNAME`
- `WEBAPP_URL` — Web Service HTTPS manzili
- `ADMIN_IDS` — Telegram raqamli ID’lar, vergul bilan
- `DATABASE_URL` — Render PostgreSQL connection string (async driver formati, masalan `postgresql+asyncpg://...`)
- `STORE_NAME`

PostgreSQL ishlatilganda `requirements.txt` ichida asyncpg bo‘lishi kerak. SQLite’ni ikki alohida Render service orasida umumiy DB sifatida ishlatmang.

## Lokal ishga tushirish
Python 3.12 tavsiya etiladi:
`pip install -r requirements.txt`
`uvicorn app.main:app --host 0.0.0.0 --port 8000`
Alohida terminalda: `python -m bot.main`

## Yangilanishlar
- BTS tariflari va BTS jo‘natmalari interfeysi olib tashlandi.
- Admin panel yangilandi: dashboard, buyurtmalar, mahsulotlar, yetkazib berish tariflari, to‘lovlar va Telegram ulash bo‘limlari.
- Mahsulotga rang/razmer variantlari va har bir variant uchun alohida ombor qoldig‘i kiritish qo‘shildi.
- Xaridor Mini App’da rang/razmer tanlash va variantni savatga qo‘shish mavjud.
- Pastki navigatsiyada faqat Bosh sahifa, Katalog, Savat, Profil qoldi.

## To‘lovni Telegram xabarnomasi bilan tekshirish
Hozirgi kod chekni admin ko‘rib tasdiqlashi uchun MVP. Bank bot xabarlarini avtomatik o‘qish hali ishga tushirilmagan. Buning uchun alohida xizmat Telegram akkaunti, `my.telegram.org` dan olingan `API_ID` va `API_HASH`, bank xabarnoma botining aniq username’i, Telethon login va xavfsiz session saqlash mexanizmi kerak bo‘ladi. API_HASH, login kodi, 2FA paroli yoki session string’ni hech qachon chatga yoki frontendga joylamang; Render Environment Variables yoki secret store’da saqlang. Telegram user-session’ni admin paneldan raw credentials bilan ulгах xavfsiz emas.

## Muhim
Bu hali ishlab chiqarish darajasidagi to‘liq to‘lov avtomatizatsiyasi emas. Render’da deploy qilishdan oldin PostgreSQL ulanishini, admin ID’ni va HTTPS WEBAPP_URL’ni tekshiring. Mavjud SQLite ma’lumotlari PostgreSQL’ga avtomatik ko‘chmaydi.
