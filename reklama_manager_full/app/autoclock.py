from __future__ import annotations

import asyncio
import re
import time
import logging
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Any, Awaitable, Callable

from . import db


# Telegram profile names are Unicode text. These are genuine Unicode digit sets,
# not decorative wrappers or external font files.
CLOCK_STYLES: dict[str, dict[str, str]] = {
    'regular': {'label': 'Oddiy', 'digits': '0123456789', 'colon': ':'},
    'bold': {'label': 'Bold', 'digits': '𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗', 'colon': ':'},
    'double_struck': {'label': 'Double-struck', 'digits': '𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡', 'colon': ':'},
    'sans': {'label': 'Sans-serif', 'digits': '𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫', 'colon': ':'},
    'sans_bold': {'label': 'Sans-serif Bold', 'digits': '𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵', 'colon': ':'},
    'monospace': {'label': 'Monospace', 'digits': '𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿', 'colon': ':'},
    'fullwidth': {'label': 'Fullwidth', 'digits': '０１２３４５６７８９', 'colon': '：'},
}
DEFAULT_STYLE = 'sans_bold'
DEFAULT_TIME_FORMAT = '24h'
DEFAULT_TIMEZONE = 'Asia/Tashkent'
NAME_SEPARATOR = ' | '
MAX_TELEGRAM_NAME_LENGTH = 64
log = logging.getLogger("reklama_manager.auto_clock")


def telegram_text_length(value: str) -> int:
    return len(str(value).encode('utf-16-le')) // 2


class AutoClockError(ValueError):
    pass


def _client_pool():
    # Reuse the single encrypted Telegram session pool already used by RM.
    from .security import client_pool
    return client_pool


def validate_timezone(value: str) -> str:
    value = str(value or DEFAULT_TIMEZONE).strip()
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise AutoClockError('Vaqt mintaqasi noto‘g‘ri tanlangan.')
    return value


def format_clock_time(now: datetime, style: str = DEFAULT_STYLE, time_format: str = DEFAULT_TIME_FORMAT) -> str:
    if style not in CLOCK_STYLES:
        raise AutoClockError('Tanlangan raqam shrift turi mavjud emas.')
    if time_format == '24h':
        raw = now.strftime('%H:%M')
    elif time_format == '12h':
        raw = f'{int(now.strftime("%I"))}:{now.strftime("%M")} {now.strftime("%p")}'
    else:
        raise AutoClockError('Vaqt formati 12h yoki 24h bo‘lishi kerak.')
    spec = CLOCK_STYLES[style]
    table = str.maketrans('0123456789:', spec['digits'] + spec['colon'])
    return raw.translate(table)


def style_options() -> list[dict[str, str]]:
    return [{'value': key, 'label': value['label'], 'sample': format_clock_time(datetime(2026, 12, 3, 18, 46), key)}
            for key, value in CLOCK_STYLES.items()]


def attribution_text(bot_username: str) -> str:
    username = str(bot_username or '').strip().lstrip('@')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{4,31}', username):
        raise AutoClockError('Bot username sozlanmagan. BOT_USERNAME ni tekshiring.')
    text = f"Ushbu soat @{username} orqali o‘rnatildi"
    if telegram_text_length(text) > 70:
        raise AutoClockError('Bot manzili Telegram bio uzunligi uchun juda uzun.')
    return text


