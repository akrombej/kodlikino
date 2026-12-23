# Reklama Manager v26.0.0 — video oqimiga mos qayta tuzilma

## Asosiy tushunchalar

- **Xabarlar** — bitta reklama ichida ketma-ket yuboriladigan alohida 1-, 2-, 3-... xabarlar. Har bir xabar Matn, Knopkali, Rasm yoki Video bo‘lishi mumkin; Premium rejimida Telegram formatini saqlab Botda yozish va asl postni Forward qilish ham mavjud.
- **Guruhlar** — reklama oluvchilar to‘plami. Manbalar: ulangan akkaunt dialoglari, Telegram `t.me` havolasi yoki avval Start bosilgan bot. Bitta guruh turli to‘plamlarda bo‘lishi mumkin, bir to‘plam ichida takrorlanmaydi. Bo‘sh to‘plam draft sifatida saqlanishi mumkin.
- **Rejalar** — xabarlar to‘plami, guruhlar to‘plami va intervalni birlashtiradigan haqiqiy yuborish jarayoni. Yaratilganda avtomatik boshlanmaydi; ishga tushirish alohida tasdiqlanadi.
- **Shablonlar** — butun reklama sozlamasining mustaqil snapshot nusxasi: tartiblangan xabarlar, matn, tugma va URL, media fayllar, forward manbasi, guruhlar, interval va qo‘shimcha parametrlar. `Hozir shu` snapshotni reja ko‘rinishida qo‘llaydi, lekin yuborishni boshlamaydi.
- **AI** — reklama matnini fakt va havolalarni to‘qimasdan 3 xil variantda qayta yozadi. Provider sozlanmagan bo‘lsa, UI xabar ko‘rsatadi; soxta javob bermaydi.
- **Missiyalar / Pul ishlash** — mavjud missiya va auto-missiya modulidir; Premium foydalanuvchi uchun Home tezkor amallarida ko‘rinadi.

## v26 o‘zgarishlari

1. Videodagi asosiy to‘rt navigatsiya: Home, Shablonlar, Statistika, Profil. Xabarlar, Guruhlar va Rejalar Home tezkor bo‘limlari va ichki sahifalari orqali ochiladi. DM, Missiyalar, Premium, admin, majburiy obuna, Auto Clock, Auto-obuna, login/QR, bildirishnomalar va kampaniyalar saqlanadi.
2. Xabar muharriri: Matn, Knopkali, Rasm, Video; matn uzunligi ko‘rsatkichi; tugma nomi va HTTPS URL; tahrirlash/o‘chirish; Premium HTML format; bot chatiga formatni saqlab yozish; Forward rejimi.
3. AI rewrite endpointi OpenAI-compatible `chat/completions` provideriga ulanadi va 3 ta variant talab qiladi.
4. Guruh tanlash: Akkauntim, Link, Bot manbalari; qidiruv va guruh/kanal/bot filtrlari; havolani serverda tekshirish; yopiq guruh faqat akkaunt allaqachon a’zo bo‘lsa; botga avtomatik `/start` yuborilmaydi.
5. Shablonlar alohida `ad_templates`, `ad_template_items`, `ad_template_groups` jadvallarida to‘liq snapshot sifatida saqlanadi. Free limit 1, Premium limit 3 (admin sozlamalari bilan boshqariladi).
6. Shablon qo‘llanganda alohida, to‘xtatilgan reja materiallashtiriladi; avtomatik jo‘natish boshlanmaydi. Reja o‘chirib yuborilgan bo‘lsa, shablonning avval materiallashtirilgan, boshqa rejaga ulanmagan to‘plamlari qayta ishlatiladi.
7. Shablon media fayllari asl xabarlar to‘plamidan mustaqil saqlanadi. Fayl faqat `text_items` va `ad_template_items` jadvallarida boshqa reference qolmaganda o‘chiriladi.
8. Botga xabar qo‘shish paytida botga xabar yuborilmasa, oldin vaqtincha pauza qilingan boshqa xabar yig‘ish holatlari tiklanadi.
9. Forward worker `forward_messages` ishlatadi; oddiy nusxa ko‘chirish emas. Source message ID mavjud bo‘lmasa, noto‘g‘ri “forward” saqlanmaydi.
10. Guruhlar to‘plami 0 guruh bilan draft sifatida yaratilishi mumkin. Rejani ishga tushirishda worker baribir kamida bitta haqiqiy guruh talab qiladi.

## Sozlash

AI funksiyasi uchun `.env`:

```dotenv
AI_API_KEY=provider_api_key
AI_BASE_URL=https://api.openai.com/v1
AI_MODEL=gpt-4o-mini
```

Bu parametrlar ixtiyoriy. `AI_API_KEY` bo‘sh bo‘lsa, qolgan bot funksiyalari ishlashda davom etadi, AI rewrite esa 503 bilan aniq konfiguratsiya xatosini qaytaradi.

## Muhim cheklovlar

- AI uchun haqiqiy tashqi provider kaliti kerak; test muhitida provider bilan haqiqiy xarajatli chaqiruv bajarilmaydi.
- Forward faqat Telegram foydalanuvchi akkauntiga manba postni o‘qish va forward qilish imkoniyati bo‘lsa ishlaydi. Himoyalangan kontent yoki yashirilgan manba ID’si qo‘llab-quvvatlanmaydi.
- `Click`, `Payme`, `Paynet`, `Oson`, `Xazna` merchant integratsiyalari v24 manbasida mavjud emas edi; v26 ularni uydirma qilib ko‘rsatmaydi. Mavjud Stars/balans/promo/admin to‘lov oqimlari saqlanadi.
- BotFather orqali boshqa bot yaratish Telegram’ning BotFather chatida bajariladi; bu loyiha o‘rniga bot yaratib bera olmaydi va v26 token yig‘ish yoki avtomatik BotFather boshqaruvini da’vo qilmaydi.
