# OnlineXaridBot — bitta Render Web Service

## Render sozlamalari (Free Web Service)
Build Command:
```bash
pip install -r requirements.txt
```
Start Command:
```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

**Background Worker kerak emas.** FastAPI ishga tushganda Telegram bot polling ham alohida asyncio task sifatida ishga tushadi. Web Service to‘xtasa yoki uxlab qolsa, bot ham vaqtincha javob bermaydi.

## Environment Variables
Render → Web Service → Environment:
- `BOT_TOKEN` — BotFather tokeni
- `BOT_USERNAME` — bot username ( @ belgisiz yoki bilan)
- `WEBAPP_URL` — shu Web Service’ning HTTPS manzili, masalan `https://your-app.onrender.com`
- `ADMIN_IDS` — admin Telegram raqamli ID’lari, vergul bilan ajratilgan
- `DATABASE_URL` — tavsiya: Render PostgreSQL URL, async driver formatida `postgresql+asyncpg://...`
- `STORE_NAME` — do‘kon nomi

O‘zgaruvchilarni saqlagach, Render’da Manual Deploy → Deploy latest commit qiling.

## Lokal ishga tushirish
```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Shu bitta buyruq web server va Telegram botni birgalikda ishga tushiradi. Endi `python -m bot.main` ni parallel ishga tushirmang — bitta token bilan ikki polling jarayoni to‘qnashadi.

## Tekshirish
1. Render Logs’da `Telegram polling background task started` yozuvini tekshiring.
2. Keyin `Run polling for bot @...` logi chiqishi kerak.
3. Telegram’da botga `/start` yuboring.
4. Web manzilni brauzerda ochib, Mini App ishlashini tekshiring.

## Muhim cheklovlar
- Render Free Web Service ma’lum vaqt so‘rov bo‘lmasa uxlab qolishi mumkin. U uxlaganda bot ham javob bermaydi; birinchi so‘rov uyg‘otishi mumkin, ammo doimiy uptime kafolatlanmaydi.
- Bitta Web Service instance ishlating. Bir nechta instance yoqilsa, har biri bot polling boshlashi va Telegram polling to‘qnashuvi yuz berishi mumkin.
- SQLite faqat bitta service uchun ishlatilishi mumkin, ammo deploy/restartlarda lokal disk ma’lumotlari saqlanishi kafolatlanmaydi. Doimiy ma’lumotlar uchun PostgreSQL va persistent storage ishlating.
- Telegram botning bank bildirishnomalarini Telethon orqali avtomatik o‘qish bu buildda hali ulanmagan.


## Pochta tariflari va rang/razmer ombori
- Admin panel → **Pochta narxlari**: 1, 2, 3, 4, 5, 6 va 7+ dona uchun alohida narxni so‘mda kiriting va Saqlash tugmasini bosing.
- Mini App savatida mahsulotlar soniga mos pochta narxi ko‘rsatiladi; checkout vaqtida server tarifni qayta hisoblaydi.
- Admin panel → Mahsulotlar: ranglar va razmerlarni vergul bilan kiriting. Jadval avtomatik ravishda har bir rang × razmer kombinatsiyasini chiqaradi. Har bir katakda ombordagi dona sonini belgilang.
- Variantlar alohida `product_variants` jadvalida saqlanadi. Xaridor rang va razmerni tanlaydi; buyurtma paytida aynan shu variant omboridan ayriladi.


## Mini App cache refresh
Page responses send no-cache headers. Newly generated Telegram /start buttons use the versioned URL `?v=20261210-2`. After deploying, send /start again and use the NEW button; old messages retain the old URL.
