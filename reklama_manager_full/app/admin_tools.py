from __future__ import annotations
import asyncio, json, os, shutil, sqlite3, tempfile, time, uuid, logging, zipfile
from pathlib import Path
from typing import Any
from . import db

log = logging.getLogger('reklama_manager.admin_tools')
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv('DATA_DIR', str(ROOT / 'data')))
MEDIA_DIR = Path(os.getenv('MEDIA_DIR', str(ROOT / 'data' / 'media')))
TEMPLATE_MEDIA_DIR = DATA / 'template_media'
ASSETS = DATA / 'broadcast_assets'
BACKUPS = DATA / 'backups'
for _path in (MEDIA_DIR, TEMPLATE_MEDIA_DIR, ASSETS, BACKUPS):
    _path.mkdir(parents=True, exist_ok=True)
MAX_ASSET = 49 * 1024 * 1024
ALLOWED = {'photo': {'.jpg','.jpeg','.png'}, 'video': {'.mp4'}, 'animation': {'.gif','.mp4'}, 'audio': {'.mp3','.m4a'}, 'voice': {'.ogg','.oga'}, 'document': None}


def init_admin_tools() -> None:
    for _path in (MEDIA_DIR, TEMPLATE_MEDIA_DIR, ASSETS, BACKUPS):
        _path.mkdir(parents=True, exist_ok=True)
    db.execute('''CREATE TABLE IF NOT EXISTS admin_broadcasts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, created_by INTEGER NOT NULL,
      audience TEXT NOT NULL, content_type TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
      asset_path TEXT, asset_name TEXT, status TEXT NOT NULL DEFAULT 'scheduled',
      scheduled_at INTEGER NOT NULL DEFAULT 0, started_at INTEGER NOT NULL DEFAULT 0,
      finished_at INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0,
      sent INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,
      skipped INTEGER NOT NULL DEFAULT 0, last_error TEXT, created_at INTEGER NOT NULL,
      updated_at INTEGER NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS admin_broadcast_recipients(
      broadcast_id INTEGER NOT NULL REFERENCES admin_broadcasts(id) ON DELETE CASCADE,
      telegram_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
      attempts INTEGER NOT NULL DEFAULT 0, error TEXT, sent_at INTEGER NOT NULL DEFAULT 0, lease_until INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(broadcast_id,telegram_id))''')
    columns = {str(r['name']) for r in db.all_rows('PRAGMA table_info(admin_broadcast_recipients)')}
    if 'lease_until' not in columns:
        db.execute('ALTER TABLE admin_broadcast_recipients ADD COLUMN lease_until INTEGER NOT NULL DEFAULT 0')
    db.execute("CREATE INDEX IF NOT EXISTS idx_admin_broadcast_due ON admin_broadcasts(status,scheduled_at,id)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_admin_broadcast_recipient ON admin_broadcast_recipients(broadcast_id,status,telegram_id)")
    # A crash after Telegram accepted a send but before the DB commit is ambiguous. Never replay it automatically.
    now = int(time.time())
    db.execute("UPDATE admin_broadcast_recipients SET status='unknown',error='Server uzilishi vaqtida Telegram qabul qilgan-qilmagani aniqlanmadi; takroriy yuborish oldini olish uchun qayta yuborilmadi.',lease_until=0 WHERE status='sending' AND lease_until<=?", (now,))
    db.execute("UPDATE admin_broadcasts SET failed=(SELECT COUNT(*) FROM admin_broadcast_recipients r WHERE r.broadcast_id=admin_broadcasts.id AND r.status IN ('failed','unknown'))")
    referenced = {str(r['asset_path']) for r in db.all_rows("SELECT asset_path FROM admin_broadcasts WHERE asset_path IS NOT NULL AND status IN ('scheduled','queued','sending')")}
    for asset in ASSETS.iterdir():
        try:
            if asset.is_file() and str(asset.resolve()) not in referenced and time.time() - asset.stat().st_mtime > 86400:
                asset.unlink(missing_ok=True)
        except Exception:
            log.debug('orphan broadcast asset cleanup failed', exc_info=True)


