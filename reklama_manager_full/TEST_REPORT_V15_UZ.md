# V15 test hisoboti

## Natija
- Python testlar: 85/85 PASS.
- Inline JavaScript sintaksisi: PASS.
- Web App strukturasi va navigatsiyasi: PASS.
- Dinamik modal click regression guard: PASS.
- MTProto userbot DM va outbox: PASS (fake Telethon client bilan offline test).
- Ish jadvali/timezone/hafta kunlari/tungi smena: PASS.
- 200 ta greeting va alohida greeting reply: PASS.
- Kalit so‘zga mos kelmagan private DM standart javobga tushishi: PASS.
- Media-only/caption’siz DM standart javobga tushishi: PASS.
- Test UI `rule_matched` va `will_reply` ni alohida ko‘rsatishi: PASS.
- SQLite additive migration: PASS.
- Browser smoke test: PASS (mock Telegram/Web API).

## Sinov chegarasi
Haqiqiy Telegram akkauntidan jonli xabar yuborish bu build muhitida bajarilmadi. Fake Telethon client va browser mock’lari real Telegram serveridagi yetkazib berish kafolati emas. Ishga tushirgandan keyin alohida ikkinchi akkaunt bilan live sinov qilish kerak.
