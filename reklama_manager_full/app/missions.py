from __future__ import annotations
import asyncio
import logging
import time
from typing import Any

from . import db

log = logging.getLogger('reklama_manager.missions')


def _round2(value: float) -> float:
    return round(float(value or 0.0), 2)


def create_mission_for_campaign(campaign_id: int, price_paid: float, now: int | None = None) -> dict[str, Any] | None:
    """Create a 20-slot Premium mission for a paid subscriber campaign.

    No push or bot notifications are sent when a mission appears; only active
    Premium users checking the Web App Missions section see it.
    """
    budget = _round2(price_paid)
    if budget <= 0:
        return None
    now = int(now or time.time())
    admin_share = _round2(budget * 0.50)
    user_pool = _round2(budget * 0.50)
    reward_per_user = _round2(user_pool * 0.05)
    if reward_per_user <= 0:
        return None
    db.execute(
        "INSERT OR IGNORE INTO missions(campaign_id,total_budget,admin_share,user_pool,reward_per_user,max_slots,claims_count,status,created_at,updated_at) "
        "VALUES(?,?,?,?,?,20,0,'active',?,?)",
        (int(campaign_id), budget, admin_share, user_pool, reward_per_user, now, now),
    )
    return db.one('SELECT * FROM missions WHERE campaign_id=?', (int(campaign_id),))


def close_mission_for_campaign(campaign_id: int, now: int | None = None) -> None:
    now = int(now or time.time())
    db.execute(
        "UPDATE missions SET status='closed',updated_at=? WHERE campaign_id=? AND status='active'",
        (now, int(campaign_id)),
    )


def get_mission_summary(uid: int) -> dict[str, Any]:
    user = db.get_user(int(uid)) or {}
    row = db.one(
        "SELECT COALESCE(SUM(net_reward),0) AS earned, COUNT(*) AS completed "
        "FROM mission_claims WHERE telegram_user_id=?",
        (int(uid),),
    ) or {}
    return {
        'auto_mission': bool(int(user.get('auto_mission') or 0)),
        'earned_total': _round2(row.get('earned') or 0.0),
        'completed_count': int(row.get('completed') or 0),
        'violations': int(user.get('mission_violations') or 0),
        'min_premium_days_required': int(user.get('min_premium_days_required') or 0),
    }


def list_available_missions(uid: int, now: int | None = None) -> list[dict[str, Any]]:
    now = int(now or time.time())
    user = db.get_user(int(uid))
    if not user or int(user.get('premium_until') or 0) <= now:
        return []
    rows = db.all_rows(
        "SELECT m.*, c.name AS campaign_name, c.chat_id, c.chat_title, c.chat_username, "
        "c.retention_days, c.status AS campaign_status, c.telegram_id AS owner_id "
        "FROM missions m "
        "JOIN subscriber_campaigns c ON c.id=m.campaign_id "
        "WHERE m.status='active' AND m.claims_count<m.max_slots "
        "AND c.status IN ('active','retaining') AND c.telegram_id<>? "
        "AND NOT EXISTS (SELECT 1 FROM mission_claims mc WHERE mc.mission_id=m.id AND mc.telegram_user_id=?) "
        "ORDER BY m.created_at DESC, m.id DESC",
        (int(uid), int(uid)),
    )
    items: list[dict[str, Any]] = []
    for r in rows:
        username = str(r.get('chat_username') or '').lstrip('@')
        url = f'https://t.me/{username}' if username else ''
        reward = _round2(r['reward_per_user'])
        items.append({
            'id': int(r['id']),
            'campaign_id': int(r['campaign_id']),
            'campaign_name': r['campaign_name'],
            'chat_id': int(r['chat_id']),
            'chat_title': r['chat_title'],
            'chat_username': username,
            'url': url,
            'reward': reward,
            'auto_reward': _round2(reward * 0.50),
            'max_slots': int(r['max_slots']),
            'claims_count': int(r['claims_count']),
            'slots_left': max(0, int(r['max_slots']) - int(r['claims_count'])),
            'retention_days': int(r['retention_days'] or 0),
            'created_at': int(r['created_at']),
        })
    return items



