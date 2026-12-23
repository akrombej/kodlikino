from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import secrets
import time
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

from telethon import events

from . import db
from .dm_rules import match_reply_rules, normalize_rule_text
from .dm_greetings import match_builtin_greeting, GREETING_KEYWORDS
from .domain_rules import group_dm_decision
from .security import client_pool

log = logging.getLogger('reklama_manager.dm')
TZ = ZoneInfo('Asia/Tashkent')
FIRST_REPLY_REOPEN_SECONDS = 24 * 60 * 60

DEFAULT_DM = {
    'personal_enabled': 0,
    'personal_reply_mode': 'first_only',  # once per conversation; re-arms after 24h silence
    'personal_text': 'Salom! Xabaringiz uchun rahmat, tez orada aloqaga chiqaman.',
    'personal_reply_to': 1,
    'personal_daily_limit': 3,       # 1, 3, 5; 0 = unlimited
    'personal_delay_min': 1,
    'personal_delay_max': 3,
    'personal_schedule_enabled': 0,
    'personal_schedule_mode': 'every_day',
    'personal_work_start': '09:00',
    'personal_work_end': '18:00',
    'personal_timezone': 'Asia/Tashkent',
    'personal_work_reply': 'Salom! Hozir ish vaqtimiz. Xabaringiz uchun rahmat, tez orada javob beramiz.',
    'personal_off_reply': 'Salom! Hozir ish vaqtidan tashqaridamiz. Ish vaqtida siz bilan aloqaga chiqamiz.',
    'personal_greeting_reply': 'Salom! Xabaringiz uchun rahmat. Sizga qanday yordam bera olaman?',
    'personal_greetings_enabled': 0,
    'group_reply_enabled': 0,
    'group_reply_text': 'Javobingiz uchun rahmat! Tez orada aloqaga chiqaman.',
    'group_reply_to': 1,
    'group_delay_min': 1,
    'group_delay_max': 3,
    'group_daily_limit': 3,
    'manual_pause_minutes': 30,
}


def _now() -> int:
    return int(time.time())


def _day_start(now: int | None = None, timezone_name: str = 'Asia/Tashkent') -> int:
    try:
        zone = ZoneInfo(str(timezone_name or 'Asia/Tashkent'))
    except Exception:
        zone = TZ
    current = datetime.fromtimestamp(now or time.time(), zone)
    return int(datetime.combine(current.date(), dt_time.min, zone).timestamp())

def _owner_day_start(owner_id: int, now: int | None = None) -> int:
    row = db.one('SELECT personal_timezone FROM dm_settings WHERE telegram_id=?', (int(owner_id),)) or {}
    return _day_start(now, str(row.get('personal_timezone') or 'Asia/Tashkent'))


def plan_info(owner_id: int, now: int | None = None) -> dict:
    """DM tier and effective quotas; all limits are enforced server-side."""
    now = int(now or time.time())
    user = db.get_user(int(owner_id)) or {}
    state = db.one('SELECT * FROM dm_plan_state WHERE telegram_id=?', (int(owner_id),))
    if not state:
        db.execute('INSERT OR IGNORE INTO dm_plan_state(telegram_id,updated_at) VALUES(?,?)', (int(owner_id), now))
        state = db.one('SELECT * FROM dm_plan_state WHERE telegram_id=?', (int(owner_id),)) or {}
    if int(user.get('premium_until') or 0) > now:
        tier, expires_at = 'premium', int(user['premium_until'])
    elif int(state.get('trial_ends_at') or 0) > now:
        tier, expires_at = 'trial', int(state['trial_ends_at'])
    else:
        tier, expires_at = 'free', 0
    daily_total = int(db.setting(f'dm_{tier}_daily_total', {'free':20,'trial':100,'premium':300}[tier]))
    per_chat = int(db.setting(f'dm_{tier}_per_chat_daily', {'free':1,'trial':3,'premium':5}[tier]))
    max_accounts = int(db.setting(f'dm_{tier}_max_userbot_accounts', {'free':1,'trial':1,'premium':3}[tier]))
    group_allowed = bool(int(db.setting(f'dm_{tier}_group_reply', 0 if tier == 'free' else 1)))
    day = _owner_day_start(owner_id, now)
    private_used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=? AND day_start=? AND kind='private'", (int(owner_id), day)) or {}
    group_used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=? AND day_start=? AND kind='group'", (int(owner_id), day)) or {}
    trial_available = bool(not int(state.get('trial_used_at') or 0) and int(db.setting('dm_trial_enabled', 1)))
    return {
        'tier': tier, 'expires_at': expires_at,
        'trial_available': trial_available,
        'trial_days': max(1, min(30, int(db.setting('dm_trial_days', 3)))),
        'trial_started_at': int(state.get('trial_started_at') or 0),
        'trial_ends_at': int(state.get('trial_ends_at') or 0),
        'daily_total': daily_total, 'daily_used': int(private_used.get('used') or 0),
        'daily_remaining': max(0, daily_total-int(private_used.get('used') or 0)),
        'per_chat_daily': per_chat, 'max_userbot_accounts': max_accounts,
        'group_reply_available': group_allowed,
        'group_daily_total': daily_total if group_allowed else 0,
        'group_daily_used': int(group_used.get('used') or 0),
        'max_reply_rules': {'free': 3, 'trial': 10, 'premium': 25}[tier],
    }


def start_trial(owner_id: int, now: int | None = None) -> dict:
    now = int(now or time.time())
    days = max(1, min(30, int(db.setting('dm_trial_days', 3))))
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            c.execute('INSERT OR IGNORE INTO dm_plan_state(telegram_id,updated_at) VALUES(?,?)', (int(owner_id), now))
            state = c.execute('SELECT * FROM dm_plan_state WHERE telegram_id=?', (int(owner_id),)).fetchone()
            user = c.execute('SELECT premium_until FROM users WHERE telegram_id=?', (int(owner_id),)).fetchone()
            if user and int(user['premium_until'] or 0) > now:
                raise ValueError('Sizda Premium faol. Trial boshlash shart emas.')
            if int(state['trial_used_at'] or 0):
                raise ValueError('Bepul Trial avval ishlatilgan. Free yoki Premium tarifidan foydalaning.')
            ends = now + days * 86400
            c.execute('UPDATE dm_plan_state SET trial_started_at=?,trial_ends_at=?,trial_used_at=?,updated_at=? WHERE telegram_id=?',
                      (now, ends, now, now, int(owner_id)))
            c.commit()
        except Exception:
            if c.in_transaction: c.rollback()
            raise
        finally:
            c.close()
    db.create_notification(owner_id, 'plan', 'DM Trial faollashtirildi',
                           f'{days} kunlik Trial ishga tushdi. Muddat tugagach Free tarif davom etadi.',
                           dedupe_key=f'dm-trial-start:{owner_id}')
    return plan_info(owner_id, now)


def _reserve_global_quota(c, owner_id: int, kind: str, day_start: int, cap: int, now: int) -> bool:
    row = c.execute('SELECT used FROM dm_quota_usage WHERE telegram_id=? AND day_start=? AND kind=?',
                    (int(owner_id), int(day_start), str(kind))).fetchone()
    used = int(row['used']) if row else 0
    if used >= int(cap):
        return False
    c.execute("INSERT INTO dm_quota_usage(telegram_id,day_start,kind,used,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(telegram_id,day_start,kind) DO UPDATE SET used=dm_quota_usage.used+1,updated_at=excluded.updated_at",
              (int(owner_id), int(day_start), str(kind), 1, int(now)))
    return True