class AutoClockService:
    """Minute-aligned Telegram profile clock using the existing encrypted MTProto pool."""

    def __init__(self):
        self._locks: dict[int, asyncio.Lock] = {}
        self._tasks: dict[int, asyncio.Task] = {}
        self._stop_event: asyncio.Event | None = None
        self.bot_username: str = ''
        self.bot_username_provider: Callable[[], Awaitable[str]] | None = None

    def _lock_for(self, uid: int) -> asyncio.Lock:
        if uid not in self._locks:
            self._locks[uid] = asyncio.Lock()
        return self._locks[uid]

    def status(self, uid: int) -> dict[str, Any]:
        row = db.one('SELECT * FROM auto_clock_settings WHERE telegram_id=?', (uid,))
        account = db.one('SELECT tg_user_id,tg_username,connected_at FROM accounts WHERE telegram_id=?', (uid,))
        user = db.get_user(uid)
        if not row:
            row = {
                'enabled': 0, 'pending_restore': 0, 'font_style': DEFAULT_STYLE,
                'time_format': DEFAULT_TIME_FORMAT, 'timezone': DEFAULT_TIMEZONE,
                'last_applied_at': 0, 'last_error': None, 'next_retry_at': 0,
            }
        return {
            'ok': True,
            'enabled': bool(row.get('enabled')),
            'pending_restore': bool(row.get('pending_restore')),
            'connected': bool(account),
            'account_username': account.get('tg_username') if account else None,
            'premium': db.user_is_premium(user),
            'font_style': row.get('font_style') or DEFAULT_STYLE,
            'time_format': row.get('time_format') or DEFAULT_TIME_FORMAT,
            'timezone': row.get('timezone') or DEFAULT_TIMEZONE,
            'last_applied_at': int(row.get('last_applied_at') or 0),
            'applied': bool(int(row.get('last_applied_at') or 0)),
            'last_error': row.get('last_error'),
            'next_retry_at': int(row.get('next_retry_at') or 0),
            'operation_state': str(row.get('operation_state') or 'idle'),
            'busy': str(row.get('operation_state') or 'idle') != 'idle',
            'styles': style_options(),
        }

    @staticmethod
    async def _read_profile(client) -> tuple[int, str, str, str]:
        # Import lazily so the app's other modules remain importable in test tools
        # that have not installed optional runtime dependencies yet.
        from telethon.tl.functions.users import GetFullUserRequest
        me = await client.get_me()
        if not me:
            raise AutoClockError('Telegram profilingizni o‘qib bo‘lmadi.')
        full = await client(GetFullUserRequest('me'))
        full_user = getattr(full, 'full_user', full)
        about = str(getattr(full_user, 'about', '') or '')
        return int(me.id), str(getattr(me, 'first_name', '') or ''), str(getattr(me, 'last_name', '') or ''), about

    @staticmethod
    async def _write_profile(client, first_name: str, last_name: str, about: str | None = None) -> None:
        from telethon.tl.functions.account import UpdateProfileRequest
        if not first_name.strip():
            raise AutoClockError('Telegram profilidagi ism bo‘sh. Avval Telegram ilovasida ism kiriting.')
        if telegram_text_length(first_name) > MAX_TELEGRAM_NAME_LENGTH or telegram_text_length(last_name) > MAX_TELEGRAM_NAME_LENGTH:
            raise AutoClockError('Telegram profilidagi ism yoki familiya 64 belgidan oshib ketmoqda. Vaqtni qo‘shish uchun familiyada joy kerak.')
        if about is not None and telegram_text_length(about) > 70:
            raise AutoClockError('Telegram bio 70 belgidan oshib ketmoqda.')
        request = UpdateProfileRequest(first_name=first_name, last_name=last_name, about=about) if about is not None else UpdateProfileRequest(first_name=first_name, last_name=last_name)
        await client(request)

    def _insert_inactive_options(self, uid: int, style: str, time_format: str, timezone: str) -> None:
        now = int(time.time())
        db.execute('''INSERT INTO auto_clock_settings
            (telegram_id,tg_user_id,enabled,pending_restore,font_style,time_format,timezone,
             original_first_name,original_last_name,original_bio,last_applied_first_name,
             last_applied_last_name,last_applied_bio,last_applied_suffix,last_applied_at,
             next_retry_at,error_count,last_error,created_at,updated_at)
            VALUES(?,0,0,0,?,?,?,'','','','','','','',0,0,0,NULL,?,?)
            ON CONFLICT(telegram_id) DO UPDATE SET font_style=excluded.font_style,
             time_format=excluded.time_format,timezone=excluded.timezone,updated_at=excluded.updated_at''',
            (uid, style, time_format, timezone, now, now))

    def _task_is_running(self, uid: int) -> bool:
        task = self._tasks.get(int(uid))
        return bool(task and not task.done())

    def _schedule(self, uid: int, operation: str, runner: Callable[[], Awaitable[None]]) -> asyncio.Task:
        uid = int(uid)
        existing = self._tasks.get(uid)
        if existing and not existing.done():
            return existing
        task = asyncio.create_task(runner(), name=f'auto-clock-{operation}-{uid}')
        self._tasks[uid] = task

        def _finished(done: asyncio.Task) -> None:
            if self._tasks.get(uid) is done:
                self._tasks.pop(uid, None)
            try:
                error = done.exception()
            except asyncio.CancelledError:
                return
            if error:
                log.error('Auto Clock background operation %s failed for user %s: %r', operation, uid, error)
        task.add_done_callback(_finished)
        return task

    async def _background_enable(self, uid: int, style: str, fmt: str, zone: str, username: str) -> None:
        try:
            resolved_username = str(username or self.bot_username or '').strip().lstrip('@')
            if not db.user_is_premium(db.get_user(uid)) and not resolved_username and self.bot_username_provider:
                # Resolve the bot username in the background, not in the user's HTTP request.
                resolved_username = str(await asyncio.wait_for(self.bot_username_provider(), timeout=15) or '').strip().lstrip('@')
                if resolved_username:
                    self.bot_username = resolved_username
            if not db.user_is_premium(db.get_user(uid)) and not resolved_username:
                raise RuntimeError('Bot username aniqlanmadi. Tarmoq tiklangach Auto Clock qayta urinadi.')
            await self.enable(uid, style, fmt, zone, resolved_username)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            now = int(time.time())
            message = str(exc).strip() or type(exc).__name__
            permanent = isinstance(exc, AutoClockError)
            row = db.one('SELECT error_count FROM auto_clock_settings WHERE telegram_id=?', (uid,)) or {}
            count = int(row.get('error_count') or 0) + 1
            telegram_wait = int(getattr(exc, 'seconds', 0) or 0)
            delay = max(telegram_wait, min(900, 30 * (2 ** min(count - 1, 5))))
            # Preserve an explicit ON choice for temporary Telegram/network failures.
            # Until the original profile has been captured, retries must repeat the
            # complete enable handshake (not update a profile from blank defaults).
            db.execute("""UPDATE auto_clock_settings SET enabled=?,pending_restore=0,operation_state='idle',
                          error_count=?,next_retry_at=?,last_error=?,updated_at=? WHERE telegram_id=?""",
                       (0 if permanent else 1, 0 if permanent else count,
                        0 if permanent else now + delay, message[:240], now, uid))
            log.warning('Auto Clock activation %s for RM user %s: %s',
                        'rejected' if permanent else f'will retry in {delay}s', uid, message)

    async def _background_process(self, uid: int) -> None:
        await self._process_user(uid, force=True)

    def _resume_saved_operation(self, uid: int, row: dict[str, Any]) -> None:
        state = str(row.get('operation_state') or 'idle')
        if bool(row.get('enabled')) and not int(row.get('tg_user_id') or 0):
            style = str(row.get('font_style') or DEFAULT_STYLE)
            fmt = str(row.get('time_format') or DEFAULT_TIME_FORMAT)
            zone = str(row.get('timezone') or DEFAULT_TIMEZONE)
            username = str(row.get('bot_username') or self.bot_username or '')
            self._schedule(uid, 'enable-recovery', lambda: self._background_enable(uid, style, fmt, zone, username))
        elif state != 'idle' or bool(row.get('enabled')) or bool(row.get('pending_restore')):
            self._schedule(uid, 'recovery', lambda: self._background_process(uid))

    async def configure(self, uid: int, *, enabled: bool | None = None,
                        font_style: str | None = None, time_format: str | None = None,
                        timezone: str | None = None, bot_username: str = '') -> dict[str, Any]:
        """Persist a requested state quickly, then apply Telegram changes in background."""
        uid = int(uid)
        if bot_username:
            self.bot_username = str(bot_username).strip().lstrip('@')
        current = db.one('SELECT * FROM auto_clock_settings WHERE telegram_id=?', (uid,))
        style = font_style if font_style is not None else (current or {}).get('font_style', DEFAULT_STYLE)
        fmt = time_format if time_format is not None else (current or {}).get('time_format', DEFAULT_TIME_FORMAT)
        zone = validate_timezone(timezone if timezone is not None else (current or {}).get('timezone', DEFAULT_TIMEZONE))
        if style not in CLOCK_STYLES:
            raise AutoClockError('Tanlangan shrift mavjud emas.')
        if fmt not in {'12h', '24h'}:
            raise AutoClockError('Vaqt formati 12h yoki 24h bo‘lishi kerak.')

        if self._task_is_running(uid):
            raise AutoClockError('Auto Clock amali bajarilmoqda. Tugashini kuting; qayta-qayta bosish shart emas.')

        state = str((current or {}).get('operation_state') or 'idle')
        if state != 'idle':
            self._resume_saved_operation(uid, current or {})
            return self.status(uid)

        now = int(time.time())
        if enabled is True:
            if bool((current or {}).get('pending_restore')):
                db.execute("UPDATE auto_clock_settings SET operation_state='disabling',updated_at=? WHERE telegram_id=?", (now, uid))
                self._schedule(uid, 'restore-before-enable', lambda: self._background_process(uid))
                raise AutoClockError('Oldingi profil ma’lumotlari tiklanmoqda. Tiklanish tugagach Auto Clock’ni qayta yoqing.')
            account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (uid,))
            if not account:
                raise AutoClockError('Auto Clock’ni yoqish uchun avval Profil → Telegram akkaunt bo‘limida akkauntingizni ulang.')
            if bool((current or {}).get('enabled')):
                changed = any([
                    style != (current or {}).get('font_style'),
                    fmt != (current or {}).get('time_format'),
                    zone != (current or {}).get('timezone'),
                ])
                needs_initial_retry = not int((current or {}).get('tg_user_id') or 0)
                if changed or needs_initial_retry:
                    operation = 'enabling' if needs_initial_retry else 'updating'
                    db.execute("""UPDATE auto_clock_settings SET font_style=?,time_format=?,timezone=?,
                                  operation_state=?,next_retry_at=0,last_error=NULL,
                                  last_applied_at=CASE WHEN ? THEN 0 ELSE last_applied_at END,updated_at=? WHERE telegram_id=?""",
                               (style, fmt, zone, operation, int(needs_initial_retry), now, uid))
                    if needs_initial_retry:
                        self._schedule(uid, 'enable-retry', lambda: self._background_enable(uid, style, fmt, zone, self.bot_username))
                    else:
                        self._schedule(uid, 'update', lambda: self._background_process(uid))
                return self.status(uid)
            if not current:
                self._insert_inactive_options(uid, style, fmt, zone)
            db.execute("""UPDATE auto_clock_settings SET enabled=1,pending_restore=0,font_style=?,time_format=?,timezone=?,
                          operation_state='enabling',next_retry_at=0,error_count=0,last_error=NULL,last_applied_at=0,updated_at=?
                          WHERE telegram_id=?""", (style, fmt, zone, now, uid))
            self._schedule(uid, 'enable', lambda: self._background_enable(uid, style, fmt, zone, self.bot_username))
        elif enabled is False:
            if current and int(current.get('tg_user_id') or 0) == 0 and not str(current.get('original_first_name') or ''):
                # The first activation never captured or modified the Telegram profile;
                # cancelling it must not attempt to restore an unknown baseline.
                db.execute("""UPDATE auto_clock_settings SET enabled=0,pending_restore=0,operation_state='idle',
                              font_style=?,time_format=?,timezone=?,next_retry_at=0,last_error=NULL,updated_at=? WHERE telegram_id=?""",
                           (style, fmt, zone, now, uid))
            elif current and (bool(current.get('enabled')) or bool(current.get('pending_restore'))):
                db.execute("""UPDATE auto_clock_settings SET enabled=0,pending_restore=1,font_style=?,time_format=?,timezone=?,
                              operation_state='disabling',next_retry_at=0,last_error=NULL,updated_at=? WHERE telegram_id=?""",
                           (style, fmt, zone, now, uid))
                self._schedule(uid, 'disable', lambda: self._background_process(uid))
            else:
                self._insert_inactive_options(uid, style, fmt, zone)
        elif bool((current or {}).get('enabled')):
            changed = any([
                style != (current or {}).get('font_style'),
                fmt != (current or {}).get('time_format'),
                zone != (current or {}).get('timezone'),
            ])
            if changed:
                db.execute("""UPDATE auto_clock_settings SET font_style=?,time_format=?,timezone=?,
                              operation_state='updating',next_retry_at=0,last_error=NULL,updated_at=? WHERE telegram_id=?""",
                           (style, fmt, zone, now, uid))
                self._schedule(uid, 'update', lambda: self._background_process(uid))
        else:
            self._insert_inactive_options(uid, style, fmt, zone)
        return self.status(uid)

    async def enable(self, uid: int, style: str, time_format: str, timezone: str, bot_username: str) -> None:
        if style not in CLOCK_STYLES:
            raise AutoClockError('Tanlangan shrift mavjud emas.')
        if time_format not in {'12h', '24h'}:
            raise AutoClockError('Vaqt formati noto‘g‘ri.')
        zone = validate_timezone(timezone)
        account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (uid,))
        if not account:
            raise AutoClockError('Auto Clock’ni yoqish uchun avval Profil → Telegram akkaunt bo‘limida akkauntingizni ulang.')
        resolved_bot_username = str(bot_username or self.bot_username or '').strip().lstrip('@')
        if not db.user_is_premium(db.get_user(uid)):
            attribution_text(resolved_bot_username)  # Validate before touching the Telegram profile.
        async with self._lock_for(uid):
            client = await asyncio.wait_for(_client_pool().get(uid), timeout=20)
            tg_user_id, first_name, last_name, about = await asyncio.wait_for(self._read_profile(client), timeout=20)
            if int(account['tg_user_id']) != tg_user_id:
                raise AutoClockError('Ulangan Telegram akkaunt ID mos kelmadi. Akkauntni qayta ulang.')
            if not first_name.strip():
                raise AutoClockError('Telegram profilidagi ism bo‘sh. Avval Telegram ilovasida ism kiriting.')
            preview_suffix = format_clock_time(datetime.now(ZoneInfo(zone)), style, time_format)
            preview_last = (last_name + NAME_SEPARATOR if last_name else '| ') + preview_suffix
            if telegram_text_length(preview_last) > MAX_TELEGRAM_NAME_LENGTH:
                raise AutoClockError('Telegram familiyasi juda uzun. Vaqtni qo‘shish uchun familiyani qisqartiring yoki bo‘sh qoldiring.')
            now = int(time.time())
            db.execute('''INSERT INTO auto_clock_settings
                (telegram_id,tg_user_id,enabled,pending_restore,font_style,time_format,timezone,
                 original_first_name,original_last_name,original_bio,last_applied_first_name,
                 last_applied_last_name,last_applied_bio,last_applied_suffix,last_applied_at,
                 next_retry_at,error_count,last_error,bot_username,created_at,updated_at)
                VALUES(?,?,1,0,?,?,?,?,?,?,?,?,?,?,0,0,0,NULL,?,?,?)
                ON CONFLICT(telegram_id) DO UPDATE SET tg_user_id=excluded.tg_user_id,
                 enabled=1,pending_restore=0,font_style=excluded.font_style,
                 time_format=excluded.time_format,timezone=excluded.timezone,
                 original_first_name=excluded.original_first_name,
                 original_last_name=excluded.original_last_name,original_bio=excluded.original_bio,
                 last_applied_first_name=excluded.last_applied_first_name,
                 last_applied_last_name=excluded.last_applied_last_name,
                 last_applied_bio=excluded.last_applied_bio,last_applied_suffix='',
                 bot_username=excluded.bot_username,last_applied_at=0,next_retry_at=0,error_count=0,last_error=NULL,updated_at=excluded.updated_at''',
                (uid, tg_user_id, style, time_format, zone, first_name, last_name, about,
                 first_name, last_name, about, '', resolved_bot_username, now, now))
        # Apply immediately so the UI never reports success while leaving the old name in place.
        await self._process_user(uid, force=True)
        # A transient Telegram error is retained as status and retried by the scheduler;
        # the UI can distinguish active-with-retry from a rejected configuration.

    async def disable(self, uid: int) -> None:
        row = db.one('SELECT * FROM auto_clock_settings WHERE telegram_id=?', (uid,))
        if not row or (not bool(row.get('enabled')) and not bool(row.get('pending_restore'))):
            return
        now = int(time.time())
        db.execute("UPDATE auto_clock_settings SET enabled=0,pending_restore=1,operation_state='disabling',updated_at=? WHERE telegram_id=?", (now, uid))
        # Keep pending_restore until Telegram confirms the original profile is restored.
        await self._process_user(uid, force=True)

    @staticmethod
    def _base_last_name(current_last: str, applied_last: str, applied_suffix: str) -> str:
        if current_last == applied_last:
            return current_last
        suffixes = [NAME_SEPARATOR + applied_suffix, '| ' + applied_suffix] if applied_suffix else []
        for suffix in suffixes:
            if suffix and current_last.endswith(suffix):
                return current_last[:-len(suffix)].rstrip()
        return current_last

    async def _process_user(self, uid: int, *, force: bool = False) -> None:
        async with self._lock_for(uid):
            row = db.one('SELECT * FROM auto_clock_settings WHERE telegram_id=?', (uid,))
            if not row:
                return
            now = int(time.time())
            if not force and int(row.get('next_retry_at') or 0) > now:
                return
            account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (uid,))
            if not account:
                db.execute("UPDATE auto_clock_settings SET operation_state='idle',last_error='Ulangan Telegram akkaunt topilmadi. Akkauntni qayta ulang.',next_retry_at=?,updated_at=? WHERE telegram_id=?",
                           (now + 300, now, uid))
                return
            try:
                if int(row.get('tg_user_id') or 0) != int(account['tg_user_id']):
                    # Never copy a previous Telegram user's saved profile onto a newly linked account.
                    db.execute('''UPDATE auto_clock_settings SET enabled=0,pending_restore=0,operation_state='idle',
                                  last_error='Telegram akkaunt almashtirilgan. Auto Clock qayta yoqilishi kerak.',
                                  next_retry_at=0,updated_at=? WHERE telegram_id=?''', (now, uid))
                    return
                client = await asyncio.wait_for(_client_pool().get(uid), timeout=20)
                tg_user_id, current_first, current_last, current_bio = await asyncio.wait_for(self._read_profile(client), timeout=20)
                if tg_user_id != int(row['tg_user_id']):
                    db.execute('''UPDATE auto_clock_settings SET enabled=0,pending_restore=0,operation_state='idle',
                                  last_error='Telegram akkaunt ID o‘zgargan. Auto Clock xavfsizlik uchun to‘xtatildi.',
                                  next_retry_at=0,updated_at=? WHERE telegram_id=?''', (now, uid))
                    return

                original_first = str(row.get('original_first_name') or current_first)
                original_last = str(row.get('original_last_name') or '')
                original_bio = str(row.get('original_bio') or '')
                last_applied_first = str(row.get('last_applied_first_name') or original_first)
                last_applied_last = str(row.get('last_applied_last_name') or original_last)
                last_applied_bio = str(row.get('last_applied_bio') or original_bio)
                last_suffix = str(row.get('last_applied_suffix') or '')

                # Observe manual edits made in Telegram while Auto Clock is enabled.
                if current_first != last_applied_first:
                    original_first = current_first
                if current_last != last_applied_last:
                    original_last = self._base_last_name(current_last, last_applied_last, last_suffix)
                if current_bio != last_applied_bio:
                    # Recognize only the exact configured attribution as our own text.
                    # Other bios, including similar-looking text, are user edits.
                    known_attribution = ''
                    known_username = str(row.get('bot_username') or self.bot_username or '')
                    if known_username:
                        try:
                            known_attribution = attribution_text(known_username)
                        except AutoClockError:
                            known_attribution = ''
                    if current_bio != known_attribution:
                        original_bio = current_bio

                if bool(row.get('pending_restore')) or not bool(row.get('enabled')):
                    desired_first, desired_last, desired_bio = original_first, original_last, original_bio
                    desired_suffix = ''
                    if (current_first, current_last, current_bio) != (desired_first, desired_last, desired_bio):
                        await asyncio.wait_for(self._write_profile(client, desired_first, desired_last, desired_bio if current_bio != desired_bio else None), timeout=20)
                    db.execute('''UPDATE auto_clock_settings SET enabled=0,pending_restore=0,
                                  original_first_name=?,original_last_name=?,original_bio=?,
                                  last_applied_first_name=?,last_applied_last_name=?,last_applied_bio=?,
                                  last_applied_suffix='',last_applied_at=?,next_retry_at=0,error_count=0,
                                  operation_state='idle',last_error=NULL,updated_at=? WHERE telegram_id=?''',
                               (desired_first, desired_last, desired_bio, desired_first, desired_last,
                                desired_bio, now, now, uid))
                    return

                user = db.get_user(uid)
                is_premium = db.user_is_premium(user)
                zone = validate_timezone(str(row.get('timezone') or DEFAULT_TIMEZONE))
                suffix_time = format_clock_time(datetime.now(ZoneInfo(zone)),
                                                str(row.get('font_style') or DEFAULT_STYLE),
                                                str(row.get('time_format') or DEFAULT_TIME_FORMAT))
                desired_last = (original_last + NAME_SEPARATOR if original_last else '| ') + suffix_time
                desired_first = original_first
                resolved_username = str(row.get('bot_username') or self.bot_username or '').strip().lstrip('@')
                if not is_premium and not resolved_username and self.bot_username_provider:
                    resolved_username = str(await self.bot_username_provider() or '').strip().lstrip('@')
                    if resolved_username:
                        self.bot_username = resolved_username
                        db.execute('UPDATE auto_clock_settings SET bot_username=?,updated_at=? WHERE telegram_id=?',
                                   (resolved_username, now, uid))
                desired_bio = original_bio if is_premium else attribution_text(resolved_username)
                if telegram_text_length(desired_last) > MAX_TELEGRAM_NAME_LENGTH:
                    raise AutoClockError('Telegram familiyasi juda uzun. Vaqtni qo‘shish uchun familiyani qisqartiring yoki bo‘sh qoldiring.')
                if telegram_text_length(desired_bio) > 70:
                    raise AutoClockError('Telegram bio uzunligi 70 belgidan oshmoqda.')
                if (current_first, current_last, current_bio) != (desired_first, desired_last, desired_bio):
                    await asyncio.wait_for(self._write_profile(client, desired_first, desired_last, desired_bio if current_bio != desired_bio else None), timeout=20)
                db.execute('''UPDATE auto_clock_settings SET original_first_name=?,original_last_name=?,original_bio=?,
                              last_applied_first_name=?,last_applied_last_name=?,last_applied_bio=?,last_applied_suffix=?,
                              last_applied_at=?,next_retry_at=0,error_count=0,operation_state='idle',last_error=NULL,updated_at=?
                              WHERE telegram_id=?''',
                           (original_first, original_last, original_bio, desired_first, desired_last,
                            desired_bio, suffix_time, now, now, uid))
            except Exception as exc:
                seconds = int(getattr(exc, 'seconds', 0) or 0)
                old_count = int(row.get('error_count') or 0)
                count = old_count + 1
                delay = max(seconds, min(900, 30 * (2 ** min(count - 1, 5))))
                message = str(exc).strip() or type(exc).__name__
                if len(message) > 240:
                    message = message[:237] + '...'
                log.warning('Auto Clock update failed for RM user %s; retry in %ss: %s', uid, delay, message)
                db.execute('''UPDATE auto_clock_settings SET error_count=?,next_retry_at=?,operation_state='idle',last_error=?,updated_at=?
                              WHERE telegram_id=?''', (count, now + delay, message, now, uid))

    async def scheduler(self, stop_event: asyncio.Event) -> None:
        self._stop_event = stop_event
        semaphore = asyncio.Semaphore(5)

        async def run_one(uid: int):
            async with semaphore:
                task = self._tasks.get(uid)
                if task and not task.done():
                    return
                row = db.one('SELECT * FROM auto_clock_settings WHERE telegram_id=?', (uid,))
                if not row:
                    return
                if bool(row.get('enabled')) and not int(row.get('tg_user_id') or 0):
                    if int(row.get('next_retry_at') or 0) > int(time.time()):
                        return
                    task = self._schedule(
                        uid, 'scheduler-enable-recovery',
                        lambda: self._background_enable(
                            uid, str(row.get('font_style') or DEFAULT_STYLE),
                            str(row.get('time_format') or DEFAULT_TIME_FORMAT),
                            str(row.get('timezone') or DEFAULT_TIMEZONE),
                            str(row.get('bot_username') or self.bot_username or ''),
                        ),
                    )
                else:
                    task = self._schedule(uid, 'scheduler-update', lambda: self._process_user(uid))
                await task

        while not stop_event.is_set():
            try:
                rows = db.all_rows("""SELECT telegram_id FROM auto_clock_settings
                                      WHERE enabled=1 OR pending_restore=1 OR operation_state<>'idle'""")
                if rows:
                    results = await asyncio.gather(
                        *(run_one(int(r['telegram_id'])) for r in rows), return_exceptions=True
                    )
                    for row, result in zip(rows, results):
                        if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
                            log.error('Auto Clock scheduler item failed for RM user %s: %r',
                                      int(row['telegram_id']), result)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception('Auto Clock scheduler loop failed; it will retry on the next minute boundary')
            delay = max(1.0, 60.0 - (time.time() % 60.0))
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass



service = AutoClockService()
