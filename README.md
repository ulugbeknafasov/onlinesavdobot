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
- Savdo Mini App ochilganda profil, mahsulotlar, kategoriyalar, reklamalar, tariflar va umumiy sozlamalar so‘rovlari parallel boshlanadi; bo‘limlar o‘z ma’lumoti tayyor bo‘lishi bilan yangilanadi. Savat mahsulot ma’lumotlari kelgach chiziladi.
- Admin mahsulot rasmlari 3 tadan parallel yuklanadi; brauzer qo‘llasa katta rasmlar WebP formatiga siqiladi. Yuklanish jarayoni ko‘rsatiladi.
- Mahsulotga ixtiyoriy MP4, WEBM yoki MOV video (50 MB gacha) biriktirish, oldindan ko‘rish, almashtirish va o‘chirish mumkin. Eski bazalar uchun `products.video_url` ustuni avtomatik migratsiya qilinadi.
- Katalog va admin mahsulot ro‘yxati rang/razmer variantlarini bitta qo‘shimcha so‘rov bilan oladi; mahsulotlar soni oshganda N+1 so‘rovlar kamayadi.
- Admin statistikasida buyurtma holatlari, bajarilgan/qaytarilgan buyurtmalar, summalar va davr hisobotlari.
- Qo‘llab-quvvatlash Telegram profili va kanal havolasi adminning Qo‘llab-quvvatlash bo‘limidan sozlanadi.
- Admin sozlamalarida admin qo‘shish va bot foydalanuvchilariga xabar yuborish.
- Admin va savdo Mini App bo‘ylab yagona chiziqli SVG ikonlar, premium responsive dizayn, animatsiyali modal/toast effektlari.
- Admin xavfsizlik/backup sahifasi va mahsulotlarni kanalga yuborish sahifasi mavjud emas.
- To‘lovlar avtomatik emas: xaridor chek yuboradi, admin qo‘lda tasdiqlaydi.

## Eslatma
Manzil tanlash ro‘yxatlari ilovaga kiritilgan statik ma’lumotlar asosida ishlaydi; ma’muriy hududlar o‘zgarsa, `web/index.html` dagi `REGION_DATA` yangilanishi kerak. Render ephemeral diskida yuklangan rasmlar restart/deploydan keyin yo‘qolishi mumkin; production uchun persistent/object storage kerak.

Deploydan oldin real Telegram WebApp, PostgreSQL va Render muhitida sinovdan o‘tkazing.

## Profil va checkout validatsiyasi
- Ism majburiy; familiya ixtiyoriy. Har ikkisi kamida 3 harf, raqam va pastki chiziqsiz; o‘zbekcha apostrof/tutuq belgisi, bo‘shliq va defisga ruxsat beriladi.
- Profil telefon raqami ixtiyoriy; kiritilsa +998 dan keyin aynan 9 raqam bo‘lishi kerak. Checkoutda telefon majburiy.
- Checkoutda viloyat/shahar va tegishli tuman/shahar tanlanishi majburiy.
- Admin reklama rasmini mahsulot rasmlaridagi kabi tanlab, preview ko‘rishi va tahrirlashda almashtirishi mumkin.

## Recent checkout and promo-code changes
- Checkout now calculates a payment quote only; it does not create an order, reserve stock, consume a promo code, or notify admins.
- An order is created only after the customer selects a receipt image and presses **Chekni yuborish**.
- Before receipt submission, leaving the Mini App or returning from the payment screen leaves the cart unchanged and creates no order.
- Stock is deducted and the admin receipt review flow starts only after a successful receipt submission.
- Each Telegram profile can redeem each promo code once. A redemption is recorded only when a receipt-backed order is created; a profile may still use different promo codes.
- Checkout submission uses an idempotency key to prevent duplicate orders on repeated submissions.
- Payment details show the postage fee due now and the product amount due on delivery. Card numbers are displayed in groups of four, copied without spaces, and the cardholder name is shown.


## Qo‘shimcha yangilanishlar
- To‘lov oynasida faqat pochta xarajati alohida ko‘rsatiladi; muhim eslatmada pochta va mahsulot narxlari checkout hisobidan dinamik olinadi.
- Chek rasmi tanlangach, rasm tanlash paneli yashiriladi; rasmni almashtirish orqali qayta tanlash mumkin.
- Adminlarni boshqarish: ro‘yxatni ko‘rish va qo‘shimcha adminni o‘chirish API/UI qo‘shildi. `ADMIN_IDS` muhit o‘zgaruvchisidagi asosiy adminlar o‘chirilmaydi.
- Dashboardda buyurtmalar soni, bajarilgan, yo‘ldagi, bekor qilingan buyurtmalar, bugungi ko‘rsatkichlar, holatlar taqsimoti, 7 kunlik savdo grafigi va so‘nggi buyurtmalar chiqariladi.
- Telegram admin xabarlari va holatlarini sinxronlashtirishning avvalgi o‘zgarishlari saqlangan.
