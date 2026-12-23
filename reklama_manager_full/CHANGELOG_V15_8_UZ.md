# Reklama Manager v15.8 — Telegram login transport fix

- Login sahifasi API URL'ini joriy sahifaning origin/base URI manzilidan aniq yasaydi; login so‘rovi same-origin, no-store va same-origin credentials bilan yuboriladi.
- Brauzer `Failed to fetch` kabi transport xatosini foydalanuvchiga server hosti va `/api/login/start` so‘rovi haqida tushunarli xabarga aylantiradi.
- Login API so‘rovi 45 soniyalik timeout bilan himoyalandi.
- `LoginManager.start()` ichida Telethon `connect()` endi cleanup `try` blokida, 20 soniyalik timeout bilan ishlaydi; `send_code_request()` uchun 35 soniya timeout belgilandi.
- Xatoda vaqtinchalik Telethon client yopiladi; server logiga ticketning faqat qisqa SHA-256 tegi, host/origin, telefonning oxirgi 2 raqami, davomiylik va xato turi yoziladi. Telefon to‘liq raqami, ticket, OTP va 2FA paroli loglanmaydi.
- HTTP transport/Telegram DC timeoutlari `503` bilan izohli qaytariladi.
- Login transport helperi va Android WebView'ga yaqin browser smoke regressiya testlari qo‘shildi.