def ensure_settings(owner_id: int) -> dict:
    now = _now()
    db.execute('''INSERT OR IGNORE INTO dm_settings(
        telegram_id,personal_enabled,personal_text,personal_reply_to,personal_daily_limit,
        personal_delay_min,personal_delay_max,group_reply_enabled,group_reply_text,
        group_reply_to,group_delay_min,group_delay_max,group_daily_limit,manual_pause_minutes,updated_at
    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
        owner_id, DEFAULT_DM['personal_enabled'], DEFAULT_DM['personal_text'],
        DEFAULT_DM['personal_reply_to'], DEFAULT_DM['personal_daily_limit'],
        DEFAULT_DM['personal_delay_min'], DEFAULT_DM['personal_delay_max'],
        DEFAULT_DM['group_reply_enabled'], DEFAULT_DM['group_reply_text'],
        DEFAULT_DM['group_reply_to'], DEFAULT_DM['group_delay_min'],
        DEFAULT_DM['group_delay_max'], DEFAULT_DM['group_daily_limit'],
        DEFAULT_DM['manual_pause_minutes'], now,
    ))
    return db.one('SELECT * FROM dm_settings WHERE telegram_id=?', (owner_id,)) or {}



def _record_dm_health(owner_id: int, event: str, reason: str | None = None,
                      error: str | None = None, now: int | None = None) -> None:
    """Persist privacy-safe DM pipeline checkpoints; never store message content."""
    now = int(now or _now())
    columns = {'connection':'last_userbot_connection_at','incoming':'last_incoming_at',
               'queued':'last_queued_at','sent':'last_sent_at','failed':'last_failed_at'}
    field = columns.get(event)
    db.execute('INSERT OR IGNORE INTO dm_event_health(telegram_id,updated_at) VALUES(?,?)',
               (int(owner_id), now))
    assignments = ['updated_at=?']; params: list = [now]
    if field:
        assignments.append(f'{field}=?'); params.append(now)
    if reason is not None:
        assignments.append('last_reason=?'); params.append(str(reason)[:120])
    if error is not None:
        assignments.append('last_error=?'); params.append(str(error)[:500])
    elif event in {'queued', 'sent'} or (event == 'connection' and reason == 'connected_with_reply'):
        assignments.append('last_error=NULL')
    params.append(int(owner_id))
    db.execute(f"UPDATE dm_event_health SET {','.join(assignments)} WHERE telegram_id=?", tuple(params))


def _normalize_rule_text(value: str) -> str:
    """Compatibility alias retained for any older integrations/tests."""
    return normalize_rule_text(value)


def list_reply_rules(owner_id: int) -> list[dict]:
    return db.all_rows("""SELECT id,title,match_type,match_value,reply_text,priority,is_enabled,created_at,updated_at
                          FROM dm_reply_rules WHERE telegram_id=? AND match_type<>'all' ORDER BY priority DESC,id ASC""", (int(owner_id),))


def create_reply_rule(owner_id: int, values: dict) -> dict:
    allowed = {'title','match_type','match_value','reply_text','priority','is_enabled'}
    if set(values) - allowed:
        raise ValueError('Noma’lum DM qoida maydoni.')
    title = str(values.get('title') or '').strip()
    match_type = str(values.get('match_type') or 'contains').strip()
    match_value = str(values.get('match_value') or '').strip()
    reply_text = str(values.get('reply_text') or '').strip()
    priority = int(values.get('priority', 50)); enabled = bool(values.get('is_enabled', True))
    if not 2 <= len(title) <= 60: raise ValueError('Qoida nomi 2–60 belgi bo‘lishi kerak.')
    if match_type not in {'contains','exact','starts_with'}: raise ValueError('Faqat kalit-so‘z, aynan teng yoki ibora bilan boshlanish qoidasi mumkin. Umumiy javob uchun Standart javob maydonidan foydalaning.')
    if not 1 <= len(match_value) <= 200: raise ValueError('Kalit so‘z yoki ibora 1–200 belgi bo‘lishi kerak.')
    if not 1 <= len(reply_text) <= 4096: raise ValueError('Javob matni 1–4096 belgi bo‘lishi kerak.')
    if not 0 <= priority <= 100: raise ValueError('Ustuvorlik 0–100 oralig‘ida bo‘lishi kerak.')
    plan = plan_info(owner_id)
    now = _now()
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            count = int(c.execute("SELECT COUNT(*) FROM dm_reply_rules WHERE telegram_id=? AND match_type<>'all'", (int(owner_id),)).fetchone()[0])
            if count >= int(plan['max_reply_rules']):
                raise ValueError(f'{plan["tier"].upper()} tarifida ko‘pi bilan {plan["max_reply_rules"]} ta DM qoidasi mumkin.')
            cur = c.execute("""INSERT INTO dm_reply_rules(telegram_id,title,match_type,match_value,reply_text,priority,is_enabled,created_at,updated_at)
                               VALUES(?,?,?,?,?,?,?,?,?)""", (int(owner_id),title,match_type,match_value,reply_text,priority,int(enabled),now,now))
            rule_id = int(cur.lastrowid)
            row = c.execute('SELECT id,title,match_type,match_value,reply_text,priority,is_enabled,created_at,updated_at FROM dm_reply_rules WHERE id=? AND telegram_id=?', (rule_id,int(owner_id))).fetchone()
            c.commit()
            return dict(row) if row else {}
        except Exception as exc:
            if c.in_transaction: c.rollback()
            if 'UNIQUE' in str(exc).upper(): raise ValueError('Bu nomdagi qoida allaqachon mavjud.') from exc
            raise
        finally:
            c.close()


def update_reply_rule(owner_id: int, rule_id: int, values: dict) -> dict:
    """Update one rule atomically; a user cannot edit another profile's rule."""
    allowed = {'title','match_type','match_value','reply_text','priority','is_enabled'}
    if set(values) - allowed:
        raise ValueError('Noma’lum DM qoida maydoni.')
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            current = c.execute('SELECT * FROM dm_reply_rules WHERE id=? AND telegram_id=?',
                                (int(rule_id), int(owner_id))).fetchone()
            if not current:
                raise ValueError('DM qoidasi topilmadi.')
            if str(current['match_type'] or '') == 'all':
                raise ValueError('Eski umumiy qoida arxivlangan. Umumiy javobni Standart javob maydonidan boshqaring.')
            merged = {k: current[k] for k in allowed}
            merged.update(values)
            title = str(merged['title'] or '').strip()
            kind = str(merged['match_type'] or 'contains').strip()
            value = str(merged['match_value'] or '').strip()
            reply = str(merged['reply_text'] or '').strip()
            priority = int(merged['priority'])
            enabled = bool(merged['is_enabled'])
            if not 2 <= len(title) <= 60:
                raise ValueError('Qoida nomi 2–60 belgi bo‘lishi kerak.')
            if kind not in {'contains','exact','starts_with'}:
                raise ValueError('Faqat kalit-so‘z, aynan teng yoki ibora bilan boshlanish qoidasi mumkin. Umumiy javob uchun Standart javob maydonidan foydalaning.')
            if not 1 <= len(value) <= 200:
                raise ValueError('Kalit so‘z yoki ibora 1–200 belgi bo‘lishi kerak.')
            if not 1 <= len(reply) <= 4096:
                raise ValueError('Javob matni 1–4096 belgi bo‘lishi kerak.')
            if not 0 <= priority <= 100:
                raise ValueError('Ustuvorlik 0–100 oralig‘ida bo‘lishi kerak.')
            c.execute("""UPDATE dm_reply_rules SET title=?,match_type=?,match_value=?,reply_text=?,
                         priority=?,is_enabled=?,updated_at=? WHERE id=? AND telegram_id=?""",
                      (title, kind, value, reply, priority, int(enabled), _now(), int(rule_id), int(owner_id)))
            row = c.execute("""SELECT id,title,match_type,match_value,reply_text,priority,is_enabled,created_at,updated_at
                               FROM dm_reply_rules WHERE id=? AND telegram_id=?""",
                            (int(rule_id), int(owner_id))).fetchone()
            c.commit()
            return dict(row) if row else {}
        except Exception as exc:
            if c.in_transaction:
                c.rollback()
            if 'UNIQUE' in str(exc).upper():
                raise ValueError('Bu nomdagi qoida allaqachon mavjud.') from exc
            raise
        finally:
            c.close()


def delete_reply_rule(owner_id: int, rule_id: int) -> bool:
    return bool(db.execute_changes('DELETE FROM dm_reply_rules WHERE id=? AND telegram_id=?', (int(rule_id),int(owner_id))))


def select_reply_rule(owner_id: int, incoming_text: str, fallback_text: str) -> tuple[str | None, int | None, str]:
    """Load enabled priority-sorted user rules; unmatched messages use fallback text."""
    rows = db.all_rows("""SELECT id,match_type,match_value,reply_text FROM dm_reply_rules
                          WHERE telegram_id=? AND is_enabled=1 AND match_type<>'all' ORDER BY priority DESC,id ASC""", (int(owner_id),))
    return match_reply_rules(rows, incoming_text, fallback_text)


def _selected_schedule_day(mode: str, weekday: int) -> bool:
    if mode == 'every_day': return True
    if mode == 'weekdays': return 0 <= weekday <= 4
    if mode == 'weekends': return weekday in (5, 6)
    return False


def schedule_is_work_time(settings: dict, now: int | None = None) -> tuple[bool, str, str]:
    """Return work-hours status, local time label, and timezone."""
    zone_name = str(settings.get('personal_timezone') or 'Asia/Tashkent')
    try: zone = ZoneInfo(zone_name)
    except Exception: zone = TZ; zone_name = 'Asia/Tashkent'
    local = datetime.fromtimestamp(int(now or time.time()), zone)
    start = dt_time.fromisoformat(str(settings.get('personal_work_start') or '09:00'))
    end = dt_time.fromisoformat(str(settings.get('personal_work_end') or '18:00'))
    mode = str(settings.get('personal_schedule_mode') or 'every_day')
    current = local.timetz().replace(tzinfo=None)
    today_selected = _selected_schedule_day(mode, local.weekday())
    previous_selected = _selected_schedule_day(mode, (local.weekday() - 1) % 7)
    if start == end:
        inside = today_selected
    elif start < end:
        inside = today_selected and start <= current < end
    else:  # overnight shift, e.g. 22:00–06:00
        inside = (today_selected and current >= start) or (previous_selected and current < end)
    return bool(inside), local.strftime('%H:%M'), zone_name


def select_personal_reply(owner_id: int, incoming_text: str, settings: dict | None = None,
                          now: int | None = None) -> tuple[str | None, int | None, str]:
    """Select one reply using the single documented priority chain.

    1) Explicit keyword rule (highest configured priority first).
    2) Dedicated greeting response when the 200-phrase greeting set is enabled.
    3) Work/off-hours response when schedule is enabled.
    4) Standard response as the universal fallback, including media-only messages.

    The old `all` rule was a duplicate of the standard response. It is excluded
    from matching; DB migration disables it while retaining its old row.
    """
    settings = settings or ensure_settings(owner_id)
    rows = db.all_rows("""SELECT id,match_type,match_value,reply_text FROM dm_reply_rules
                          WHERE telegram_id=? AND is_enabled=1 AND match_type<>'all'
                          ORDER BY priority DESC,id ASC""", (int(owner_id),))

    body, rule_id, reason = match_reply_rules(rows, incoming_text, '')
    if body:
        return body, rule_id, 'custom_rule:' + reason

    # Greeting is a special intent and remains effective even when a schedule
    # is enabled. This prevents its dedicated UI field from becoming dead.
    if bool(settings.get('personal_greetings_enabled')):
        greeting = match_builtin_greeting(incoming_text)
        if greeting:
            reply = str(settings.get('personal_greeting_reply') or '').strip()
            # An empty greeting template is not permission to send the standard
            # reply early: let the schedule (if enabled) choose its own message.
            if reply:
                return reply, None, 'builtin_greeting:' + greeting

    # The schedule is a fallback policy, not a global override of explicit
    # keyword/greeting replies. A blank schedule template safely falls through
    # to the canonical standard reply rather than silently sending nothing.
    if bool(settings.get('personal_schedule_enabled')):
        inside, _local_time, _zone_name = schedule_is_work_time(settings, now)
        key = 'personal_work_reply' if inside else 'personal_off_reply'
        reply = str(settings.get(key) or '').strip()
        if reply:
            return reply, None, 'schedule_work' if inside else 'schedule_off'

    fallback = str(settings.get('personal_text') or DEFAULT_DM['personal_text']).strip()
    reason = 'fallback_schedule_template_empty' if bool(settings.get('personal_schedule_enabled')) else 'fallback_default'
    return (fallback or DEFAULT_DM['personal_text']), None, reason


def _dashboard_health(owner_id: int) -> dict:
    row = db.one('''SELECT last_userbot_connection_at,last_incoming_at,last_queued_at,last_sent_at,
                         last_failed_at,last_reason,last_error,updated_at
                  FROM dm_event_health WHERE telegram_id=?''', (int(owner_id),)) or {}
    last_reason = str(row.get('last_reason') or '')
    if last_reason.startswith('queued:builtin_greeting:'):
        row['last_reason_label'] = 'Tayyor salomlashuv kalit so‘zi topildi'
    elif last_reason.startswith('queued:custom_rule:'):
        row['last_reason_label'] = 'Foydalanuvchi kalit-so‘z qoidasi mos keldi'
    elif last_reason.startswith('queued:schedule_work'):
        row['last_reason_label'] = 'Ish vaqtiga mos alohida javob navbatga qo‘yildi'
    elif last_reason.startswith('queued:schedule_off'):
        row['last_reason_label'] = 'Ish vaqtidan tashqari javob navbatga qo‘yildi'
    elif last_reason.startswith('queued:fallback_default'):
        row['last_reason_label'] = 'Standart javob navbatga qo‘yildi'
    else:
        row['last_reason_label'] = DM_REASON_LABELS.get(last_reason, 'Holat aniqlanmagan')
    counts = db.one('''SELECT
        SUM(CASE WHEN status='queued' THEN 1 ELSE 0 END) AS queued,
        SUM(CASE WHEN status='sending' THEN 1 ELSE 0 END) AS sending,
        SUM(CASE WHEN status='sent' THEN 1 ELSE 0 END) AS sent,
        SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
        SUM(CASE WHEN status='unknown' THEN 1 ELSE 0 END) AS unknown,
        SUM(CASE WHEN status='cancelled' THEN 1 ELSE 0 END) AS cancelled
        FROM dm_outbox WHERE telegram_id=? AND created_at>=?''', (int(owner_id), _owner_day_start(owner_id))) or {}
    # Group replies use a separate processed-message table rather than the
    # private DM outbox. Include both pipelines in the health card so group
    # activity cannot look idle merely because the private outbox is empty.
    group_counts = db.one('''SELECT
        SUM(CASE WHEN status='queued' THEN 1 ELSE 0 END) AS queued,
        SUM(CASE WHEN status='sending' THEN 1 ELSE 0 END) AS sending,
        SUM(CASE WHEN status='sent' THEN 1 ELSE 0 END) AS sent,
        SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
        SUM(CASE WHEN status='unknown' THEN 1 ELSE 0 END) AS unknown,
        SUM(CASE WHEN status='cancelled' THEN 1 ELSE 0 END) AS cancelled
        FROM dm_group_processed_messages WHERE telegram_id=? AND created_at>=?''',
        (int(owner_id), _owner_day_start(owner_id))) or {}
    row['queue_counts'] = {
        'queued': int(counts.get('queued') or 0) + int(group_counts.get('queued') or 0),
        'sending': int(counts.get('sending') or 0) + int(group_counts.get('sending') or 0),
        'sent': int(counts.get('sent') or 0) + int(group_counts.get('sent') or 0),
        'failed': int(counts.get('failed') or 0) + int(group_counts.get('failed') or 0),
        'unknown': int(counts.get('unknown') or 0) + int(group_counts.get('unknown') or 0),
        'cancelled': int(counts.get('cancelled') or 0) + int(group_counts.get('cancelled') or 0),
        'group_queued': int(group_counts.get('queued') or 0),
        'group_sent': int(group_counts.get('sent') or 0),
        'group_failed': int(group_counts.get('failed') or 0),
        'group_limited': int(db.one('''SELECT COUNT(*) AS n FROM dm_group_processed_messages
            WHERE telegram_id=? AND created_at>=? AND status='limited' ''',
            (int(owner_id), _owner_day_start(owner_id)))['n'] or 0),
    }
    return row


DM_REASON_LABELS = {
    'received': 'Telegram xabari qabul qilindi',
    'queued': 'Javob navbatga qo‘shildi',
    'queued:legacy_default': 'Standart javob navbatga qo‘shildi',
    'queued:contains': 'Kalit so‘z qoidasi mos keldi',
    'queued:exact': 'Aniq matn qoidasi mos keldi',
    'queued:starts_with': 'Boshlanish qoidasi mos keldi',
    'queued:all': 'Umumiy zaxira qoidasi mos keldi',
    'queued:group': 'Guruh reply tekshirildi va yuborish bosqichiga o‘tdi',
    'sent': 'Telegram javobni qabul qildi',
    'mtproto_userbot_ready': 'Ulangan Telethon akkaunti xabarlarni tinglayapti',
    'userbot_listener_failed': 'Telethon kuzatuvchisi ulana olmadi',
    'profile_unlinked': 'Akkaunt profilga biriktirilmagan',
    'personal_disabled': 'Shaxsiy DM avtomatik javobi o‘chiq',
    'not_supported_group': 'Bu chat turi guruh reply uchun qo‘llanmaydi',
    'not_reply_to_own': 'Xabar ulangan akkauntning o‘z xabariga reply emas',
    'outbox_blocked': 'Navbatdagi javob yuborilishidan oldin sozlama yoki ruxsat o‘zgardi',
    'send_retry_wait': 'Telegram vaqtinchalik kutishni so‘radi',
    'send_failed': 'Telegram javobni rad etdi',
    'send_unknown': 'Yuborish natijasi noaniq; dublikatdan saqlanish uchun qayta yuborilmadi',
    'local_confirmation_failed': 'Telegram javobni qabul qildi, ammo lokal tasdiq saqlanmadi',
    'private_only': 'Faqat shaxsiy chat xabarlari qabul qilinadi',
    'incomplete_message': 'Xabar maydonlari to‘liq emas',
    'outgoing_message': 'Bu foydalanuvchining o‘z xabari',
    'bot_sender': 'Boshqa bot yuborgan xabar e’tiborga olinmadi',
    'chat_paused': 'Suhbat pauzada, operatorga berilgan yoki istisnoda',
    'no_matching_rule': 'Xabarga mos DM qoidasi topilmadi',
    'duplicate': 'Takroriy Telegram update; ikkinchi javob to‘xtatildi',
    'personal_daily_limit': 'Shu shaxsiy suhbat uchun kunlik javob limiti tugagan',
    'first_reply_already_handled': 'Bu suhbatga avtomatik javob allaqachon bir marta yuborilgan',
    'personal_plan_daily_quota': 'Shaxsiy DM tarifining kunlik umumiy kvotasi tugagan',
    'outgoing_or_bot': 'O‘z akkauntingiz yoki bot xabari e’tiborga olinmadi',
    'group_floodwait_cooldown': 'Guruh reply Telegram kutish muddati sabab to‘xtatilgan',
    'group_reply_premium_required': 'Guruh reply uchun Trial yoki Premium tarifi kerak',
    'group_daily_limit': 'Guruh reply uchun shu foydalanuvchining kunlik limiti tugagan',
    'group_plan_daily_quota': 'Guruh reply tarifining kunlik umumiy kvotasi tugagan',
    'account_changed': 'Ulangan akkaunt yoki DM sozlamasi yuborishdan oldin o‘zgargan',
    'empty_reply': 'Guruh reply javob matni bo‘sh',
    'schedule_work': 'Ish vaqti uchun alohida javob tanlandi',
    'schedule_off': 'Ish vaqtidan tashqari alohida javob tanlandi',
    'fallback_default': 'Standart javob tanlandi',
    'builtin_greeting': 'Tayyor salomlashuv kalit so‘zi topildi',
    'group_send_failed': 'Guruh reply Telegram tomonidan rad etildi',
    'group_send_unknown': 'Guruh reply yuborish natijasi noaniq',
    'group_floodwait': 'Guruh reply FloodWait sabab kutmoqda',
    'group_local_confirmation_failed': 'Telegram yuborishi mumkin, lekin lokal tasdiq yozilmadi; dublikatdan saqlanish uchun qayta yuborilmadi',
}


def dashboard(owner_id: int) -> dict:
    settings = ensure_settings(owner_id)
    today = _owner_day_start(owner_id)
    sent_today = db.one("SELECT COUNT(*) AS n FROM dm_reply_logs WHERE telegram_id=? AND kind='private' AND status='sent' AND sent_at>=?", (owner_id, today))
    group_today = db.one("SELECT COUNT(*) AS n FROM dm_reply_logs WHERE telegram_id=? AND kind='group' AND status='sent' AND sent_at>=?", (owner_id, today))
    queued = db.one("SELECT COUNT(*) AS n FROM dm_outbox WHERE telegram_id=? AND status IN ('queued','sending')", (owner_id,))
    account = db.one('SELECT tg_user_id,tg_username FROM accounts WHERE telegram_id=?', (owner_id,))
    attached = bool(account and personal_userbot_supervisor.is_attached(owner_id))
    return {
        'settings': settings,
        'plan': plan_info(owner_id),
        'dm_health': _dashboard_health(owner_id),
        'mtproto_account': ({'connected': True, 'listener_ready': attached, 'username': account.get('tg_username'), 'user_id': account['tg_user_id']} if account else {'connected': False, 'listener_ready': False}),
        'stats': {
            'private_sent_today': int((sent_today or {}).get('n') or 0),
            'group_sent_today': int((group_today or {}).get('n') or 0),
            'queued': int((queued or {}).get('n') or 0),
        },
    }

def _refund_quota_in_connection(c, row) -> bool:
    """Refund a reserved quota once for a definitely-unsent item."""
    try:
        reserved = int(row['quota_reserved'] or 0)
        day_start = int(row['quota_day_start'] or 0)
        kind = str(row['quota_kind'] or 'private')
        owner_id = int(row['telegram_id'])
    except Exception:
        return False
    if not reserved or not day_start:
        return False
    c.execute("UPDATE dm_quota_usage SET used=CASE WHEN used>0 THEN used-1 ELSE 0 END,updated_at=? WHERE telegram_id=? AND day_start=? AND kind=?",
              (_now(), owner_id, day_start, kind))
    c.execute('UPDATE dm_outbox SET quota_reserved=0 WHERE id=? AND quota_reserved=1', (int(row['id']),))
    return True


def _cancel_queued_private(owner_id: int, reason: str, account_user_id: int | None = None,
                           chat_id: int | None = None) -> int:
    """Cancel only unsent queued items and refund reservations atomically."""
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            sql = "SELECT * FROM dm_outbox WHERE telegram_id=? AND transport='mtproto' AND status='queued'"
            params: list = [int(owner_id)]
            if account_user_id is not None:
                sql += ' AND account_user_id=?'; params.append(int(account_user_id))
            if chat_id is not None:
                sql += ' AND chat_id=?'; params.append(int(chat_id))
            rows = c.execute(sql, tuple(params)).fetchall()
            for row in rows:
                c.execute("UPDATE dm_outbox SET status='cancelled',last_error=?,lease_until=0 WHERE id=? AND status='queued'",
                          (str(reason)[:500], int(row['id'])))
                _refund_quota_in_connection(c, row)
                c.execute("DELETE FROM dm_private_reply_guard WHERE outbox_id=? AND status IN ('queued','sending')", (int(row['id']),))
            c.commit()
            return len(rows)
        except Exception:
            c.rollback(); raise
        finally:
            c.close()


def _finish_private_outbox(item_id: int, status: str, error: str | None = None,
                           refund: bool = False, sent_id: int | None = None) -> dict | None:
    now = _now()
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT * FROM dm_outbox WHERE id=?', (int(item_id),)).fetchone()
            if not row:
                c.rollback(); return None
            if status in {'failed', 'cancelled'} and refund:
                _refund_quota_in_connection(c, row)
            else:
                c.execute('UPDATE dm_outbox SET quota_reserved=0 WHERE id=?', (int(item_id),))
            c.execute("UPDATE dm_outbox SET status=?,last_error=?,sent_at=CASE WHEN ?='sent' THEN ? ELSE sent_at END,sent_message_id=COALESCE(?,sent_message_id),lease_until=0 WHERE id=?",
                      (status, (str(error)[:500] if error else None), status, now, sent_id, int(item_id)))
            if status in {'failed', 'cancelled'}:
                c.execute('DELETE FROM dm_private_reply_guard WHERE outbox_id=?', (int(item_id),))
            elif status in {'sent', 'unknown'}:
                c.execute('UPDATE dm_private_reply_guard SET status=?,updated_at=? WHERE outbox_id=?', (status, now, int(item_id)))
            c.commit()
            return dict(row)
        except Exception:
            c.rollback(); raise
        finally:
            c.close()


def _finish_group_processed(owner_id: int, chat_id: int, message_id: int, status: str,
                            error: str | None = None, refund: bool = False) -> bool:
    now = _now()
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT * FROM dm_group_processed_messages WHERE telegram_id=? AND chat_id=? AND message_id=?',
                            (int(owner_id), int(chat_id), int(message_id))).fetchone()
            if not row:
                c.rollback(); return False
            if refund and int(row['quota_reserved'] or 0) and int(row['quota_day_start'] or 0):
                c.execute("UPDATE dm_quota_usage SET used=CASE WHEN used>0 THEN used-1 ELSE 0 END,updated_at=? WHERE telegram_id=? AND day_start=? AND kind='group'",
                          (now, int(owner_id), int(row['quota_day_start'])))
            c.execute('UPDATE dm_group_processed_messages SET status=?,quota_reserved=0,lease_until=0,last_error=? WHERE id=?',
                      (str(status), str(error)[:500] if error else None, int(row['id'])))
            c.commit(); return True
        except Exception:
            c.rollback(); raise
        finally:
            c.close()


def _cancel_queued_group(owner_id: int, reason: str) -> int:
    rows = db.all_rows("SELECT chat_id,message_id FROM dm_group_processed_messages WHERE telegram_id=? AND status='queued'", (int(owner_id),))
    count = 0
    for row in rows:
        count += int(_finish_group_processed(owner_id, int(row['chat_id']), int(row['message_id']), 'cancelled', reason, refund=True))
    return count


def update_settings(owner_id: int, values: dict) -> dict:
    current = ensure_settings(owner_id)
    allowed = set(DEFAULT_DM)
    unknown = set(values) - allowed
    if unknown:
        raise ValueError('Noma’lum DM sozlamasi: ' + ', '.join(sorted(unknown)))
    clean: dict = {}
    bool_fields = {'personal_enabled', 'personal_reply_to', 'group_reply_enabled', 'group_reply_to',
                   'personal_schedule_enabled', 'personal_greetings_enabled'}
    text_fields = {'personal_text', 'group_reply_text', 'personal_work_reply', 'personal_off_reply', 'personal_greeting_reply'}
    range_fields = {
        'personal_delay_min': (0, 10), 'personal_delay_max': (0, 10),
        'group_delay_min': (0, 10), 'group_delay_max': (0, 10),
        'manual_pause_minutes': (0, 1440), 'group_daily_limit': (0, 5),
    }
    for key, value in values.items():
        if key in bool_fields:
            if not isinstance(value, (bool, int)):
                raise ValueError(f'{key} mantiqiy qiymat bo‘lishi kerak.')
            clean[key] = 1 if bool(value) else 0
        elif key in text_fields:
            text = str(value or '').strip()
            if not text:
                raise ValueError('Javob matni bo‘sh bo‘lmasligi kerak.')
            if len(text) > 4096:
                raise ValueError('Javob matni 4096 belgidan oshmasin.')
            clean[key] = text
        elif key == 'personal_reply_mode':
            mode = str(value or '')
            if mode not in {'first_only', 'every_message'}:
                raise ValueError('Javob tartibi faqat birinchi xabar yoki har bir xabar bo‘lishi mumkin.')
            clean[key] = mode
        elif key == 'personal_schedule_mode':
            mode = str(value or '')
            if mode not in {'every_day', 'weekdays', 'weekends'}:
                raise ValueError('Jadval turi har kuni, ish kunlari yoki dam olish kunlari bo‘lishi kerak.')
            clean[key] = mode
        elif key in {'personal_work_start', 'personal_work_end'}:
            try:
                parsed = dt_time.fromisoformat(str(value))
            except Exception as exc:
                raise ValueError('Vaqt HH:MM formatida bo‘lishi kerak.') from exc
            if parsed.second or parsed.microsecond or parsed.tzinfo:
                raise ValueError('Vaqt HH:MM formatida bo‘lishi kerak.')
            clean[key] = parsed.strftime('%H:%M')
        elif key == 'personal_timezone':
            zone_name = str(value or '').strip()
            try: ZoneInfo(zone_name)
            except Exception as exc: raise ValueError('Vaqt mintaqasi noto‘g‘ri. Masalan: Asia/Tashkent.') from exc
            if len(zone_name) > 64: raise ValueError('Vaqt mintaqasi nomi juda uzun.')
            clean[key] = zone_name
        elif key == 'personal_daily_limit':
            limit = int(value)
            if limit not in (1, 3, 5, 0):
                raise ValueError('Kunlik limit 1, 3, 5 yoki tarif maksimumi bo‘lishi mumkin.')
            cap = int(plan_info(owner_id)['per_chat_daily'])
            if limit not in (0,) and limit > cap:
                raise ValueError(f'Sizning tarifingizda har bir chat uchun maksimum {cap} ta javob mumkin.')
            clean[key] = limit
        elif key in range_fields:
            low, high = range_fields[key]
            number = int(value)
            if not low <= number <= high:
                raise ValueError(f'{key} qiymati {low}–{high} oralig‘ida bo‘lishi kerak.')
            clean[key] = number
        else:
            raise ValueError(f'{key} sozlamasi qo‘llab-quvvatlanmaydi.')

    merged = dict(current)
    merged.update(clean)
    for minimum, maximum in (('personal_delay_min', 'personal_delay_max'), ('group_delay_min', 'group_delay_max')):
        if int(merged[minimum]) > int(merged[maximum]):
            raise ValueError('Kechikishning minimal qiymati maksimal qiymatdan katta bo‘la olmaydi.')

    if clean.get('personal_enabled') and not db.one('SELECT telegram_id FROM accounts WHERE telegram_id=?', (owner_id,)):
        raise ValueError('ACCOUNT_REQUIRED: Avto javob uchun Profil → Telegram akkaunt bo‘limida shaxsiy Telegram akkauntingizni ulang.')
    if clean.get('group_reply_enabled'):
        if not plan_info(owner_id)['group_reply_available']:
            raise ValueError('DM_PLAN_REQUIRED: Guruhdagi avtomatik reply Trial yoki Premium tarifida mavjud.')
        if not db.one('SELECT telegram_id FROM accounts WHERE telegram_id=?', (owner_id,)):
            raise ValueError('ACCOUNT_REQUIRED: Guruhdagi reply uchun Profil bo‘limida Telegram akkauntingizni ulang.')

    if clean:
        assignments = ','.join(f'{k}=?' for k in clean)
        params = tuple(clean.values()) + (_now(), owner_id)
        db.execute(f'UPDATE dm_settings SET {assignments},updated_at=? WHERE telegram_id=?', params)
        if clean.get('personal_enabled') == 0:
            _cancel_queued_private(owner_id, 'Avto javob foydalanuvchi tomonidan o‘chirildi.')
        if clean.get('group_reply_enabled') == 0:
            _cancel_queued_group(owner_id, 'Guruhdagi avtomatik reply foydalanuvchi tomonidan o‘chirildi.')
    return ensure_settings(owner_id)


def update_chat_state(owner_id: int, account_user_id: int, chat_id: int, action: str, minutes: int = 60) -> dict:
    if action not in {'pause', 'resume', 'operator', 'exclude', 'include'}:
        raise ValueError('Noma’lum suhbat amali.')
    linked = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (int(owner_id),))
    if not linked or int(linked['tg_user_id']) != int(account_user_id):
        raise ValueError('Ulangan Telegram akkaunti topilmadi.')
    now = _now()
    if action == 'exclude': state, until, manual = 'excluded', 0, 0
    elif action == 'operator': state, until, manual = 'operator', 0, 0
    elif action == 'pause': state, until, manual = 'paused', now + max(1, min(10080, int(minutes))) * 60, 0
    else: state, until, manual = 'active', 0, 0
    db.execute('''INSERT INTO dm_chat_states(telegram_id,account_user_id,chat_id,state,paused_until,manual_pause_until,updated_at)
                  VALUES(?,?,?,?,?,?,?) ON CONFLICT(telegram_id,account_user_id,chat_id) DO UPDATE SET
                  state=excluded.state,paused_until=excluded.paused_until,
                  manual_pause_until=excluded.manual_pause_until,updated_at=excluded.updated_at''',
               (owner_id, account_user_id, chat_id, state, until, manual, now))
    if action in {'pause', 'operator', 'exclude'}:
        _cancel_queued_private(owner_id, 'Suhbat holati sabab javob bekor qilindi.', account_user_id, chat_id)
    elif action in {'resume', 'include'}:
        db.execute("DELETE FROM dm_private_reply_guard WHERE telegram_id=? AND account_user_id=? AND chat_id=? AND status NOT IN ('queued','sending')",
                   (owner_id, account_user_id, chat_id))
    return db.one('SELECT * FROM dm_chat_states WHERE telegram_id=? AND account_user_id=? AND chat_id=?',
                  (owner_id, account_user_id, chat_id)) or {}


def _is_auto_outgoing(owner_id: int, account_user_id: int, chat_id: int, message_id: int, body: str = '') -> bool:
    recent = _now() - 120
    return bool(db.one('''SELECT id FROM dm_outbox WHERE telegram_id=? AND account_user_id=? AND chat_id=?
                          AND transport='mtproto' AND ((sent_message_id=? AND status='sent') OR
                               (status IN ('queued','sending','unknown') AND text=? AND created_at>=?)) LIMIT 1''',
                       (owner_id, account_user_id, chat_id, message_id, body, recent)))


def _mark_manual_pause(owner_id: int, account_user_id: int, chat_id: int, minutes: int):
    now = _now(); until = now + max(0, int(minutes)) * 60
    db.execute('''INSERT INTO dm_chat_states(telegram_id,account_user_id,chat_id,state,manual_pause_until,updated_at)
                  VALUES(?,?,?,'active',?,?) ON CONFLICT(telegram_id,account_user_id,chat_id)
                  DO UPDATE SET manual_pause_until=CASE
                    WHEN dm_chat_states.state IN ('operator','excluded') THEN dm_chat_states.manual_pause_until
                    ELSE excluded.manual_pause_until END, updated_at=excluded.updated_at''',
               (owner_id, account_user_id, chat_id, until, now))
    if minutes > 0:
        _cancel_queued_private(owner_id, 'Operator qo‘lda javob berdi; avtomatik javob pauzaga tushdi.', account_user_id, chat_id)


def enqueue_userbot_private_message(owner_id: int, event, sender=None) -> dict:
    # Queue an incoming private message from the owner's Telethon user session.
    now = _now()
    account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (int(owner_id),))
    if not account:
        _record_dm_health(owner_id, 'incoming', 'mtproto_missing')
        return {'queued': False, 'reason': 'mtproto_missing'}
    account_user_id = int(account['tg_user_id'])
    message = getattr(event, 'message', None)
    if not message or not bool(getattr(event, 'is_private', False)):
        _record_dm_health(owner_id, 'incoming', 'private_only')
        return {'queued': False, 'reason': 'private_only'}
    chat_id = int(getattr(event, 'chat_id', 0) or 0)
    message_id = int(getattr(message, 'id', 0) or 0)
    sender_id = int(getattr(event, 'sender_id', 0) or 0)
    sender = sender if sender is not None else getattr(event, 'sender', None)
    if not chat_id or not message_id or not sender_id:
        _record_dm_health(owner_id, 'incoming', 'incomplete_message')
        return {'queued': False, 'reason': 'incomplete_message'}
    if sender_id == account_user_id or bool(getattr(sender, 'bot', False)):
        _record_dm_health(owner_id, 'incoming', 'outgoing_or_bot')
        return {'queued': False, 'reason': 'outgoing_or_bot'}
    settings = ensure_settings(owner_id)
    if not bool(settings.get('personal_enabled')):
        _record_dm_health(owner_id, 'incoming', 'personal_disabled')
        return {'queued': False, 'reason': 'personal_disabled'}
    state = db.one('SELECT * FROM dm_chat_states WHERE telegram_id=? AND account_user_id=? AND chat_id=?',
                   (owner_id, account_user_id, chat_id))
    if state and (state['state'] in ('operator','excluded')
                  or (state['state']=='paused' and int(state['paused_until'] or 0)>now)
                  or int(state['manual_pause_until'] or 0)>now):
        _record_dm_health(owner_id, 'incoming', 'chat_paused')
        return {'queued': False, 'reason': 'chat_paused'}
    if state and state['state']=='paused' and int(state['paused_until'] or 0)<=now:
        db.execute("UPDATE dm_chat_states SET state='active',paused_until=0,updated_at=? WHERE telegram_id=? AND account_user_id=? AND chat_id=?",
                   (now, owner_id, account_user_id, chat_id))
    incoming = str(getattr(event, 'raw_text', '') or '').strip()
    body, rule_id, reason = select_personal_reply(owner_id, incoming, settings, now)
    if not body:
        _record_dm_health(owner_id, 'incoming', reason)
        return {'queued': False, 'reason': reason}
    plan = plan_info(owner_id, now)
    # 0 explicitly means unlimited per chat. The plan-wide daily quota remains
    # enforced below, so this cannot bypass the account's global daily allowance.
    configured = int(settings.get('personal_daily_limit') if settings.get('personal_daily_limit') is not None else 0)
    effective = None if configured == 0 else min(configured, int(plan['per_chat_daily']))
    dmin, dmax = int(settings['personal_delay_min']), int(settings['personal_delay_max'])
    delay = random.randint(dmin, dmax) if dmax >= dmin else dmin
    reply_to = message_id if bool(settings.get('personal_reply_to')) else None
    day = _owner_day_start(owner_id, now)
    idem = f'mtproto:{owner_id}:{account_user_id}:{chat_id}:{message_id}:private'
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            duplicate = c.execute("SELECT id FROM dm_processed_messages WHERE telegram_id=? AND account_user_id=? AND chat_id=? AND message_id=? AND event_kind='private' LIMIT 1",
                                  (owner_id, account_user_id, chat_id, message_id)).fetchone()
            if duplicate:
                c.rollback(); _record_dm_health(owner_id, 'incoming', 'duplicate')
                return {'queued': False, 'reason': 'duplicate'}
            c.execute("INSERT INTO dm_processed_messages(telegram_id,account_user_id,chat_id,message_id,event_kind,created_at) VALUES(?,?,?,?,?,?)",
                      (owner_id, account_user_id, chat_id, message_id, 'private', now))
            if str(settings.get('personal_reply_mode') or 'first_only') == 'first_only':
                guard = c.execute('SELECT status,updated_at FROM dm_private_reply_guard WHERE telegram_id=? AND account_user_id=? AND chat_id=?',
                                  (owner_id, account_user_id, chat_id)).fetchone()
                if guard:
                    guard_status = str(guard['status'] or '')
                    quiet_for = max(0, now - int(guard['updated_at'] or 0))
                    # In-flight or uncertain deliveries are never unlocked by a
                    # timer: doing so could create a duplicate after FloodWait/restart.
                    still_pending = guard_status in {'queued', 'sending'}
                    still_same_conversation = quiet_for < FIRST_REPLY_REOPEN_SECONDS
                    if still_pending or still_same_conversation:
                        c.execute('UPDATE dm_private_reply_guard SET updated_at=? WHERE telegram_id=? AND account_user_id=? AND chat_id=?',
                                  (now, owner_id, account_user_id, chat_id))
                        c.commit(); _record_dm_health(owner_id, 'incoming', 'first_reply_already_handled')
                        return {'queued': False, 'reason': 'first_reply_already_handled'}
                    c.execute('DELETE FROM dm_private_reply_guard WHERE telegram_id=? AND account_user_id=? AND chat_id=?',
                              (owner_id, account_user_id, chat_id))
            per_chat = c.execute("SELECT COUNT(*) FROM dm_outbox WHERE telegram_id=? AND account_user_id=? AND chat_id=? AND transport='mtproto' AND created_at>=? AND status IN ('queued','sending','sent','unknown')",
                                 (owner_id, account_user_id, chat_id, day)).fetchone()[0]
            if effective is not None and int(per_chat) >= effective:
                c.commit(); _record_dm_health(owner_id, 'incoming', 'personal_daily_limit')
                return {'queued': False, 'reason': 'personal_daily_limit'}
            if not _reserve_global_quota(c, owner_id, 'private', day, int(plan['daily_total']), now):
                c.commit(); _record_dm_health(owner_id, 'incoming', 'personal_plan_daily_quota')
                return {'queued': False, 'reason': 'personal_plan_daily_quota'}
            queued = c.execute('''INSERT INTO dm_outbox(telegram_id,account_user_id,transport_ref,transport,chat_id,source_message_id,
                         reply_to_message_id,text,send_at,status,attempts,created_at,rule_id,idempotency_key,
                         quota_day_start,quota_kind,quota_reserved,lease_until)
                         VALUES(?,?,?,?,?,?,?,?,?,'queued',0,?,?,?,?,?,1,0)''',
                      (owner_id, account_user_id, 'mtproto', 'mtproto', chat_id, message_id, reply_to,
                       body, now + delay, now, rule_id, idem, day, 'private'))
            outbox_id = int(queued.lastrowid)
            if str(settings.get('personal_reply_mode') or 'first_only') == 'first_only':
                c.execute('''INSERT INTO dm_private_reply_guard(telegram_id,account_user_id,chat_id,outbox_id,source_message_id,status,updated_at)
                             VALUES(?,?,?,?,?,'queued',?)
                             ON CONFLICT(telegram_id,account_user_id,chat_id) DO UPDATE SET
                               outbox_id=excluded.outbox_id,source_message_id=excluded.source_message_id,
                               status='queued',updated_at=excluded.updated_at''',
                          (owner_id, account_user_id, chat_id, outbox_id, message_id, now))
            c.commit()
        except Exception:
            c.rollback(); raise
        finally:
            c.close()
    _record_dm_health(owner_id, 'queued', f'queued:{reason}')
    return {'queued': True, 'delay': delay, 'reason': 'queued', 'rule_id': rule_id}


class PersonalDMUserbotSupervisor:
    # Attach incoming private-message listeners to the authorized Telethon account.
    def __init__(self):
        self._stop = asyncio.Event(); self._attached = {}; self._sync_lock = asyncio.Lock(); self._retry_after = {}; self._failures = {}

    def is_attached(self, owner_id: int) -> bool:
        item = self._attached.get(int(owner_id))
        return bool(item and getattr(item[0], 'is_connected', lambda: False)())

    async def sync(self, owner_id: int):
        owner_id = int(owner_id); settings = ensure_settings(owner_id)
        account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (owner_id,))
        if not settings.get('personal_enabled') or not account:
            await self.detach(owner_id); return False
        async with self._sync_lock:
            client = await client_pool.get(owner_id)
            old = self._attached.get(owner_id)
            if old and old[0] is client and client.is_connected(): return True
            if old:
                try: old[0].remove_event_handler(old[1]); old[0].remove_event_handler(old[2])
                except Exception: pass
            async def incoming(event, oid=owner_id):
                try:
                    try: sender = await event.get_sender()
                    except Exception: sender = getattr(event, 'sender', None)
                    if getattr(sender, 'bot', False):
                        _record_dm_health(oid, 'incoming', 'outgoing_or_bot'); return
                    result = enqueue_userbot_private_message(oid, event, sender=sender)
                    if not result.get('queued'):
                        log.debug('Userbot DM ignored owner=%s reason=%s', oid, result.get('reason'))
                except Exception as exc:
                    _record_dm_health(oid, 'failed', 'incoming_handler_failed', f'{type(exc).__name__}: {str(exc)[:300]}')
                    log.exception('Userbot private DM handler failed owner=%s', oid)
            async def outgoing(event, oid=owner_id):
                try:
                    account_now = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (oid,))
                    if not account_now: return
                    acc_id = int(account_now['tg_user_id']); cid = int(event.chat_id or 0); mid = int(event.id or 0)
                    if cid and mid and not _is_auto_outgoing(oid, acc_id, cid, mid, str(event.raw_text or '')):
                        settings_now = ensure_settings(oid)
                        _mark_manual_pause(oid, acc_id, cid, int(settings_now.get('manual_pause_minutes', 30)))
                except Exception:
                    log.exception('Userbot manual outgoing detector failed owner=%s', oid)
            client.add_event_handler(incoming, events.NewMessage(incoming=True, func=lambda e: bool(getattr(e, 'is_private', False))))
            client.add_event_handler(outgoing, events.NewMessage(outgoing=True, func=lambda e: bool(getattr(e, 'is_private', False))))
            self._attached[owner_id] = (client, incoming, outgoing)
            self._retry_after.pop(owner_id, None); self._failures.pop(owner_id, None)
            _record_dm_health(owner_id, 'connection', 'mtproto_userbot_ready')
            return True

    async def detach(self, owner_id: int):
        item = self._attached.pop(int(owner_id), None)
        if item:
            try: item[0].remove_event_handler(item[1]); item[0].remove_event_handler(item[2])
            except Exception: pass

    async def run(self):
        while not self._stop.is_set():
            rows = db.all_rows('''SELECT s.telegram_id FROM dm_settings s JOIN accounts a ON a.telegram_id=s.telegram_id
                                 WHERE s.personal_enabled=1''')
            enabled = {int(x['telegram_id']) for x in rows}
            for oid in list(self._attached):
                if oid not in enabled: await self.detach(oid)
            for oid in enabled:
                if int(self._retry_after.get(oid, 0)) > _now():
                    continue
                try: await self.sync(oid)
                except Exception as exc:
                    failures = int(self._failures.get(oid, 0)) + 1
                    self._failures[oid] = failures
                    self._retry_after[oid] = _now() + min(300, 3 * (2 ** min(failures - 1, 6)))
                    _record_dm_health(oid, 'failed', 'userbot_listener_failed', f'{type(exc).__name__}: {str(exc)[:300]}')
                    db.create_notification(oid, 'dm', 'DM userbot ulanmagan',
                        f'Telegram akkaunt kuzatuvchisi ishga tushmadi: {type(exc).__name__}: {str(exc)[:180]}',
                        dedupe_key=f'dm-userbot-listener:{oid}:{_owner_day_start(oid)}')
            try: await asyncio.wait_for(self._stop.wait(), timeout=3)
            except asyncio.TimeoutError: pass

    async def stop(self):
        self._stop.set()
        for oid in list(self._attached): await self.detach(oid)


personal_userbot_supervisor = PersonalDMUserbotSupervisor()

def recent_logs(owner_id: int, limit: int = 20) -> list[dict]:
    return db.all_rows('''SELECT kind,chat_id,source_message_id,sender_id,sent_message_id,
                          reply_text,status,error,created_at,sent_at
                          FROM dm_reply_logs WHERE telegram_id=? ORDER BY created_at DESC LIMIT ?''',
                       (owner_id, max(1, min(100, limit))))


def recent_chats(owner_id: int, limit: int = 30) -> list[dict]:
    rows = db.all_rows('''SELECT l.account_user_id,l.chat_id,MAX(l.created_at) AS last_activity,
                          SUM(CASE WHEN l.status='sent' THEN 1 ELSE 0 END) AS sent_count,
                          (SELECT l2.status FROM dm_reply_logs l2 WHERE l2.telegram_id=l.telegram_id
                           AND l2.account_user_id=l.account_user_id AND l2.chat_id=l.chat_id
                           ORDER BY l2.created_at DESC,l2.id DESC LIMIT 1) AS last_status,
                          s.state,s.paused_until,s.manual_pause_until
                          FROM dm_reply_logs l LEFT JOIN dm_chat_states s
                          ON s.telegram_id=l.telegram_id AND s.account_user_id=l.account_user_id AND s.chat_id=l.chat_id
                          WHERE l.telegram_id=? GROUP BY l.account_user_id,l.chat_id
                          ORDER BY last_activity DESC LIMIT ?''', (owner_id, max(1, min(100, limit))))
    return rows


def recover_stale_sending_items(now: int | None = None) -> dict:
    """Close expired sending leases as unknown; never replay a possibly sent message."""
    current = int(now or _now())
    detail = 'Yuborish lease muddati tugadi; Telegram qabul qilgan bo‘lishi mumkin, dublikatdan saqlanish uchun qayta yuborilmadi.'
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            private_count = c.execute("UPDATE dm_outbox SET status='unknown',quota_reserved=0,lease_until=0,last_error=? WHERE status='sending' AND lease_until>0 AND lease_until<=?", (detail, current)).rowcount
            c.execute("UPDATE dm_private_reply_guard SET status='unknown',updated_at=? WHERE status='sending' AND outbox_id IN (SELECT id FROM dm_outbox WHERE status='unknown')", (current,))
            group_count = c.execute("UPDATE dm_group_processed_messages SET status='unknown',quota_reserved=0,lease_until=0,last_error=? WHERE status='sending' AND lease_until>0 AND lease_until<=?", (detail, current)).rowcount
            c.commit()
            return {'private': int(private_count), 'group': int(group_count)}
        except Exception:
            c.rollback(); raise
        finally:
            c.close()


async def resilient_worker(worker_factory, stop_event: asyncio.Event, worker_name: str, retry_delay: float = 2.0):
    """Keep a background DM worker alive after an unexpected iteration error."""
    while not stop_event.is_set():
        try:
            await worker_factory()
            if stop_event.is_set():
                return
            log.error('%s returned while stop was not requested; restarting.', worker_name)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception('%s crashed unexpectedly; it will restart after a short pause.', worker_name)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=max(0.25, float(retry_delay)))
        except asyncio.TimeoutError:
            pass


async def outbox_worker(bot, stop_event: asyncio.Event):
    """Durable MTProto outbox. Claims are atomic; uncertain sends are never replayed."""
    while not stop_event.is_set():
        recover_stale_sending_items()
        now = _now()
        rows = db.all_rows("SELECT id FROM dm_outbox WHERE status='queued' AND send_at<=? ORDER BY send_at,id LIMIT 20", (now,))
        for row in rows:
            if stop_event.is_set():
                break
            item_id = int(row['id'])
            claimed = db.execute_changes(
                "UPDATE dm_outbox SET status='sending',attempts=attempts+1,lease_until=?,last_error=NULL WHERE id=? AND status='queued' AND send_at<=?",
                (now + 180, item_id, now),
            )
            if not claimed:
                continue
            db.execute("UPDATE dm_private_reply_guard SET status='sending',updated_at=? WHERE outbox_id=? AND status='queued'", (now, item_id))
            current = db.one('SELECT * FROM dm_outbox WHERE id=?', (item_id,))
            if not current or current['status'] != 'sending':
                continue
            owner = int(current['telegram_id'])
            settings = ensure_settings(owner)
            account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (owner,))
            state = db.one('SELECT * FROM dm_chat_states WHERE telegram_id=? AND account_user_id=? AND chat_id=?',
                           (owner, current['account_user_id'], current['chat_id']))
            fresh_now = _now()
            blocked = (not settings['personal_enabled'] or current['transport'] != 'mtproto' or not account
                       or int(account['tg_user_id']) != int(current['account_user_id'])
                       or (state and (state['state'] in ('operator','excluded')
                           or (state['state'] == 'paused' and int(state['paused_until'] or 0) > fresh_now)
                           or int(state['manual_pause_until'] or 0) > fresh_now)))
            if blocked:
                detail = 'Yuborishdan oldin avto-javob, akkaunt yoki suhbat holati o‘zgardi.'
                _finish_private_outbox(item_id, 'cancelled', detail, refund=True)
                _record_dm_health(owner, 'failed', 'outbox_blocked', detail)
                db.create_notification(owner, 'dm', 'DM javobi bekor qilindi',
                    f"Chat {int(current['chat_id'])}: {detail}", dedupe_key=f'dm-send-cancelled:{item_id}')
                continue
            cooldown_row = db.one('SELECT send_cooldown_until FROM dm_settings WHERE telegram_id=?', (owner,)) or {}
            cooldown_until = int(cooldown_row.get('send_cooldown_until') or 0)
            if cooldown_until > fresh_now:
                db.execute("UPDATE dm_outbox SET status='queued',attempts=MAX(0,attempts-1),send_at=?,lease_until=0 WHERE id=? AND status='sending'", (cooldown_until, item_id))
                continue
            if cooldown_until:
                db.execute('UPDATE dm_settings SET send_cooldown_until=0,group_cooldown_until=0 WHERE telegram_id=? AND send_cooldown_until<=?', (owner, fresh_now))
            try:
                client = await client_pool.get(owner)
                if not client.is_connected():
                    raise RuntimeError('Telegram userbot sessiyasi faol emas. Profil → Telegram akkaunt orqali qayta ulang.')
                sent = await client.send_message(int(current['chat_id']), str(current['text']),
                    reply_to=int(current['reply_to_message_id']) if current['reply_to_message_id'] else None)
            except Exception as exc:
                name = type(exc).__name__.lower()
                seconds = getattr(exc, 'seconds', None) or getattr(exc, 'retry_after', None)
                is_server_wait = ('floodwait' in name or 'slowmodewait' in name)
                is_uncertain = any(x in name for x in ('network', 'timeout', 'server', 'connectionreset', 'disconnected'))
                attempts = int(current['attempts'] or 1)
                error = f'{type(exc).__name__}: {str(exc)[:500]}'
                if seconds and is_server_wait:
                    # Respect Telegram's complete account-wide penalty window.
                    wait = max(1, int(seconds))
                    until = _now() + wait
                    db.execute('UPDATE dm_settings SET send_cooldown_until=MAX(send_cooldown_until,?),updated_at=? WHERE telegram_id=?', (until, _now(), owner))
                    db.execute("UPDATE dm_outbox SET status='queued',attempts=MAX(0,attempts-1),send_at=?,lease_until=0,last_error=? WHERE id=? AND status='sending'",
                               (until, error, item_id))
                    _record_dm_health(owner, 'failed', 'send_retry_wait', error)
                    continue
                if seconds and attempts < 4:
                    wait = max(1, int(seconds))
                    db.execute("UPDATE dm_outbox SET status='queued',send_at=?,lease_until=0,last_error=? WHERE id=? AND status='sending'",
                               (_now() + wait, error, item_id))
                    _record_dm_health(owner, 'failed', 'send_retry_wait', error)
                    continue
                status = 'unknown' if is_uncertain else 'failed'
                _finish_private_outbox(item_id, status, error, refund=(status == 'failed'))
                db.execute("""INSERT INTO dm_reply_logs(telegram_id,account_user_id,kind,chat_id,source_message_id,sender_id,
                           reply_text,status,error,created_at) VALUES(?,?,'private',?,?,?,?,?,?,?)""",
                    (owner, current['account_user_id'], current['chat_id'], current['source_message_id'], current['chat_id'],
                     current['text'], status, error, current['created_at']))
                _record_dm_health(owner, 'failed', 'send_unknown' if is_uncertain else 'send_failed', error)
                db.create_notification(owner, 'dm', 'DM avtomatik javobi yuborilmadi',
                    f"Chat {int(current['chat_id'])}: {error[:220]}", dedupe_key=f'dm-send-failed:{item_id}')
                log.warning('DM private reply failed owner=%s account=%s type=%s', owner, current['account_user_id'], type(exc).__name__)
                continue
            sent_id = int(getattr(sent, 'id', 0) or getattr(sent, 'message_id', 0) or 0)
            sent_at = _now()
            try:
                with db._lock:
                    c = db._conn()
                    try:
                        c.execute('BEGIN IMMEDIATE')
                        changed = c.execute("UPDATE dm_outbox SET status='sent',sent_at=?,sent_message_id=?,last_error=NULL,quota_reserved=0,lease_until=0 WHERE id=? AND status='sending'",
                                            (sent_at, sent_id, item_id)).rowcount
                        if not changed:
                            raise RuntimeError('Outbox item status changed after Telegram accepted the message.')
                        c.execute("UPDATE dm_private_reply_guard SET status='sent',updated_at=? WHERE outbox_id=?", (sent_at, item_id))
                        c.execute("""INSERT INTO dm_reply_logs(telegram_id,account_user_id,kind,chat_id,source_message_id,sender_id,
                                   sent_message_id,reply_text,status,created_at,sent_at) VALUES(?,?,'private',?,?,?,?,?,'sent',?,?)""",
                            (owner, current['account_user_id'], current['chat_id'], current['source_message_id'], current['chat_id'],
                             sent_id, current['text'], current['created_at'], sent_at))
                        c.commit()
                    except Exception:
                        c.rollback()
                        raise
                    finally:
                        c.close()
                _record_dm_health(owner, 'sent', 'sent', now=sent_at)
            except Exception:
                log.exception('Telegram accepted DM reply but local confirmation failed; no retry is allowed')
                try:
                    detail = 'Telegram yuborishni tasdiqladi, lekin mahalliy tarixni saqlashda xato yuz berdi.'
                    _finish_private_outbox(item_id, 'unknown', detail, refund=False, sent_id=sent_id)
                    _record_dm_health(owner, 'failed', 'local_confirmation_failed', detail)
                except Exception:
                    pass
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=0.35 if rows else 0.8)
        except asyncio.TimeoutError:
            pass

async def group_outbox_worker(stop_event: asyncio.Event):
    """Durable group-reply sender; FloodWait is persisted and honored in full."""
    while not stop_event.is_set():
        recover_stale_sending_items()
        now = _now()
        rows = db.all_rows("SELECT id FROM dm_group_processed_messages WHERE status='queued' AND send_at<=? ORDER BY send_at,id LIMIT 20", (now,))
        for item in rows:
            if stop_event.is_set():
                break
            item_id = int(item['id'])
            claimed = db.execute_changes("UPDATE dm_group_processed_messages SET status='sending',attempts=attempts+1,lease_until=?,last_error=NULL WHERE id=? AND status='queued' AND send_at<=?", (now + 180, item_id, now))
            if not claimed:
                continue
            current = db.one('SELECT * FROM dm_group_processed_messages WHERE id=?', (item_id,))
            if not current or current['status'] != 'sending':
                continue
            owner = int(current['telegram_id'])
            settings = ensure_settings(owner)
            account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (owner,))
            cooldown = int(settings.get('send_cooldown_until') or 0)
            now2 = _now()
            if cooldown > now2:
                db.execute("UPDATE dm_group_processed_messages SET status='queued',attempts=MAX(0,attempts-1),send_at=?,lease_until=0,last_error='Telegram account cooldown' WHERE id=? AND status='sending'", (cooldown, item_id))
                continue
            if not settings['group_reply_enabled'] or not account or int(account['tg_user_id']) != int(current['account_user_id']):
                _finish_group_processed(owner, int(current['chat_id']), int(current['message_id']), 'cancelled',
                                        'Guruh reply o‘chirildi yoki akkaunt o‘zgardi.', refund=True)
                continue
            try:
                client = await client_pool.get(owner)
                if not client.is_connected():
                    raise RuntimeError('Telegram userbot sessiyasi faol emas.')
                sent = await client.send_message(int(current['chat_id']), str(current['reply_text']),
                    reply_to=int(current['reply_to_message_id']) if current['reply_to_message_id'] else None)
            except Exception as exc:
                name = type(exc).__name__.lower()
                seconds = getattr(exc, 'seconds', None) or getattr(exc, 'retry_after', None)
                error = f'{type(exc).__name__}: {str(exc)[:500]}'
                if seconds and ('floodwait' in name or 'slowmodewait' in name):
                    wait = max(1, int(seconds))
                    until = _now() + wait
                    db.execute('UPDATE dm_settings SET send_cooldown_until=MAX(send_cooldown_until,?),group_cooldown_until=MAX(group_cooldown_until,?),updated_at=? WHERE telegram_id=?',
                               (until, until, _now(), owner))
                    db.execute("UPDATE dm_group_processed_messages SET status='queued',attempts=MAX(0,attempts-1),send_at=?,lease_until=0,last_error=? WHERE id=? AND status='sending'",
                               (until, error, item_id))
                    _record_dm_health(owner, 'failed', 'group_floodwait', error)
                    continue
                uncertain = any(x in name for x in ('network','timeout','server','connectionreset','disconnected'))
                status = 'unknown' if uncertain else 'failed'
                _finish_group_processed(owner, int(current['chat_id']), int(current['message_id']), status,
                                        error, refund=(status == 'failed'))
                if status == 'failed':
                    db.create_notification(owner, 'dm', 'DM guruh javobi yuborilmadi', error,
                                           dedupe_key=f'dm-group-send-failed:{item_id}')
                _record_dm_health(owner, 'failed', 'group_send_unknown' if uncertain else 'group_send_failed', error)
                db.execute("""INSERT INTO dm_reply_logs(telegram_id,account_user_id,kind,chat_id,source_message_id,sender_id,
                               reply_text,status,error,created_at) VALUES(?,?,'group',?,?,?,?,?,?,?)""",
                           (owner, current['account_user_id'], current['chat_id'], current['message_id'], current['sender_id'],
                            current['reply_text'], status, error, current['created_at']))
                continue
            sent_id = int(getattr(sent, 'id', 0) or 0)
            sent_at = _now()
            with db._lock:
                c = db._conn()
                try:
                    c.execute('BEGIN IMMEDIATE')
                    changed = c.execute("UPDATE dm_group_processed_messages SET status='sent',quota_reserved=0,lease_until=0,sent_message_id=?,last_error=NULL WHERE id=? AND status='sending'",
                                        (sent_id, item_id)).rowcount
                    if not changed:
                        raise RuntimeError('Group outbox item changed after Telegram accepted the reply.')
                    c.execute("""INSERT INTO dm_reply_logs(telegram_id,account_user_id,kind,chat_id,source_message_id,sender_id,
                                   sent_message_id,reply_text,status,created_at,sent_at) VALUES(?,?,'group',?,?,?,?,?,'sent',?,?)""",
                              (owner, current['account_user_id'], current['chat_id'], current['message_id'], current['sender_id'],
                               sent_id, current['reply_text'], current['created_at'], sent_at))
                    c.commit()
                except Exception as commit_exc:
                    c.rollback()
                    commit_error = f'{type(commit_exc).__name__}: {str(commit_exc)[:400]}'
                    log.exception('Telegram accepted group reply but local status could not be committed')
                else:
                    commit_error = None
                finally:
                    c.close()
            if commit_error:
                # Telegram may already have accepted the message. Mark unknown;
                # never replay it automatically and risk a duplicate reply.
                try:
                    _finish_group_processed(owner, int(current['chat_id']), int(current['message_id']),
                                            'unknown', 'Telegram qabul qilgan bo‘lishi mumkin, lekin lokal tasdiq yozilmadi: ' + commit_error, refund=False)
                    _record_dm_health(owner, 'failed', 'group_local_confirmation_failed', commit_error)
                except Exception:
                    log.exception('Could not mark group reply as unknown after local confirmation failure')
                continue
            _record_dm_health(owner, 'sent', 'sent', now=sent_at)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=0.4 if rows else 0.9)
        except asyncio.TimeoutError:
            pass


class GroupReplySupervisor:
    def __init__(self):
        self._stop = asyncio.Event()
        self._attached: dict[int, tuple[object, object]] = {}
        self._cooldown_until: dict[int, int] = {}
        self._sync_lock = asyncio.Lock()

    async def _detach(self, owner_id: int):
        item = self._attached.pop(int(owner_id), None)
        if item:
            try:
                item[0].remove_event_handler(item[1])
            except Exception:
                pass

    async def stop(self):
        self._stop.set()
        for owner_id in list(self._attached):
            await self._detach(owner_id)

    async def run(self):
        while not self._stop.is_set():
            owners = db.all_rows("""SELECT s.telegram_id FROM dm_settings s
                                    JOIN accounts a ON a.telegram_id=s.telegram_id
                                    WHERE s.group_reply_enabled=1""")
            enabled = {int(row['telegram_id']) for row in owners}
            for owner_id in list(self._attached):
                if owner_id not in enabled:
                    await self._detach(owner_id)
            async with self._sync_lock:
                for owner_id in enabled:
                    if self._stop.is_set():
                        break
                    try:
                        client = await client_pool.get(owner_id)
                        old = self._attached.get(owner_id)
                        if old and old[0] is client and client.is_connected():
                            continue
                        if old:
                            await self._detach(owner_id)
                        async def on_group_reply(event, oid=owner_id, attached_client=client):
                            await self._handle_group_reply(oid, attached_client, event)
                        client.add_event_handler(on_group_reply, events.NewMessage(incoming=True))
                        self._attached[owner_id] = (client, on_group_reply)
                    except Exception as exc:
                        log.info('DM group listener not ready for owner=%s (%s)', owner_id, type(exc).__name__)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=4)
            except asyncio.TimeoutError:
                pass

    def _reject(self, owner_id: int, reason: str, detail: str, *, notify: bool = False) -> None:
        now = _now()
        _record_dm_health(owner_id, 'incoming', reason, detail if notify else None, now=now)
        if notify:
            db.create_notification(
                int(owner_id), 'dm', 'DM guruh javobi to‘xtadi', detail,
                dedupe_key=f'dm-group-block:{int(owner_id)}:{reason}:{_owner_day_start(owner_id, now)}',
                created_at=now,
            )

    async def _handle_group_reply(self, owner_id: int, client, event):
        """Validate a reply to the owner's group message and persist it to group outbox."""
        chat_id = int(getattr(event, 'chat_id', 0) or 0)
        message_id = int(getattr(event, 'id', 0) or 0)
        sender_id = int(getattr(event, 'sender_id', 0) or 0)
        now = _now()
        try:
            settings = ensure_settings(owner_id)
            if not settings['group_reply_enabled']:
                return
            if not chat_id or not message_id or not sender_id:
                self._reject(owner_id, 'incomplete_message', 'Guruh update ichida chat, xabar yoki jo‘natuvchi ID topilmadi.')
                return
            cooldown = int(settings.get('send_cooldown_until') or 0)
            if cooldown > now:
                self._reject(owner_id, 'group_floodwait_cooldown', f'Telegram cheklovi tugashiga {cooldown-now} soniya qoldi.')
                return
            plan = plan_info(owner_id, now)
            if not plan['group_reply_available']:
                self._reject(owner_id, 'group_reply_premium_required', 'Guruh reply imkoniyati Trial yoki Premium tarifida mavjud.', notify=True)
                return
            chat = await event.get_chat()
            is_group = bool(getattr(event, 'is_group', False) or getattr(chat, 'megagroup', False))
            account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (owner_id,))
            if not account:
                self._reject(owner_id, 'mtproto_missing', 'Guruh reply uchun Profil bo‘limida shaxsiy Telegram akkauntini ulash kerak.', notify=True)
                return
            own_user_id = int(account['tg_user_id'])
            sender = await event.get_sender()
            original = await event.get_reply_message()
            gate = group_dm_decision(
                private_chat=bool(getattr(event, 'is_private', False)),
                group_chat=is_group,
                broadcast=bool(getattr(chat, 'broadcast', False)),
                sender_is_bot=bool(not sender or getattr(sender, 'bot', False) or getattr(sender, 'is_self', False)),
                sender_is_owner=(sender_id == own_user_id),
                reply_target_is_owner=bool(original and int(getattr(original, 'sender_id', 0) or 0) == own_user_id),
            )
            if not gate['allowed']:
                self._reject(owner_id, str(gate['reason']), {
                    'not_supported_group': 'Guruh reply faqat guruh yoki superguruh ichidagi replylarda ishlaydi.',
                    'bot_sender': 'Boshqa bot yuborgan xabar e’tiborga olinmadi.',
                    'outgoing_message': 'Ulangan akkauntning o‘z xabari javob manbai sifatida ishlatilmaydi.',
                    'not_reply_to_own': 'Xabar ulangan akkauntning o‘z xabariga reply qilinmagan.',
                }.get(str(gate['reason']), 'Guruh reply shartlari bajarilmadi.'))
                return

            body = str(settings.get('group_reply_text') or '').strip()
            if not body:
                self._reject(owner_id, 'empty_reply', 'Guruh uchun javob matni bo‘sh. DM sozlamasidan matn kiriting.', notify=True)
                return
            day_start = _owner_day_start(owner_id, now)
            limit = int(settings['group_daily_limit'])
            minimum = int(settings['group_delay_min'])
            maximum = int(settings['group_delay_max'])
            delay = random.randint(minimum, maximum) if maximum >= minimum else minimum
            with db._lock:
                c = db._conn()
                try:
                    c.execute('BEGIN IMMEDIATE')
                    duplicate = c.execute('SELECT id FROM dm_group_processed_messages WHERE telegram_id=? AND chat_id=? AND message_id=? LIMIT 1',
                                          (owner_id, chat_id, message_id)).fetchone()
                    if duplicate:
                        c.rollback()
                        self._reject(owner_id, 'duplicate', 'Bir xil guruh xabari avval ko‘rib chiqilgan; takroriy javob to‘xtatildi.')
                        return
                    if limit:
                        count = c.execute("""SELECT COUNT(*) FROM dm_group_processed_messages
                                            WHERE telegram_id=? AND sender_id=? AND created_at>=?
                                            AND status IN ('queued','sending','sent','unknown')""",
                                          (owner_id, sender_id, day_start)).fetchone()[0]
                    else:
                        count = 0
                    if int(count) >= limit > 0:
                        c.execute("""INSERT INTO dm_group_processed_messages(telegram_id,sender_id,chat_id,message_id,status,created_at,
                                     account_user_id,reply_text,send_at,quota_day_start,quota_reserved)
                                     VALUES(?,?,?,?,'limited',?,?,?,?,?,0)""",
                                  (owner_id, sender_id, chat_id, message_id, now, own_user_id, body, now+delay, day_start))
                        c.commit()
                        self._reject(owner_id, 'group_daily_limit', 'Bu foydalanuvchi uchun guruh reply kunlik limiti tugagan.')
                        return
                    if not _reserve_global_quota(c, owner_id, 'group', day_start, int(plan['group_daily_total']), now):
                        c.execute("""INSERT INTO dm_group_processed_messages(telegram_id,sender_id,chat_id,message_id,status,created_at,
                                     account_user_id,reply_text,send_at,quota_day_start,quota_reserved)
                                     VALUES(?,?,?,?,'limited',?,?,?,?,?,0)""",
                                  (owner_id, sender_id, chat_id, message_id, now, own_user_id, body, now+delay, day_start))
                        c.commit()
                        self._reject(owner_id, 'group_plan_daily_quota', 'Guruh reply uchun tarifning kunlik umumiy kvotasi tugagan.')
                        return
                    c.execute("""INSERT INTO dm_group_processed_messages(telegram_id,sender_id,chat_id,message_id,status,created_at,
                                 account_user_id,reply_text,reply_to_message_id,send_at,attempts,quota_day_start,quota_reserved)
                                 VALUES(?,?,?,?,'queued',?,?,?,?,?,0,?,1)""",
                              (owner_id, sender_id, chat_id, message_id, now, own_user_id, body,
                               message_id if bool(settings['group_reply_to']) else None, now+delay, day_start))
                    c.commit()
                except Exception:
                    c.rollback()
                    raise
                finally:
                    c.close()
            _record_dm_health(owner_id, 'queued', 'queued:group', now=now)
        except Exception as exc:
            error = f'{type(exc).__name__}: {str(exc)[:400]}'
            _record_dm_health(owner_id, 'failed', 'group_enqueue_failed', error)
            db.create_notification(owner_id, 'dm', 'DM guruh javobi navbatga qo‘shilmadi', error,
                                   dedupe_key=f'dm-group-enqueue:{owner_id}:{chat_id}:{message_id}')
            log.exception('DM group reply enqueue failed owner=%s', owner_id)


group_supervisor = GroupReplySupervisor()
