# Reklama Manager v15.3 — DM Logic & Design Fix

## DM javob mantiqi
- Yagona javob ustuvorligi: maxsus kalit-so‘z → yoqilgan 200 ta salomlashuv → ish jadvali → standart javob.
- Salomlashuv javobi ish jadvali yoqilganida ham faol; jadval endi uni bosib ketmaydi.
- `all` qoidasi standart javob bilan takroriy bo‘lgani uchun yangi qoida yaratishdan chiqarildi. Eski `all` qatorlari bazada o‘chirilmay, nofaol arxiv sifatida qoldiriladi; standart javob yagona umumiy fallback bo‘ladi.
- Birinchi xabarga javob rejimi standart: bir suhbatga bitta javob, ketma-ket xabarlarga qayta-qayta javob bermaydi. 24 soat xabar kelmasa suhbat qayta ochiladi.
- `Har bir yangi xabarga` rejimi alohida tanlov; kunlik/chat va tarif limitlari baribir amal qiladi.
- Noma’lum yuborish holati avtomatik qayta yuborilmaydi; dublikat xavfi saqlanadi.

## Dizayn
- DM sahifasi ixchamlashtirildi; jadval/salomlashuv, qo‘shimcha sozlama, guruh reply, diagnostika va tarix yopiladigan bo‘limlarga ajratildi.
- “Obunachi ko‘paytirish” profil orqali ochiladigan mustaqil sahifaga ko‘chirildi; reklama rejalaridan va DM oynasidan ajratildi.

## Xavfsizlik
- DB migratsiya additive; `.env`, `APP_MASTER_KEY`, ma’lumotlar bazasi, media va Telethon sessiyalari arxivga kiritilmaydi va o‘chirilmaydi.
- Chekka holat: salomlashuv matni bo‘sh bo‘lsa, jadval yoqilganida jadval javobi tanlanadi; jadval matni ham bo‘sh bo‘lsa, yagona Standart javob zaxira sifatida ishlaydi.
