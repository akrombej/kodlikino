# V15 o‘zgarishlari

- Javob tanlash ustuvorligi yangilandi: custom keyword → ish jadvali → 200 greeting → catch-all → default fallback.
- Jadval yoqilganida u oddiy xabarlarga ham, salomlashuvlarga ham tatbiq qilinadi; greeting uni chetlab o‘tmaydi.
- 200 ta salomlashuv uchun alohida `personal_greeting_reply` matni va UI tahrirlash tugmasi qo‘shildi.
- Kalit-so‘z mos kelmaganda ham xabar standart/jadval javobiga tushishi uchun real MTProto outbox regressiya testi qo‘shildi.
- Media/caption’siz kiruvchi private xabar standart javob yo‘liga tushishi tekshirildi.
- DM sinov oynasidagi noto‘g‘ri “Javob yuborilmaydi” matni olib tashlandi. `rule_matched` va `will_reply` alohida ko‘rsatiladi.
- UI jadval o‘chiq bo‘lganda standart javob barcha mos kelmagan xabarlarga yuborilishini ochiq ko‘rsatadi.
- Eski bazalarga `personal_greeting_reply` ustuni xavfsiz qo‘shiladi.