def reserve_mission_slot(uid: int, mission_id: int, now: int | None = None, ttl_seconds: int = 120) -> bool:
    """Atomically reserve 1 of the 20 slots BEFORE joining the Telegram group."""
    now = int(now or time.time())
    uid = int(uid)
    mission_id = int(mission_id)
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            c.execute('DELETE FROM mission_reservations WHERE reserved_at<?', (now - ttl_seconds,))
            m = c.execute(
                "SELECT m.*, c.status AS campaign_status, c.telegram_id AS owner_id "
                "FROM missions m JOIN subscriber_campaigns c ON c.id=m.campaign_id WHERE m.id=?",
                (mission_id,),
            ).fetchone()
            if not m or str(m['status']) != 'active' or str(m['campaign_status']) not in {'active', 'retaining'} or int(m['owner_id']) == uid:
                c.rollback()
                return False
            if c.execute('SELECT 1 FROM mission_claims WHERE mission_id=? AND telegram_user_id=?', (mission_id, uid)).fetchone():
                c.rollback()
                return False
            reserved = int(c.execute('SELECT COUNT(*) FROM mission_reservations WHERE mission_id=? AND telegram_user_id<>?', (mission_id, uid)).fetchone()[0])
            if int(m['claims_count']) + reserved >= int(m['max_slots']):
                c.rollback()
                return False
            c.execute(
                'INSERT INTO mission_reservations(mission_id,telegram_user_id,reserved_at) VALUES(?,?,?) '
                'ON CONFLICT(mission_id,telegram_user_id) DO UPDATE SET reserved_at=excluded.reserved_at',
                (mission_id, uid, now),
            )
            c.commit()
            return True
        except Exception:
            if c.in_transaction:
                c.rollback()
            raise
        finally:
            c.close()


def release_mission_slot(uid: int, mission_id: int) -> None:
    db.execute('DELETE FROM mission_reservations WHERE mission_id=? AND telegram_user_id=?', (int(mission_id), int(uid)))


def claim_mission(uid: int, mission_id: int, *, via_auto: bool = False, now: int | None = None) -> dict[str, Any]:
    now = int(now or time.time())
    uid = int(uid)
    mission_id = int(mission_id)
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            user = c.execute('SELECT * FROM users WHERE telegram_id=?', (uid,)).fetchone()
            if not user or int(user['premium_until'] or 0) <= now:
                c.rollback()
                raise ValueError('Missiyalar faqat faol Premium foydalanuvchilar uchun.')
            mission = c.execute(
                "SELECT m.*, c.telegram_id AS owner_id, c.status AS campaign_status, c.chat_title "
                "FROM missions m JOIN subscriber_campaigns c ON c.id=m.campaign_id WHERE m.id=?",
                (mission_id,),
            ).fetchone()
            if not mission:
                c.rollback()
                raise ValueError('Missiya topilmadi.')
            if int(mission['owner_id']) == uid:
                c.rollback()
                raise ValueError('O‘zingiz yaratgan kampaniya missiyasini bajara olmaysiz.')
            if str(mission['status']) != 'active' or str(mission['campaign_status']) not in {'active', 'retaining'}:
                c.rollback()
                raise ValueError('Bu missiya yopilgan yoki yakunlangan.')
            if int(mission['claims_count']) >= int(mission['max_slots']):
                c.execute("UPDATE missions SET status='full',updated_at=? WHERE id=?", (now, mission_id))
                c.commit()
                raise ValueError('Bu missiyadagi barcha 20 ta joy band bo‘lgan.')
            already = c.execute(
                'SELECT id FROM mission_claims WHERE mission_id=? AND telegram_user_id=?',
                (mission_id, uid),
            ).fetchone()
            if already:
                c.rollback()
                raise ValueError('Siz bu missiyani allaqachon bajargansiz.')

            gross = _round2(mission['reward_per_user'])
            auto_fee = _round2(gross * 0.50) if via_auto else 0.0
            net = _round2(gross - auto_fee)
            if net <= 0:
                c.rollback()
                raise ValueError('Missiya mukofoti noto‘g‘ri.')

            c.execute(
                'INSERT INTO mission_claims(mission_id,campaign_id,telegram_user_id,gross_reward,auto_fee,net_reward,via_auto,status,penalized,created_at) '
                'VALUES(?,?,?,?,?,?,?,\'completed\',0,?)',
                (mission_id, int(mission['campaign_id']), uid, gross, auto_fee, net, 1 if via_auto else 0, now),
            )
            new_claims = int(mission['claims_count']) + 1
            new_status = 'full' if new_claims >= int(mission['max_slots']) else 'active'
            c.execute('DELETE FROM mission_reservations WHERE mission_id=? AND telegram_user_id=?', (mission_id, uid))
            c.execute(
                'UPDATE missions SET claims_count=?,status=?,updated_at=? WHERE id=?',
                (new_claims, new_status, now, mission_id),
            )
            cur_bal = float(user['balance'] or 0.0)
            new_bal = _round2(cur_bal + net)
            c.execute('UPDATE users SET balance=?,updated_at=? WHERE telegram_id=?', (new_bal, now, uid))
            note = (
                f"Missiya #{mission_id} (Auto, 50% komissiya: -{auto_fee})"
                if via_auto else f"Missiya #{mission_id}: {mission['chat_title']}"
            )
            c.execute(
                'INSERT INTO transactions(telegram_id,kind,amount,balance_after,note,created_at) VALUES(?,?,?,?,?,?)',
                (uid, 'mission_reward', net, new_bal, note, now),
            )
            # Ensure membership is tracked (non-paid-target) for retention leave monitoring.
            existing_member = c.execute(
                'SELECT id FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                (int(mission['campaign_id']), uid),
            ).fetchone()
            if not existing_member:
                c.execute(
                    'INSERT INTO subscriber_campaign_members(campaign_id,telegram_user_id,first_joined_at,last_joined_at,left_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target,target_eligible) '
                    'VALUES(?,?,?,?,0,1,0,?,?,0,0)',
                    (int(mission['campaign_id']), uid, now, now, now, now),
                )
            else:
                c.execute(
                    'UPDATE subscriber_campaign_members SET is_active=1,left_at=0,last_joined_at=?,updated_at=?,last_checked_at=? WHERE id=?',
                    (now, now, now, int(existing_member['id'])),
                )
            c.commit()
        except Exception:
            if c.in_transaction:
                c.rollback()
            raise
        finally:
            c.close()
    return {
        'ok': True,
        'mission_id': mission_id,
        'gross_reward': gross,
        'auto_fee': auto_fee,
        'net_reward': net,
        'via_auto': via_auto,
        'balance': new_bal,
    }