def make_database_snapshot() -> Path:
    """Use SQLite online backup API so WAL pages are included consistently."""
    source = Path(db.DB_PATH).resolve()
    if not source.exists():
        raise FileNotFoundError('Ma’lumotlar bazasi hali yaratilmagan.')
    name = f'reklama_manager_backup_{time.strftime("%Y%m%d_%H%M%S", time.gmtime())}_{uuid.uuid4().hex[:6]}.sqlite3'
    target = BACKUPS / name
    src = sqlite3.connect(str(source), timeout=30)
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst, pages=256, sleep=0.05)
        dst.execute('PRAGMA integrity_check')
        result = dst.execute('PRAGMA integrity_check').fetchone()
        if not result or result[0] != 'ok':
            raise RuntimeError('Eksport nusxasi integrity_check tekshiruvidan o‘tmadi.')
        dst.commit()
    except Exception:
        try: target.unlink(missing_ok=True)
        except Exception: pass
        raise
    finally:
        dst.close(); src.close()
    return target


def _iter_memory_sources() -> list[tuple[str, Path]]:
    sources = [
        ('broadcast_assets', ASSETS),
        ('media', MEDIA_DIR),
        ('template_media', TEMPLATE_MEDIA_DIR),
        ('backups', BACKUPS),
    ]
    seen: set[str] = set()
    result: list[tuple[str, Path]] = []
    for label, source in sources:
        resolved = str(source.resolve()) if source.exists() else str(source)
        if resolved in seen:
            continue
        seen.add(resolved)
        result.append((label, source))
    return result


