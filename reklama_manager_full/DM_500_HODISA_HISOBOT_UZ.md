# DM yuborish — 500 ta ehtimoliy hodisa hisoboti

To‘liq jadval: `reports/DM_500_SENARIY.csv`.

- 25 ta hodisa oilasi, har birida 20 ta vaziyat.
- Jami 500 noyob ID va 500 noyob event tavsifi.
- Har bir satrda old shart, qaror, kutiladigan DB holati, tiklash yo‘li, xavf va mas’ul kod sohasi bor.

## Toifalar

1. Akkaunt va sessiya.
2. Kiruvchi xabar turi.
3. Chat va jo‘natuvchini filtrlash.
4. Kalit-so‘z qoidalari va ustuvorlik.
5. 200 ta salomlashuv kalit-so‘zi.
6. Ish jadvali va vaqt mintaqasi.
7. Standart/fallback javob.
8. Kunlik kvota va tarif.
9. Takroriy event va idempotentlik.
10. Operator va suhbat boshqaruvi.
11. Outbox va navbat holatlari.
12. FloodWait, SlowMode va Telegram limitlari.
13. Tarmoq va natijasi noaniq send.
14. Telegram ruxsat va chat cheklovlari.
15. Matn va format xavfsizligi.
16. Javobni asl xabarga reply qilish.
17. Guruh reply filtrlari.
18. Guruh reply durable navbati.
19. Tarif va ruxsatlar.
20. Bir nechta akkaunt va client lifecycle.
21. SQLite va saqlash qatlamidagi holatlar.
22. Server restart, deploy va shutdown.
23. Web App sozlamalari va UI holati.
24. Bildirishnoma, diagnostika va maxfiylik.
25. Rate safety, suhbat roziligi va spamdan himoya.

## Ehtimollik bahosi

`Yuqori / O‘rta / Past` — sifatli rejalash bahosi. Bu ishlab chiqarish statistikasi yoki foydalanuvchilar logidan olingan foiz emas. Ishga tushirilgandan keyin telemetriya asosida qayta baholash kerak.

## Qamrov va cheklov

500 ta hodisa ssenariysi 500 ta kod yo‘li yoki 500 ta real Telegram yuborish testi degani emas. Har bir muhim mexanizm alohida unit/integration testlar bilan qoplanadi. Telegramning haqiqiy API cheklovlari va hisob holatlari jonli test akkauntida sinovdan o‘tkaziladi.