def handle_mission_member_leave(campaign_id: int, uid: int, now: int | None = None) -> dict[str, Any] | None:
    """Enforce 3-strike penalties if a Premium user leaves a mission group before retention ends."""
    now = int(now or time.time())
    cid = int(campaign_id)
    uid = int(uid)
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            camp = c.execute('SELECT * FROM subscriber_campaigns WHERE id=?', (cid,)).fetchone()
            if not camp:
                c.rollback()
                return None
            started = int(camp['retention_started_at'] or 0)
            days = int(camp['retention_days'] or 0)
            status = str(camp['status'] or '')
            retention_ended = (status == 'completed') or (started > 0 and days > 0 and now >= started + days * 86400)
            if retention_ended:
                c.rollback()
                return None
            claim = c.execute(
                'SELECT * FROM mission_claims WHERE campaign_id=? AND telegram_user_id=? AND penalized=0',
                (cid, uid),
            ).fetchone()
            if not claim:
                c.rollback()
                return None
            user = c.execute('SELECT * FROM users WHERE telegram_id=?', (uid,)).fetchone()
            if not user:
                c.rollback()
                return None

            violations = int(user['mission_violations'] or 0) + 1
            cur_bal = _round2(float(user['balance'] or 0.0))
            net_reward = _round2(float(claim['net_reward'] or 0.0))
            penalty_kind = f'mission_penalty_{min(3, violations)}'
            new_bal = cur_bal

            if violations == 1:
                penalty = _round2(net_reward * 0.50)
                new_bal = _round2(max(0.0, cur_bal - penalty))
                delta = _round2(new_bal - cur_bal)
                note = f"Missiya #{claim['mission_id']} muddatidan oldin chiqish (1-jarima: 50%)"
                c.execute('UPDATE users SET balance=?,mission_violations=?,updated_at=? WHERE telegram_id=?',
                          (new_bal, violations, now, uid))
                c.execute('INSERT INTO transactions(telegram_id,kind,amount,balance_after,note,created_at) VALUES(?,?,?,?,?,?)',
                          (uid, penalty_kind, delta, new_bal, note, now))
            elif violations == 2:
                # Take all current balance and write that same amount as negative debt (-shot).
                taken = _round2(max(0.0, cur_bal))
                debt = taken if taken > 0 else net_reward
                new_bal = _round2(-debt)
                delta = _round2(new_bal - cur_bal)
                note = f"Missiya #{claim['mission_id']} muddatidan oldin chiqish (2-jarima: balans olinib -{debt} qarz yozildi)"
                c.execute('UPDATE users SET balance=?,mission_violations=?,updated_at=? WHERE telegram_id=?',
                          (new_bal, violations, now, uid))
                c.execute('INSERT INTO transactions(telegram_id,kind,amount,balance_after,note,created_at) VALUES(?,?,?,?,?,?)',
                          (uid, penalty_kind, delta, new_bal, note, now))
            else:
                # 3rd violation: revoke Premium and restrict to >= 90-day (3-month) plans only.
                note = f"Missiya #{claim['mission_id']} muddatidan oldin chiqish (3-jarima: Premium olindi, 3 oydan kichik tarif cheklandi)"
                c.execute(
                    "UPDATE users SET plan='free',premium_until=0,auto_mission=0,mission_violations=?,min_premium_days_required=90,updated_at=? WHERE telegram_id=?",
                    (violations, now, uid),
                )
                c.execute('INSERT INTO transactions(telegram_id,kind,amount,balance_after,note,created_at) VALUES(?,?,?,?,?,?)',
                          (uid, penalty_kind, 0.0, cur_bal, note, now))

            c.execute('UPDATE mission_claims SET penalized=1 WHERE id=?', (int(claim['id']),))
            c.commit()
        except Exception:
            if c.in_transaction:
                c.rollback()
            raise
        finally:
            c.close()

    return {
        'uid': uid,
        'campaign_id': cid,
        'mission_id': int(claim['mission_id']),
        'violations': violations,
        'balance': new_bal,
        'chat_title': str(camp['chat_title'] or ''),
    }


