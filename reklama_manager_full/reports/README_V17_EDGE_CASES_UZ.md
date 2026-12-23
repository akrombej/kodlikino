# v17 Edge-case kataloglari

Har bir katalogda sarlavhadan tashqari aynan 200 ta holat bor. Jami 5 katalog = 1000 holat.

| CSV | Qamrov | Holatlar |
|---|---|---:|
| `DB_EXPORT_200_EDGE_CASES.csv` | SQLite snapshot, WAL, integrity, admin chat, katta fayl, uzilish, maxfiylik | 200 |
| `BROADCAST_200_EDGE_CASES.csv` | Matn/media, auditoriya, scheduling, FloodWait, cancel, retry, crash/resume, dublikat | 200 |
| `CAMPAIGN_PARALLEL_200_EDGE_CASES.csv` | Navbatsiz buyurtmalar, parallel slotlar, target completion, takroriy update | 200 |
| `START_GATE_200_EDGE_CASES.csv` | 72 soatsiz /start, eski prompt, Auto-obuna roziligi, real membership tekshiruvi | 200 |
| `AUTO_ADMIN_200_EDGE_CASES.csv` | Userbot sessiya, owner/admin rights, bot promotion, bot demotion, resume | 200 |

Har bir qator kutilmagan vaziyat, uni aniqlash usuli va kutiladigan yechimni ko‘rsatadi. Bu 1000 ta risk/sinov holatining katalogi; har bir qatorning alohida avtomatik test sifatida bajarilganini anglatmaydi. Avtomatik regression testlar `tests/` ichida, umumiy tekshiruv `scripts_validate.sh` ichida.


## v18 qo‘shimcha matritsa
`V18_AUTO_SUB_RETENTION_1000_EDGE_CASES.csv` — Auto-obuna ON/OFF, retention paytida qayta qo‘shilish, bo‘sh joyni to‘ldirish, Bot API membership gate, parallel reservation va UI xabarlari bo‘yicha 1000 ta kutilgan holat. Bu qoidalar matritsasi, avtomatik bajarilgan 1000 test emas.
