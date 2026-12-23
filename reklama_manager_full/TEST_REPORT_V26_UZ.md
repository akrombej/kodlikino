# Reklama Manager v26.0.0 — test hisoboti

## Avtomatik tekshiruv

`bash scripts_validate.sh` orqali quyidagilar tekshiriladi:

- Python unit va regressiya testlari.
- SQLite migratsiyalari va yangi ad-template jadvallari.
- Xabarlarning tartibi, knopka metama’lumoti, parse mode va forward manba ID’lari.
- To‘liq reklama shablonining xabar/guruh/interval snapshot’i.
- `Hozir shu` ning faqat reja yaratishi va auto-start qilmasligi.
- Template materiallari qayta qo‘llanishi va media reference cleanup.
- AI provider sozlanmagan holatda soxta natija bermasligi.
- Guruh manbalari, bo‘sh guruh draft’i va Home tezkor bo‘limlari.
- Worker’ning asl Telegram postini `forward_messages` orqali uzatishi.
- Eski DM, kampaniya, Premium, Missiya, Auto Clock, Auto-obuna, QR-login va Admin regressiya shartlari.
- Frontend JavaScript sintaksisi va launcher kontrakti.

## v26 ishchi nusxa natijalari

- Python regressiya to‘plami: 218 ta sinovdan muvaffaqiyatli o‘tgan (7 ta muhitga bog‘liq ixtiyoriy brauzer/QR sinovi umumiy rejimda skip qilinadi; ular alohida ishga tushirildi).
- Frontend Chromium sinovlari: `tests.test_frontend_runtime` — 3/3 o‘tdi.
- QR/login Chromium sinovlari: `tests.test_login_qr_browser` — 4/4 o‘tdi.
- Python compile: `app/main.py`, `app/bot.py`, `app/db.py`, `app/worker.py` va v26 testlari tekshirildi.
- Arxiv ZIP yaxlitligi va arxivdan chiqarilgan nusxa validatori release jarayonida alohida tekshiriladi.

## Qo‘shimcha regressiya himoyalari

- Shablon bilan saqlangan media, xabarlar to‘plami tahrirlangan yoki o‘chirilganidan keyin ham reference mavjud bo‘lsa saqlanadi.
- Reja o‘chirilgandan keyin shablon materiallashtirilgan, boshqa rejaga ulanmagan to‘plamlarni qayta ishlatadi; bu keraksiz limit sarfini to‘xtatadi.
- Bot chatiga xabar yig‘ish ko‘rsatmasi yuborilmasa, avvalgi yig‘ish holatlari tiklanadi.

## Jonli integratsiya chegaralari

Ushbu muhitda haqiqiy Telegram akkaunti, bot tokeni, ulangan userbot sessiyasi yoki AI provider API kaliti bilan tashqi xabar yuborish bajarilmagan. Shuning uchun testlar Telegram serveridagi haqiqiy reklama delivery, haqiqiy Forward ruxsati yoki providerning billing/latency holatini kafolatlamaydi. Bular Termux’da foydalanuvchining `.env` sozlamalari bilan jonli sinovdan o‘tkazilishi kerak.
