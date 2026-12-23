# Reklama Manager v15.2 — o‘rnatish yo‘li tuzatildi

- v15.1 dagi to‘liq funksional kod saqlandi: login/OTP/2FA, guruhlar to‘plamlari, xabarlar to‘plamlari, reklama rejalari, Premium/promo/admin, obuna darvozasi, bildirishnomalar va MTProto DM userbot.
- ZIP endi `reklama_manager_full/` tashqi papkasi bilan yig‘ildi. Shu sababli `-d /storage/emulated/0/yanami` manziliga ochilganda kod aynan `/storage/emulated/0/yanami/reklama_manager_full/` ichiga tushadi.
- Ilova versiyasi `15.2.0`, DM sahifasidagi ko‘rinadigan build belgisi `V15.2 · USERBOT`.
- `.env`, SQLite baza, `data/`, media, Telethon sessiyalari va `APP_MASTER_KEY` arxivga kiritilmagan va almashtirilmaydi.
- Offline tekshiruv: Python testlari va loyiha validatori bajariladi. Haqiqiy Telegram akkaunt bilan live sinov alohida talab qilinadi.
