# Test hisoboti — Reklama Manager v14

## Natija

- `bash scripts_validate.sh`: muvaffaqiyatli.
- Python unit/integration tests: **81/81 PASS**.
- Python compileall: PASS.
- Inline JavaScript syntax (`node --check`): PASS.
- Web App navigation/API contract guards: PASS.
- Campaign backend/UI contract guards: PASS.
- MTProto DM source contract guards: PASS.
- DM 500 scenario catalog: 500 ta unikal, to‘liq maydonli qator: PASS.

## DM reliability testlari

- Private va group outbox enqueue/atomic claim/success.
- Private definite failure quota refund.
- Private cancellation quota refund, faqat bir marta.
- Unknown send quota refund qilinmasligi.
- 7 200 soniyalik private FloodWait to‘liq saqlanishi.
- 3 600 soniyalik group FloodWait to‘liq saqlanishi.
- Group event handler faqat queue yozishi; send alohida workerda bo‘lishi.
- Group success log va status tranzaksiyasi.
- Group disable queued itemni cancel qilib quota qaytarishi.
- Duplicate group/private update ikkinchi marta navbatga tushmasligi.
- Operator manual pause queued private itemni bekor qilishi.
- Failed private item per-chat quota hisobiga qo‘shilmasligi.
- Kunlik kvota foydalanuvchining timezone kun chegarasidan foydalanishi.
- Group listener detach.
- Worker va ikkala supervisor kutilmagan exceptiondan keyin qayta ishga tushishi.
- Private/group sending lease muddati tugaganda `unknown` qilish va quota’ni qaytarmaslik.

## Sinov chegaralari

Telethon transport testi fake client bilan bajarilgan; Telegram serveri yoki haqiqiy foydalanuvchi akkauntiga jonli DM yuborilmagan. `unknown` natijalarini avtomatik qayta yubormaslik siyosati dublikat xavfini kamaytiradi, lekin Telegram qabul qilgan-xabar va lokal tasdiq yo‘qolgan vaziyatda operator tekshiruvi talab qilinadi.

## Ishga tushirishdan oldingi real tekshiruv

1. Alohida test akkauntni ulash.
2. DM auto javobni yoqish.
3. O‘z test kontaktingdan bir oddiy xabar yuborish.
4. Javob aynan ulangan akkauntdan kelganini tekshirish.
5. Bitta kalit-so‘z, bitta ish jadvali va bitta default fallbackni tekshirish.
6. Guruh reply yoqilgan bo‘lsa, o‘z akkaunting xabariga reply qilish orqali tekshirish.
7. Dashboard’da `queued/sent/failed/unknown` holatlari mos kelishini ko‘rish.
