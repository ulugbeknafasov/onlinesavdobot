# OnlineXaridBot — bitta Render Web Service

## Render sozlamalari

Build Command:
```bash
pip install -r requirements.txt
```

Start Command (o‘zgartirmang):
```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

FastAPI ishga tushganda Telegram bot polling ham shu jarayonda boshlanadi. Shu bot tokeni bilan boshqa Worker, Web Service yoki lokal terminalda pollingni bir vaqtda ishga tushirmang — `TelegramConflictError` yuz beradi.

## Environment Variables

- `BOT_TOKEN` — BotFather tokeni
- `WEBAPP_URL` — Render Web Service HTTPS manzili
- `ADMIN_IDS` — admin Telegram ID raqamlari, vergul bilan
- `DATABASE_URL` — tavsiya: Render PostgreSQL async URL (`postgresql+asyncpg://...`)
- `STORE_NAME` — do‘kon nomi
- `CONTACT_TELEGRAM_URL` — mijozlar murojaat qiladigan Telegram profil havolasi (ixtiyoriy)

## Ushbu versiyada kiritilgan

### Xaridor Mini App
- Mobil ekranga mos 4 ta pastki menyu: Bosh sahifa, Katalog, Savat, Profil.
- Bosh sahifada kategoriya bloki va yuqori qidiruv maydoni yo‘q.
- Admin kiritgan 25 tagacha reklama banneri 3 soniyada almashadi; raqam ko‘rsatilmaydi; reklama bosilganda bog‘langan mahsulot ochiladi.
- Katalogda faqat faol mahsuloti mavjud kataloglar ko‘rinadi.
- Mahsulot rasmlari fayl sifatida yuklanadi; bir nechta asosiy rasm va rangga alohida rasm biriktirish qo‘llab-quvvatlanadi.
- Ranglar rang namunasi bilan, razmerlar esa mavjud/tugagan holatda ko‘rsatiladi.
- Reyting va sharhlar moduli yo‘q.
- Savat mahsulotni band qilmaydi. Savat ochilganda serverdagi qoldiq qayta tekshiriladi; tugagan variant savatdan olib tashlanadi. Qoldiq faqat checkout muvaffaqiyatli bo‘lganda atomik kamaytiriladi.
- Savatda promokod maydoni, chegirma, pochta narxi va jami ko‘rsatiladi.
- Checkoutdan keyin yetkazib berish to‘lovi uchun karta rekvizitlari va chek yuklash oynasi chiqadi.
- Buyurtmalar bitta ro‘yxatda ko‘rsatiladi; “Faollar/Hammasi”, “Olindi” va elektron chek bo‘limlari yo‘q. Uyga yetkazish uchun viloyat/tuman olinadi; kuryer tumaniga yetganda aniq manzilni xaridordan oladi.
- Profil: Buyurtmalarim, Sozlamalar, Biz bilan bog‘laning. Email maydoni yo‘q.

### Admin panel
- Mahsulot qo‘shish, tahrirlash, faol/nofaol qilish va olib tashlash.
- Mahsulotga PRD-0001 shaklida kod beriladi; mahsulot o‘chirilganda eng kichik bo‘sh kod keyingi mahsulotga qayta berilishi mumkin.
- Rang × razmer ombori, qoldiqni yangilash va ombor harakati tarixi.
- Katalog nomlarini ko‘rish va o‘zgartirish.
- 1–10 dona va 10+ uchun pochta tariflari.
- 25 tagacha reklama: qo‘shish, tahrirlash, faollashtirish, olib tashlash, tartiblash, ko‘rish/bosish statistikasi.
- Buyurtmalar holatini boshqarish.
- To‘lov cheklarini ko‘rish va qo‘lda tasdiqlash/rad etish.
- Karta rekvizitlarini qo‘shish/olib tashlash/faollashtirish.
- Promokodlar: foiz yoki belgilangan so‘m chegirmasi, foydalanish limiti, tugash sanasi.
- Mijozlar ro‘yxati, savdo statistikasi va CSV eksport.
- Qaytarish va kafolat matnlarini admin paneldan tahrirlash.
- Telegram aloqa profil havolasini sozlash.

## To‘lovlar haqida muhim izoh

Ushbu kodda Uzcard/Humo/Click/Payme merchant API avtomatik to‘lov integratsiyasi yo‘q. Admin kiritgan karta rekvizitlari xaridorga ko‘rsatiladi, xaridor chek rasmini yuklaydi, admin esa to‘lovni qo‘lda tasdiqlaydi. Avtomatik bank bildirishnomasi bilan tekshirish uchun tanlangan bank/provayder API yoki rasmiy merchant integratsiyasi alohida kerak.

## Hozircha to‘liq ulanmagan bo‘limlar

- Telegram kanalga avtomatik post joylash — kanal ID, bot admin huquqi va post shabloni bilan alohida ulash kerak.
- Bot ichidagi support chat — hozir profil orqali Telegram kontakt havolasiga o‘tish ishlaydi; operatorlar paneli va chat navbati alohida integratsiya talab qiladi.
- Avtomatik backup/restore — PostgreSQL va doimiy backup saqlash joyi konfiguratsiyasini talab qiladi.
- Admin rollari/huquqlarining batafsil boshqaruvi — hozir `ADMIN_IDS` orqali admin tekshiriladi.
- Mahsulot va reklama rasmlari `uploads/` papkasiga yoziladi. Render ephemeral filesystem deploy/restartda fayllarni yo‘qotishi mumkin. Doimiy rasm saqlash uchun persistent disk yoki S3-compatible object storage ulang.

## Deploy

1. ZIP ichidagi `app`, `bot`, `web`, `requirements.txt`, `README.md` fayllarini GitHub repozitoriyangizdagi mos fayllar bilan almashtiring.
2. GitHub'da commit qiling.
3. Render → Manual Deploy → Deploy latest commit.
4. Botga `/start` yuborib yangi Mini App tugmasini oching.

Python va JavaScript sintaksis tekshiruvlari bajarilgan. To‘liq production sinovi (Render, PostgreSQL, Telegram tokeni, real to‘lov va rasm storage) sizning Render muhitida yakunlanishi kerak.