def build_memory_export_bundle() -> tuple[Path, Path, Path]:
    """Create a zipped memory bundle that includes the database snapshot and managed data folders."""
    snapshot = make_database_snapshot()
    staging_dir = Path(tempfile.mkdtemp(prefix='reklama_manager_memory_'))
    bundle_root = staging_dir / f'reklama_manager_xotira_{time.strftime("%Y%m%d_%H%M%S", time.gmtime())}_{uuid.uuid4().hex[:6]}'
    bundle_root.mkdir(parents=True, exist_ok=True)
    try:
        db_dir = bundle_root / 'database'
        db_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(snapshot, db_dir / 'reklama_manager.sqlite3')

        included: list[str] = []
        managed_root = bundle_root / 'managed_data'
        for label, source in _iter_memory_sources():
            if not source.exists():
                continue
            dest = managed_root / label
            shutil.copytree(source, dest, dirs_exist_ok=True)
            included.append(label)

        manifest = {
            'created_at': int(time.time()),
            'source_database': str(Path(db.DB_PATH).resolve()),
            'snapshot_file': 'database/reklama_manager.sqlite3',
            'included_folders': included,
        }
        (bundle_root / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

        archive = staging_dir / f'{bundle_root.name}.zip'
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for path in bundle_root.rglob('*'):
                if path.is_file():
                    zf.write(path, arcname=path.relative_to(staging_dir))
        return archive, snapshot, staging_dir
    except Exception:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise

def save_asset(filename: str, source_path: Path, content_type: str) -> Path:
    ext = Path(filename or '').suffix.lower()
    if content_type not in ALLOWED:
        raise ValueError('Broadcast media turi qo‘llab-quvvatlanmaydi.')
    allowed_ext = ALLOWED[content_type]
    if allowed_ext is not None and ext not in allowed_ext:
        raise ValueError(f'{content_type} uchun fayl kengaytmasi mos emas.')
    size = source_path.stat().st_size
    if size <= 0 or size > MAX_ASSET:
        raise ValueError('Fayl bo‘sh yoki Telegram uchun ruxsat etilgan 49 MB chegaradan katta.')
    if content_type == 'photo' and size > 10 * 1024 * 1024:
        raise ValueError('Telegram rasm xabari uchun fayl 10 MB dan kichik bo‘lishi kerak; kattaroq faylni hujjat sifatida yuboring.')
    dest = ASSETS / f'{uuid.uuid4().hex}{ext or ".bin"}'
    shutil.copyfile(source_path, dest)
    return dest


def _audience_ids(audience: str) -> list[int]:
    now = int(time.time())
    if audience == 'all':
        rows = db.all_rows('SELECT telegram_id FROM users ORDER BY telegram_id')
    elif audience == 'premium':
        rows = db.all_rows('SELECT telegram_id FROM users WHERE premium_until>? ORDER BY telegram_id', (now,))
    elif audience == 'free':
        rows = db.all_rows('SELECT telegram_id FROM users WHERE premium_until<=? ORDER BY telegram_id', (now,))
    elif audience == 'connected':
        rows = db.all_rows('SELECT u.telegram_id FROM users u JOIN accounts a ON a.telegram_id=u.telegram_id ORDER BY u.telegram_id')
    elif audience == 'unconnected':
        rows = db.all_rows('SELECT u.telegram_id FROM users u LEFT JOIN accounts a ON a.telegram_id=u.telegram_id WHERE a.telegram_id IS NULL ORDER BY u.telegram_id')
    else:
        raise ValueError('Auditoriya turi noto‘g‘ri.')
    return [int(r['telegram_id']) for r in rows]


def audience_count(audience: str) -> int:
    return len(_audience_ids(audience))


def create_broadcast(*, admin_id: int, audience: str, content_type: str, body: str,
                     asset_path: str | None = None, asset_name: str | None = None,
                     scheduled_at: int = 0) -> dict[str, Any]:
    if audience not in {'all','premium','free','connected','unconnected'}:
        raise ValueError('Auditoriya noto‘g‘ri.')
    if content_type not in {'text', *ALLOWED.keys()}:
        raise ValueError('Xabar turi noto‘g‘ri.')
    body = str(body or '').strip()
    if content_type == 'text' and not body:
        raise ValueError('Matnli xabar bo‘sh bo‘lmasligi kerak.')
    if content_type != 'text' and not asset_path:
        raise ValueError('Media fayl tanlanmagan.')
    if len(body) > (4096 if content_type == 'text' else 1024):
        raise ValueError('Matn 4096 belgidan, media caption esa 1024 belgidan oshmasligi kerak.')
    if asset_path and not Path(asset_path).resolve().is_relative_to(ASSETS.resolve()):
        raise ValueError('Media fayl manzili ruxsat etilmagan.')
    ids = _audience_ids(audience)
    if not ids:
        raise ValueError('Tanlangan auditoriyada foydalanuvchi topilmadi.')
    now = int(time.time())
    status = 'queued' if scheduled_at <= now else 'scheduled'
    bid = db.execute('INSERT INTO admin_broadcasts(created_by,audience,content_type,body,asset_path,asset_name,status,scheduled_at,total,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
       (admin_id,audience,content_type,body,asset_path,asset_name,status,max(0,int(scheduled_at)),len(ids),now,now))
    db.executemany('INSERT OR IGNORE INTO admin_broadcast_recipients(broadcast_id,telegram_id,status) VALUES(?,?,\'pending\')', [(bid,x) for x in ids])
    return get_broadcast(bid)


def claim_broadcast_recipient(broadcast_id: int, telegram_id: int, now: int | None = None) -> bool:
    """Atomic single-recipient claim prevents duplicate sends across worker processes."""
    now = int(now or time.time())
    changed = db.execute_changes(
        "UPDATE admin_broadcast_recipients SET status='sending',attempts=attempts+1,error=NULL,lease_until=? "
        "WHERE broadcast_id=? AND telegram_id=? AND status='pending'",
        (now + 3600, int(broadcast_id), int(telegram_id)),
    )
    return bool(changed)


def get_broadcast(broadcast_id: int) -> dict[str, Any] | None:
    row = db.one('SELECT * FROM admin_broadcasts WHERE id=?', (int(broadcast_id),))
    if not row: return None
    return row


def retry_failed_recipients(broadcast_id: int) -> int:
    job = get_broadcast(broadcast_id)
    if not job:
        raise ValueError('Broadcast topilmadi.')
    if job['status'] in {'sending','scheduled','queued'}:
        raise ValueError('Avval joriy broadcast yakunlansin yoki bekor qilinsin.')
    if job.get('asset_path') and not Path(job['asset_path']).exists():
        raise ValueError('Media fayl saqlash muddati tugagan. Shu xabarni yangi broadcast sifatida qayta yuklang.')
    changed = db.execute_changes(
        "UPDATE admin_broadcast_recipients SET status='pending',attempts=0,error=NULL,lease_until=0 WHERE broadcast_id=? AND status='failed'",
        (int(broadcast_id),),
    )
    if changed:
        db.execute("UPDATE admin_broadcasts SET status='queued',failed=0,finished_at=0,last_error=NULL,updated_at=? WHERE id=?", (int(time.time()),int(broadcast_id)))
    return int(changed)


def list_broadcasts(limit: int = 30) -> list[dict[str, Any]]:
    return db.all_rows('SELECT id,audience,content_type,status,scheduled_at,total,sent,failed,skipped,created_at,finished_at,last_error FROM admin_broadcasts ORDER BY id DESC LIMIT ?', (max(1,min(100,int(limit))),))

async def _send_one(bot, row: dict[str, Any], uid: int):
    from aiogram.types import FSInputFile
    kind = row['content_type']; body = row['body'] or ''
    if kind == 'text':
        return await bot.send_message(uid, body, disable_web_page_preview=False)
    path = Path(row['asset_path'])
    if not path.exists(): raise FileNotFoundError('Broadcast media fayli topilmadi.')
    media = FSInputFile(path, filename=row.get('asset_name') or path.name)
    caption = body[:1024] if body else None
    if kind == 'photo': return await bot.send_photo(uid, media, caption=caption)
    if kind == 'video': return await bot.send_video(uid, media, caption=caption, supports_streaming=True)
    if kind == 'animation': return await bot.send_animation(uid, media, caption=caption)
    if kind == 'audio': return await bot.send_audio(uid, media, caption=caption)
    if kind == 'voice': return await bot.send_voice(uid, media, caption=caption)
    return await bot.send_document(uid, media, caption=caption)

async def broadcast_worker(bot, stop_event: asyncio.Event):
    from aiogram.exceptions import TelegramRetryAfter, TelegramForbiddenError, TelegramBadRequest
    while not stop_event.is_set():
        now = int(time.time())
        expired = db.all_rows("SELECT DISTINCT broadcast_id FROM admin_broadcast_recipients WHERE status='sending' AND lease_until<=?", (now,))
        db.execute("UPDATE admin_broadcast_recipients SET status='unknown',error='Yuborish lease muddati tugadi; dublikat oldini olish uchun qayta yuborilmadi.',lease_until=0 WHERE status='sending' AND lease_until<=?", (now,))
        for item in expired:
            db.execute("UPDATE admin_broadcasts SET failed=(SELECT COUNT(*) FROM admin_broadcast_recipients WHERE broadcast_id=? AND status IN ('failed','unknown')) WHERE id=?", (int(item['broadcast_id']),int(item['broadcast_id'])))
        jobs = db.all_rows("SELECT * FROM admin_broadcasts WHERE status IN ('queued','sending','scheduled') AND scheduled_at<=? ORDER BY id LIMIT 2", (now,))
        if not jobs:
            try: await asyncio.wait_for(stop_event.wait(), timeout=2)
            except asyncio.TimeoutError: pass
            continue
        for job in jobs:
            bid = int(job['id'])
            db.execute("UPDATE admin_broadcasts SET status='sending',started_at=CASE WHEN started_at=0 THEN ? ELSE started_at END,updated_at=? WHERE id=? AND status IN ('queued','sending','scheduled')", (now,now,bid))
            batch = db.all_rows("SELECT telegram_id FROM admin_broadcast_recipients WHERE broadcast_id=? AND status='pending' ORDER BY telegram_id LIMIT 20", (bid,))
            if not batch:
                inflight = db.one("SELECT COUNT(*) AS n FROM admin_broadcast_recipients WHERE broadcast_id=? AND status='sending'", (bid,)) or {'n':0}
                pending = db.one("SELECT COUNT(*) AS n FROM admin_broadcast_recipients WHERE broadcast_id=? AND status='pending'", (bid,)) or {'n':0}
                if int(inflight['n']) > 0:
                    await asyncio.sleep(0.2)
                    continue
                if int(pending['n']) > 0:
                    await asyncio.sleep(0.2)
                    continue
                db.execute("UPDATE admin_broadcasts SET status='completed',finished_at=?,updated_at=? WHERE id=?", (int(time.time()),int(time.time()),bid))
                continue
            for rec in batch:
                if stop_event.is_set(): return
                current = db.one('SELECT status FROM admin_broadcasts WHERE id=?', (bid,))
                if not current or current['status'] == 'cancelled': break
                uid = int(rec['telegram_id'])
                if not claim_broadcast_recipient(bid, uid):
                    continue
                try:
                    await _send_one(bot, job, uid)
                    db.execute("UPDATE admin_broadcast_recipients SET status='sent',sent_at=?,error=NULL,lease_until=0 WHERE broadcast_id=? AND telegram_id=?", (int(time.time()),bid,uid))
                    db.execute("UPDATE admin_broadcasts SET sent=sent+1,updated_at=? WHERE id=?", (int(time.time()),bid))
                except TelegramRetryAfter as exc:
                    prior = db.one('SELECT attempts FROM admin_broadcast_recipients WHERE broadcast_id=? AND telegram_id=?',(bid,uid)) or {'attempts':0}
                    attempts = int(prior['attempts'])
                    db.execute("UPDATE admin_broadcast_recipients SET attempts=?,error=?,lease_until=? WHERE broadcast_id=? AND telegram_id=?", (attempts,f'FloodWait: {exc.retry_after}s',int(time.time())+max(3600,int(exc.retry_after)+60),bid,uid))
                    db.execute("UPDATE admin_broadcasts SET last_error=?,updated_at=? WHERE id=?", (f'FloodWait: {exc.retry_after}s',int(time.time()),bid))
                    await asyncio.sleep(max(1,int(exc.retry_after)))
                    if attempts >= 5:
                        db.execute("UPDATE admin_broadcast_recipients SET status='failed',lease_until=0 WHERE broadcast_id=? AND telegram_id=?", (bid,uid))
                        db.execute("UPDATE admin_broadcasts SET failed=failed+1 WHERE id=?", (bid,))
                    else:
                        db.execute("UPDATE admin_broadcast_recipients SET status='pending',lease_until=0 WHERE broadcast_id=? AND telegram_id=?", (bid,uid))
                    continue
                except TelegramForbiddenError as exc:
                    db.execute("UPDATE admin_broadcast_recipients SET status='skipped',error=?,lease_until=0 WHERE broadcast_id=? AND telegram_id=?", ('Bot bloklangan yoki chatga yozish mumkin emas.',bid,uid))
                    db.execute("UPDATE admin_broadcasts SET skipped=skipped+1,updated_at=? WHERE id=?", (int(time.time()),bid))
                except TelegramBadRequest as exc:
                    db.execute("UPDATE admin_broadcast_recipients SET status='failed',error=?,lease_until=0 WHERE broadcast_id=? AND telegram_id=?", (str(exc)[:300],bid,uid))
                    db.execute("UPDATE admin_broadcasts SET failed=failed+1,last_error=?,updated_at=? WHERE id=?", (str(exc)[:300],int(time.time()),bid))
                except Exception as exc:
                    # Retry transient errors up to 3 attempts; terminal failures are recorded.
                    prior = db.one('SELECT attempts FROM admin_broadcast_recipients WHERE broadcast_id=? AND telegram_id=?',(bid,uid)) or {'attempts':0}
                    attempts = int(prior['attempts'])
                    status = 'pending' if attempts < 3 else 'failed'
                    db.execute("UPDATE admin_broadcast_recipients SET status=?,attempts=?,error=?,lease_until=0 WHERE broadcast_id=? AND telegram_id=?", (status,attempts,type(exc).__name__,bid,uid))
                    if status == 'failed': db.execute("UPDATE admin_broadcasts SET failed=failed+1,last_error=?,updated_at=? WHERE id=?", (type(exc).__name__,int(time.time()),bid))
                await asyncio.sleep(0.06)
            current = db.one('SELECT status FROM admin_broadcasts WHERE id=?',(bid,)) or {}
            if current.get('status') == 'cancelled':
                db.execute("UPDATE admin_broadcast_recipients SET status='cancelled' WHERE broadcast_id=? AND status='pending'", (bid,))
                try:
                    if job.get('asset_path'): Path(job['asset_path']).unlink(missing_ok=True)
                except Exception: pass
                continue
            remaining = db.one("SELECT COUNT(*) AS n FROM admin_broadcast_recipients WHERE broadcast_id=? AND status='pending'",(bid,)) or {'n':0}
            inflight = db.one("SELECT COUNT(*) AS n FROM admin_broadcast_recipients WHERE broadcast_id=? AND status='sending'",(bid,)) or {'n':0}
            if int(inflight['n']) > 0:
                db.execute("UPDATE admin_broadcasts SET status='sending',updated_at=? WHERE id=?", (int(time.time()),bid))
            elif not int(remaining['n']):
                db.execute("UPDATE admin_broadcasts SET status='completed',finished_at=?,updated_at=? WHERE id=?", (int(time.time()),int(time.time()),bid))
            elif int(remaining['n']):
                db.execute("UPDATE admin_broadcasts SET status='queued',updated_at=? WHERE id=?", (int(time.time()),bid))
