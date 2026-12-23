# Reklama Manager v26.0.0

Telegram Bot API + FastAPI Web App + Telethon/MTProto userbot asosidagi reklama va avtomatlashtirish paneli. v26 video asosidagi oqimda asosiy navigatsiyani Home, Shablonlar, Statistika va Profilga jamlaydi; Xabarlar, Guruhlar va Rejalar Home tezkor bo‘limlari orqali ochiladi.

## Asosiy tushunchalar

- **Xabarlar** — reklama ichidagi tartibli 1-, 2-, 3-... xabarlar. Matn, knopkali xabar, rasm, video; Premium formatlash va asl Telegram postini Forward qilish.
- **Guruhlar** — Akkauntim, t.me havolasi yoki avval Start qilingan botdan tanlangan qabul qiluvchilar to‘plami.
- **Rejalar** — xabar va guruh to‘plamini interval bilan bog‘laydigan yuborish jarayoni. Yaratilgandan keyin alohida boshlanadi.
- **Shablonlar** — butun reklama konfiguratsiyasining snapshot’i: xabarlar/media/knopkalar/forward manbasi/guruhlar/interval. `Hozir shu` uni to‘xtatilgan reja qilib qo‘llaydi, yuborishni o‘zi boshlamaydi. Standart limit: Free 1, Premium 3.
- **AI** — reklama matnini 3 variantda qayta yozadi. Tashqi provider API kaliti talab qilinadi.
- **Missiyalar** — avvalgi missiya va auto-missiya modulidir; Premium holatida Home’da ko‘rinadi.

## O‘rnatish

```bash
cp .env.example .env
nano .env
python -c "import secrets; print(secrets.token_hex(32))"
python -m pip install -r requirements.txt
bash start.sh
```

`APP_MASTER_KEY` uchun 64 hex belgili qiymatni bir marta yarating va doim saqlang. Uni almashtirish oldingi Telegram sessiyalarini ochishni buzadi. `start.sh` Cloudflare Quick Tunnel yaratadi, port tanlaydi, `.env` ichidagi `APP_URL`/`PORT` ni yangilaydi va FastAPI hamda botni ishga tushiradi.

## AI sozlash (ixtiyoriy)

```dotenv
AI_API_KEY=provider_api_key
AI_BASE_URL=https://api.openai.com/v1
AI_MODEL=gpt-4o-mini
```

Kalit bo‘lmasa AI tugmasi aniq sozlash xatosini ko‘rsatadi; soxta AI javobi qaytarmaydi.

## Tekshirish

```bash
bash scripts_validate.sh
RUN_BROWSER_SMOKE=1 python -m unittest tests.test_frontend_runtime -v
RUN_BROWSER_SMOKE=1 python -m unittest tests.test_login_qr_browser -v
```

## Hujjatlar

- `CHANGELOG_V26_UZ.md` — v26 funksiyalari va cheklovlari.
- `YANGILASH_V26_UZ.md` — o‘rnatish va yangilash tartibi.
- `TEST_REPORT_V26_UZ.md` — testlar va jonli integratsiya chegaralari.
- `USER_GUIDE_V22_UZ.docx` va `Reklama_Manager_v22_Qollanma_UZ.pdf` — v22 uchun oldingi qo‘llanma; v26 interfeysida ayrim nomlar va oqimlar yangilangan.

## Maxfiy ma’lumotlar

Haqiqiy `.env`, `data/`, SQLite baza va Telethon sessiyalari ZIP’ga kiritilmaydi. Ularni zaxiralang. `APP_MASTER_KEY`, bot tokeni, Telegram login kodi, 2FA parol va PIN’ni hech kimga yubormang.

## Integratsiya eslatmalari

- AI uchun haqiqiy provider kaliti kerak.
- Forward asl manba xabar ID’si va ulangan akkauntning manbaga kirish huquqini talab qiladi.
- Click/Payme/Paynet/Oson/Xazna merchant API integratsiyalari oldingi v24 manbasida yo‘q; ular uydirma qilinmagan. Mavjud Stars, kredit/balans va promo/admin oqimlari saqlanadi.
- BotFather orqali yangi bot yaratish Telegram’ning BotFather chatida amalga oshiriladi; loyiha boshqa botni avtomatik yaratishini da’vo qilmaydi.