async def process_auto_mission_queue(bot: Any, now: int | None = None, limit: int = 5) -> int:
    """Execute open missions automatically for Premium users with auto_mission=1 (50% fee)."""
    now = int(now or time.time())
    users = db.all_rows(
        "SELECT u.telegram_id FROM users u "
        "JOIN accounts a ON a.telegram_id=u.telegram_id "
        "WHERE u.auto_mission=1 AND u.premium_until>? AND u.auto_join_cooldown_until<=? "
        "ORDER BY u.auto_join_cooldown_until ASC, u.updated_at DESC LIMIT 20",
        (now, now),
    )
    if not users:
        return 0
    from .security import client_pool
    from .campaigns import _apply_post_join_preferences, _campaign_url

    completed = 0
    for urow in users:
        if completed >= limit:
            break
        uid = int(urow['telegram_id'])
        available = list_available_missions(uid, now)
        if not available:
            continue
        mission = available[0]
        mid = int(mission['id'])
        if not reserve_mission_slot(uid, mid, now):
            continue
        target_ref: Any = mission['chat_username'] or mission['chat_id']
        settings = db.get_auto_sub_settings(uid)
        try:
            client = await asyncio.wait_for(client_pool.get(uid), timeout=20)
            entity = await asyncio.wait_for(client.get_entity(target_ref), timeout=15)
            from telethon.tl.functions.channels import JoinChannelRequest
            await asyncio.wait_for(client(JoinChannelRequest(entity)), timeout=20)
            await _apply_post_join_preferences(client, entity, settings)
        except Exception as exc:
            release_mission_slot(uid, mid)
            name = type(exc).__name__
            if name == 'FloodWaitError':
                wait_sec = int(getattr(exc, 'seconds', 60) or 60)
                db.update_auto_sub_settings(uid, cooldown_until=now + wait_sec + 15)
            elif name == 'ChannelsTooMuchError':
                db.execute('UPDATE users SET auto_mission=0,updated_at=? WHERE telegram_id=?', (now, uid))
            else:
                db.update_auto_sub_settings(uid, cooldown_until=now + 60)
            continue

        try:
            res = claim_mission(uid, int(mission['id']), via_auto=True, now=now)
            db.update_auto_sub_settings(uid, cooldown_until=now + 60)
            completed += 1
            url = _campaign_url(mission)
            db.create_notification(
                uid, 'mission', f"Auto-missiya bajarildi: {mission['chat_title']}",
                f"+{res['net_reward']} kredit qo‘shildi (50% auto-missiya komissiyasi yechildi).",
                action_url=url or None,
                dedupe_key=f"mission-auto:{mission['id']}:{uid}",
            )
        except Exception:
            log.debug('auto-mission claim failed uid=%s mid=%s', uid, mission['id'], exc_info=True)
    return completed
