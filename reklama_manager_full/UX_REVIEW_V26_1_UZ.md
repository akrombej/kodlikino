# Reklama Manager v26 — UX ko‘rigi va v26.1 reja

## Mahsulot xaritasi

Bu loyiha Telegram Bot API va FastAPI web paneli, Telethon akkaunt ulash sahifasi, worker hamda reklama kampaniyalaridan iborat. `app/static/index.html` asosiy panelni (HTML/CSS/JS bir faylda), `app/static/connect.html` alohida QR/telefon login oqimini ko‘rsatadi. Asosiy pastki navigatsiya: Bosh sahifa, Shablonlar, Statistika, Profil. Xabarlar, Guruhlar, Rejalar, Avto-javob va Missiyalar Bosh sahifa yoki Profil ichidan ochiladi; Premium, kampaniya va admin oqimlari ham mavjud.

## UX kuzatuvlari

- Asosiy sahifada holat, tezkor bo‘limlar va statistika bor, ammo yangi reja tuzishga to‘g‘ridan-to‘g‘ri asosiy tugma yo‘q.
- Ayrim API tugmalari o‘z matnini “Saqlanmoqda…” yoki “Tekshirilmoqda…” deb o‘zgartiradi; qolgan ko‘p so‘rovda boshlangan/bajarilayotgan amal haqida ko‘rinadigan holat yo‘q.
- Ba’zi ro‘yxatlar bo‘sh konteynerda boshlanadi, xato esa faqat yo‘qolib ketadigan toast bilan ko‘rsatiladi. Foydalanuvchi ma’lumot yuklanmadi yoki ro‘yxat bo‘shligini ajrata olmay qolishi mumkin.
- Ekran, modal, toast va spinner animatsiyalari bor, ammo versiya qatlamlarida takrorlangan CSS ularni bir xil sezdirishga to‘sqinlik qiladi. `prefers-reduced-motion` ayrim, ammo hamma yangi holatlarni qamramaydi.
- v26 muhim biznes xavfsizlik chegaralarini allaqachon saqlaydi: reja o‘zi boshlanmaydi, real jo‘natish alohida, xavf tasdig‘i bilan; AI kalitsiz soxta javob yo‘q; guruh/akkaunt ruxsatlari tekshiriladi. Bu oqimlarga tegilmaydi.

## Tasdiqlangan talablar

- Har bir mavjud ekran va asosiy amalni tushunarli, bir xil ko‘rinishga keltirish.
- Ekranga kirish va tugma bosish uchun qisqa, yengil harakat; tarmoq kutishida aynan tegishli tugma yoki kontent holatini ko‘rsatish.
- Muvaffaqiyatsiz yuklashda xato bilan birga shu bo‘limni qayta yuklash tugmasi bo‘lishi.
- Tugma matnini sodda o‘zbek tiliga yaqinlashtirish va Bosh sahifaga reja tuzish yo‘lini qo‘shish.
- `prefers-reduced-motion`ni hurmat qilish; animatsiya ishlashni yoki ma’lumotni to‘smasin.

## Ko‘rib chiqilgan arxitektura

1. **Faqat rang/shriftni almashtirish.** Arzon, lekin kutish, xatodan tiklanish va tugma holati muammosini hal qilmaydi.
2. **Butun app’ni yangi framework’da qayta qurish.** Boshqaruv va ish oqimlari ko‘p; bu xatarlari va regressiyasi katta, dizayn talabi uchun ortiqcha.
3. **Mavjud HTML/CSS/JS oqimini saqlab, umumiy micro-interaction va loading/error yordamchilarini qo‘shish.** Tavsiya: past risk, backend va ma’lumot modeliga tegmaydi, mavjud ekranlarga bir xil qo‘llanadi.

## Bosqichlar

1. Mavjud sahifalar, loader va tugma javobini inventarizatsiya qilish; o‘zgaradigan HTML fayllarni oldindan backup qilish.
2. Yagona animatsiya, busy-button, status va qayta urinish tizimini qo‘shish; mobil ko‘rinishda asosiy CTA’ni aniqlashtirish.
3. Login, xabar, guruh, reja, shablon, statistika, DM, profil, kampaniya va admin ekranlarida mavjud joylashuv hamda matnlarni ko‘rib chiqish; biznes mantiqini o‘zgartirmaslik.
4. Fayl diffi va statik kod ko‘rigidan o‘tish. Brauzer emulyatori mavjud bo‘lmagani uchun real Android/Telegram vizual tekshiruv holatini alohida qayd etish.
