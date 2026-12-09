# OnlineXaridBot MVP

Telegram bot + Telegram Mini App + alohida admin web panel. Barcha mijoz sahifalari Mini App ichida.

## Ishga tushirish (Python 3.12)

1. Virtual muhit yarating:
   `python -m venv .venv`
2. Faollashtiring (Windows PowerShell):
   `.venv\\Scripts\\Activate.ps1`
3. Paketlar:
   `pip install -r requirements.txt`
4. `.env.example` faylini `.env` deb nusxalang va `BOT_TOKEN`, `WEBAPP_URL`, `ADMIN_IDS` ni kiriting.
5. Backend:
   `uvicorn app.main:app --host 0.0.0.0 --port 8000`
6. Botni alohida terminalda:
   `python -m bot.main`

`WEBAPP_URL` HTTPS manzil bo‘lishi kerak. Telegram Mini App faqat bot ichidan ochilganda Telegram initData bilan API autentifikatsiya ishlaydi.

## Muhim holatlar
- Hozirgi MVP chek rasm qabul qiladi, lekin OCR va bank xabarnomasi bilan avtomatik tasdiqlash hali ulanmagan. Chekni admin tekshirishi kerak.
- Yetkazib berish tariflari admin panelda belgilanadi.
- Mahsulotlar admin paneldan qo‘shiladi.
- Bot faqat `/start` va Mini App ochish tugmasidan iborat.
- Admin ID `ADMIN_IDS` ichida ko‘rsatiladi.

Bu birinchi ishlaydigan asosiy versiya. Ishlab chiqarishdan oldin HTTPS, PostgreSQL, fayl saqlash xizmati, migration, testlar, chek tekshirish va Telegram bildirishnomalarini yakunlash zarur.
