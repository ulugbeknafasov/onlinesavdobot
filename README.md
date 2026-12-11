# OnlineXaridBot — yangilangan versiya

## Render
Build: `pip install -r requirements.txt`
Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`

## ENV
- `BOT_TOKEN` — BotFather tokeni
- `WEBAPP_URL` — Render HTTPS manzili
- `ADMIN_IDS` — boshlang‘ich admin Telegram ID raqamlari (vergul bilan)
- `DATABASE_URL` — PostgreSQL async URL yoki SQLite URL
- `STORE_NAME` — do‘kon nomi
- `CONTACT_TELEGRAM_URL` — ixtiyoriy aloqa havolasi

## Yangilangan imkoniyatlar
- Birinchi marta kirgan foydalanuvchi uchun ro‘yxatdan o‘tish: ism majburiy; familiya va telefon ixtiyoriy. Ism/familiya tekshiruvi va +998 telefon validatsiyasi backendda ham bajariladi.
- Checkout profilidagi ism, familiya va telefonni avtomatik to‘ldiradi; ism va telefon majburiy, familiya ixtiyoriy, hudud va tuman majburiy. Xaridor maydonlarni tahrirlashi mumkin.
- Viloyat/shahar va unga bog‘liq tuman/shahar tanlash uchun qidiruvli modal.
- Reklama 5 soniyada almashadi; foydalanuvchi surishni boshlaganda avtomatik almashish to‘xtaydi, qo‘yib yuborgach tanlangan banner 7 soniya ko‘rsatiladi va aylanish davom etadi.
- Admin mahsulot tahriri, rasm preview, reklama rasmini tanlash/almashtirish preview, ombor boshqaruvi uchun modal va ombor tarixi.
- Admin statistikasida buyurtma holatlari, bajarilgan/qaytarilgan buyurtmalar, summalar va davr hisobotlari.
- Qo‘llab-quvvatlash Telegram profili va kanal havolasi adminning Qo‘llab-quvvatlash bo‘limidan sozlanadi.
- Admin sozlamalarida admin qo‘shish va bot foydalanuvchilariga xabar yuborish.
- Admin va savdo Mini App bo‘ylab yagona chiziqli SVG ikonlar, premium responsive dizayn, animatsiyali modal/toast effektlari.
- Admin xavfsizlik/backup sahifasi va mahsulotlarni kanalga yuborish sahifasi mavjud emas.
- To‘lovlar avtomatik emas: xaridor chek yuboradi, admin qo‘lda tasdiqlaydi.

- To‘lov cheki yuborilganda admin Telegramiga faqat to‘lovni tekshirish uchun zarur ma’lumotlar va chek keladi; aynan ikki tugma: “To‘lovni tasdiqlash” va “Bekor qilish”.
- To‘lov tasdiqlangandan keyingina adminlarga to‘liq buyurtma tafsilotlari va tanlangan rangga tegishli mahsulot rasmi yuboriladi; “Buyurtma tayyor” tugmasi bosilgach, holat “Buyurtma yo‘lda”ga o‘tadi.
- Admin buyurtmalari “Faol buyurtmalar” va “Yakunlangan” bo‘limlariga ajratilgan; har birida faqat shu guruhdagi buyurtmalar ko‘rinadi.
- Mahsulotga bir nechta rasm va MP4/WEBM/MOV video yuklash, tanlangan media preview va mahsulot sahifasida ko‘rsatish qo‘shildi.

## Eslatma
Manzil tanlash ro‘yxatlari ilovaga kiritilgan statik ma’lumotlar asosida ishlaydi; ma’muriy hududlar o‘zgarsa, `web/index.html` dagi `REGION_DATA` yangilanishi kerak. Render ephemeral diskida yuklangan rasmlar restart/deploydan keyin yo‘qolishi mumkin; production uchun persistent/object storage kerak.

Deploydan oldin real Telegram WebApp, PostgreSQL va Render muhitida sinovdan o‘tkazing.

## Profil va checkout validatsiyasi
- Ism majburiy; familiya ixtiyoriy. Har ikkisi kamida 3 harf, raqam va pastki chiziqsiz; o‘zbekcha apostrof/tutuq belgisi, bo‘shliq va defisga ruxsat beriladi.
- Profil telefon raqami ixtiyoriy; kiritilsa +998 dan keyin aynan 9 raqam bo‘lishi kerak. Checkoutda telefon majburiy.
- Checkoutda viloyat/shahar va tegishli tuman/shahar tanlanishi majburiy.
- Admin reklama rasmini mahsulot rasmlaridagi kabi tanlab, preview ko‘rishi va tahrirlashda almashtirishi mumkin.
