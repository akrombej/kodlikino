"""Subscriber campaigns with mandatory-gate replacement and fixed retention windows.

New campaigns use an individual /start gate selected per free user. Auto-obuna
is ON by default but can be switched off at any time; only the connected userbot
joins on the owner's behalf. A vacancy during retention is refilled without
resetting the original deadline. Real chat_member updates are primary; scheduler
reconciliation repairs missed updates.
"""
from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from urllib.parse import urlparse
from typing import Any

from . import db

log = logging.getLogger("reklama_manager.campaigns")
RETENTION_DAYS = {0, 3, 7, 15, 30, 90, 180}
MAX_TARGET = 100_000
MIN_INTERVAL_HOURS = 1
MAX_INTERVAL_HOURS = 87_600
START_GATE_SETTING = "subscriber_start_gate_campaign_id"  # legacy compatibility only
RECRUITMENT_REMINDER_SECONDS = 0  # v18: prompts persist until membership or slot resolution.


def auto_subscribe_policy(
    *,
    auto_subscribe: bool,
    account_connected: bool,
    campaign_status: str,
    slot_available: bool,
    retention_open: bool,
    membership: str = 'not_member',
    is_rejoin: bool = False,
    telegram_error: str | None = None,
    premium: bool = False,
    admin: bool = False,
) -> str:
    """Return the action the live gate/Auto-obuna flow must take.

    This function is deliberately used by the runtime as well as the 1,000-case
    policy suite. It is not a report-only model. ``membership`` is one of
    ``member``, ``not_member`` or ``unknown``; unknown membership always fails
    closed until Bot API verification succeeds.
    """
    if admin or premium:
        return 'bypass'
    if campaign_status not in {'active', 'retaining'} or not slot_available or not retention_open:
        return 'no_gate'
    if membership == 'member':
        return 'already_member'
    if membership == 'unknown':
        return 'verify_membership'
    if not auto_subscribe:
        return 'manual_rejoin' if is_rejoin else 'manual_gate'
    if not account_connected:
        return 'manual_rejoin' if is_rejoin else 'manual_gate'
    if telegram_error:
        if telegram_error in {
            'banned', 'private', 'account_revoked', 'invalid_target',
            'UserBannedInChannelError', 'ChannelPrivateError',
            'ChatWriteForbiddenError', 'ChannelInvalidError',
        }:
            return 'manual_rejoin_blocked' if is_rejoin else 'manual_gate_blocked'
        return 'retry_auto'
    return 'auto_rejoin' if is_rejoin else 'auto_join'


def _setting(key: str, default: int) -> int:
    try:
        return max(0, int(db.setting(key, default)))
    except (TypeError, ValueError):
        return default


def get_start_gate_campaign() -> dict[str, Any] | None:
    """Legacy compatibility helper; always refresh counters before returning.

    It is intentionally not used by current per-user gate selection. Older
    callers must still never receive a full campaign based on stale cached
    ``active_count`` values.
    """
    now = int(time.time())
    legacy = db.setting(START_GATE_SETTING, None)
    if legacy is not None:
        try:
            legacy_id = int(legacy)
        except (TypeError, ValueError):
            return None
        if legacy_id <= 0:
            return None
        campaign = refresh_campaign_state(legacy_id, now)
        if (campaign and campaign.get('status') in {'active', 'retaining'}
                and int(campaign.get('active_count') or 0) < int(campaign.get('target_count') or 0)):
            return campaign
        return None

    rows = db.all_rows(
        "SELECT id FROM subscriber_campaigns WHERE status IN ('active','retaining') "
        "ORDER BY RANDOM()"
    )
    for row in rows:
        campaign = refresh_campaign_state(int(row['id']), now)
        if (campaign and campaign.get('status') in {'active', 'retaining'}
                and int(campaign.get('active_count') or 0) < int(campaign.get('target_count') or 0)):
            set_start_gate_campaign(int(campaign['id']))
            return campaign
    return None


def set_start_gate_campaign(campaign_id: int | None) -> None:
    """Write only the old setting for compatibility; it no longer gates everyone."""
    db.set_setting(START_GATE_SETTING, int(campaign_id) if campaign_id is not None else -1)


def _premium_user(telegram_user_id: int) -> bool:
    return db.user_is_premium(db.get_user(int(telegram_user_id)))


def user_membership_count(telegram_user_id: int) -> int:
    return int((db.one(
        "SELECT COUNT(*) AS n FROM subscriber_campaign_members m "
        "JOIN subscriber_campaigns c ON c.id=m.campaign_id "
        "WHERE m.telegram_user_id=? AND m.is_active=1 AND c.status IN ('active','retaining')",
        (int(telegram_user_id),),
    ) or {}).get("n") or 0)


def get_campaign_for_user(telegram_user_id: int, now: int | None = None) -> dict[str, Any] | None:
    """Return the current mandatory group for a free user.

    A pending prompt is reused without a 72-hour expiry. Otherwise select one
    currently open campaign. Full campaigns do not prevent a subscriber from
    being assigned to a different newly-created order.
    """
    now = int(now or time.time())
    uid = int(telegram_user_id)
    user = db.get_user(uid)
    if not user or _premium_user(uid):
        return None

    active_member = db.one(
        "SELECT c.* FROM subscriber_campaign_members m JOIN subscriber_campaigns c ON c.id=m.campaign_id "
        "WHERE m.telegram_user_id=? AND m.is_active=1 AND c.status IN ('active','retaining') "
        "ORDER BY m.counts_toward_target DESC,m.last_joined_at DESC,c.id ASC LIMIT 1", (uid,)
    )
    if active_member:
        return refresh_campaign_state(int(active_member['id']), now)

    pending = db.one(
        "SELECT c.* FROM subscriber_gate_pending p JOIN subscriber_campaigns c ON c.id=p.campaign_id "
        "WHERE p.telegram_user_id=? AND p.prompted_at>0 AND c.status IN ('active','retaining') "
        "ORDER BY p.prompted_at DESC LIMIT 1", (uid,)
    )
    if pending:
        fresh_pending = refresh_campaign_state(int(pending['id']), now)
        if (fresh_pending and fresh_pending['status'] in {'active', 'retaining'}
                and int(fresh_pending.get('active_count') or 0) < int(fresh_pending.get('target_count') or 0)
                and (not int(fresh_pending.get('retention_started_at') or 0) or not int(fresh_pending.get('retention_days') or 0)
                     or now < int(fresh_pending.get('retention_started_at') or 0) + int(fresh_pending.get('retention_days') or 0) * 86400)):
            return fresh_pending
        db.execute("DELETE FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=?", (int(pending['id']), uid))

    # v17: no lifetime/active campaign membership cap; a subscriber may join new orders after previous orders fill.

    # Select orders with a real vacancy. Retaining campaigns reopen recruitment
    # only while the original fixed retention deadline is still in the future.
    rows = db.all_rows(
        "SELECT c.* FROM subscriber_campaigns c "
        "WHERE c.status IN ('active','retaining') AND c.active_count<c.target_count "
        "AND c.telegram_id<>? "
        "AND NOT EXISTS (SELECT 1 FROM subscriber_campaign_members m "
        "                WHERE m.campaign_id=c.id AND m.telegram_user_id=? AND (m.is_active=1 OR m.auto_join_blocked=1)) "
        "ORDER BY RANDOM()",
        (uid, uid),
    )
    for row in rows:
        fresh = refresh_campaign_state(int(row['id']), now)
        if not fresh or fresh['status'] not in {'active', 'retaining'} or int(fresh.get('active_count') or 0) >= int(fresh.get('target_count') or 0):
            continue
        active = int(fresh['active_count'])
        target = int(fresh['target_count'])
        reserved = int((db.one(
            "SELECT COUNT(*) AS n FROM subscriber_gate_pending WHERE campaign_id=? AND prompted_at>0",
            (int(fresh['id']),),
        ) or {}).get('n') or 0)
        if active < target and active + reserved < target:
            return fresh
    # Full retaining campaigns are not assigned to new users; only a vacancy reopens the gate.
    return None


def user_is_campaign_member(member: Any) -> bool:
    return member_is_present(member)


def mark_gate_prompted(campaign_id: int, telegram_user_id: int, now: int | None = None) -> bool:
    """Atomically reserve one real vacancy before sending a mandatory-group prompt.

    Every unresolved pending invitation consumes a slot; there is no 72-hour
    expiry. This prevents parallel requests from overfilling a paid target.
    """
    now = int(now or time.time())
    uid, cid = int(telegram_user_id), int(campaign_id)
    cutoff = 0
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            campaign = c.execute(
                "SELECT status,target_count,retention_started_at,retention_days FROM subscriber_campaigns WHERE id=?",
                (cid,),
            ).fetchone()
            if not campaign or campaign['status'] not in {'active', 'retaining'}:
                c.commit()
                return False
            active = int(c.execute(
                "SELECT COUNT(*) FROM subscriber_campaign_members WHERE campaign_id=? AND is_active=1 AND counts_toward_target=1",
                (cid,),
            ).fetchone()[0])
            target = int(campaign['target_count'])
            started = int(campaign['retention_started_at'] or 0)
            days = int(campaign['retention_days'] or 0)
            if started and days and now >= started + days * 86400:
                c.commit()
                refresh_campaign_state(cid, now)
                return False
            if active >= target:
                c.execute("DELETE FROM subscriber_gate_pending WHERE campaign_id=?", (cid,))
                c.commit()
                refresh_campaign_state(cid, now)
                return False

            existing = c.execute(
                "SELECT prompted_at FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=?",
                (cid, uid),
            ).fetchone()
            if existing and int(existing['prompted_at'] or 0) > cutoff:
                c.commit()
                return False

            # A user may only have one live pending invitation at a time.
            other_pending = int(c.execute(
                "SELECT COUNT(*) FROM subscriber_gate_pending p JOIN subscriber_campaigns x ON x.id=p.campaign_id "
                "WHERE p.telegram_user_id=? AND p.campaign_id<>? AND p.prompted_at>=? AND x.status IN ('active','retaining') AND x.active_count<x.target_count",
                (uid, cid, cutoff),
            ).fetchone()[0])
            if other_pending:
                c.commit()
                return False
            # v17: users may participate in successive campaigns without a fixed 3-group cap.

            reserved = int(c.execute(
                "SELECT COUNT(*) FROM subscriber_gate_pending WHERE campaign_id=? AND prompted_at>=? AND telegram_user_id<>?",
                (cid, cutoff, uid),
            ).fetchone()[0])
            if active + reserved >= target:
                c.commit()
                return False

            if existing:
                c.execute(
                    "UPDATE subscriber_gate_pending SET prompted_at=?,last_checked_at=0 WHERE campaign_id=? AND telegram_user_id=?",
                    (now, cid, uid),
                )
            else:
                c.execute(
                    "INSERT INTO subscriber_gate_pending(campaign_id,telegram_user_id,prompted_at,last_checked_at) VALUES(?,?,?,0)",
                    (cid, uid, now),
                )
            c.execute(
                "INSERT INTO subscriber_gate_user_state(telegram_user_id,last_prompted_at,prompt_count,last_campaign_id,gate_exempt) "
                "VALUES(?,?,1,?,0) ON CONFLICT(telegram_user_id) DO UPDATE SET "
                "last_prompted_at=excluded.last_prompted_at,prompt_count=subscriber_gate_user_state.prompt_count+1,last_campaign_id=excluded.last_campaign_id,gate_exempt=0",
                (uid, now, cid),
            )
            c.commit()
            return True
        except Exception:
            if c.in_transaction:
                c.rollback()
            raise
        finally:
            c.close()


def mark_gate_attempt_deferred(telegram_user_id: int, now: int | None = None, delay_seconds: int = 900) -> None:
    """Back off transient Telegram verification failures without marking a user prompted."""
    now = int(now or time.time())
    uid = int(telegram_user_id)
    deferred_at = max(0, now - RECRUITMENT_REMINDER_SECONDS + max(60, int(delay_seconds)))
    db.execute(
        "INSERT INTO subscriber_gate_user_state(telegram_user_id,last_prompted_at,prompt_count,last_campaign_id,gate_exempt) "
        "VALUES(?,?,0,0,0) ON CONFLICT(telegram_user_id) DO UPDATE SET "
        "last_prompted_at=MIN(subscriber_gate_user_state.last_prompted_at,excluded.last_prompted_at),gate_exempt=0",
        (uid, deferred_at),
    )


def has_pending_gate(campaign_id: int, telegram_user_id: int, now: int | None = None) -> bool:
    now = int(now or time.time())
    return bool(db.one(
        "SELECT 1 AS ok FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=? AND prompted_at>0",
        (int(campaign_id), int(telegram_user_id)),
    ))


def clear_pending_gate(campaign_id: int, telegram_user_id: int) -> None:
    db.execute("DELETE FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=?",
               (int(campaign_id), int(telegram_user_id)))


def record_gate_prompt_message(campaign_id: int, telegram_user_id: int, message_id: int,
                               now: int | None = None) -> bool:
    """Persist a bot prompt so its Join/Check buttons can be closed at target."""
    cid, uid, mid = int(campaign_id), int(telegram_user_id), int(message_id or 0)
    if cid <= 0 or uid <= 0 or mid <= 0:
        return False
    now = int(now or time.time())
    db.execute(
        "INSERT OR IGNORE INTO subscriber_gate_prompt_history "
        "(campaign_id,telegram_user_id,message_id,prompted_at,status,closed_at) VALUES(?,?,?,?, 'active',0)",
        (cid, uid, mid, now),
    )
    return True


async def close_user_campaign_prompt(bot: Any, campaign_id: int, telegram_user_id: int, now: int | None = None) -> int:
    """Close only this user's active prompt after membership has been verified."""
    now = int(now or time.time())
    rows = db.all_rows(
        "SELECT id,message_id FROM subscriber_gate_prompt_history WHERE campaign_id=? AND telegram_user_id=? AND status='active' ORDER BY id",
        (int(campaign_id), int(telegram_user_id)),
    )
    closed = 0
    for row in rows:
        mid = int(row.get('message_id') or 0)
        edited = False
        if mid:
            try:
                await bot.edit_message_text(
                    chat_id=int(telegram_user_id), message_id=mid,
                    text='✅ Guruhga a’zoligingiz tasdiqlandi. Majburiy obuna so‘rovi yakunlandi. Boshqaruv panelidan foydalanishingiz mumkin.',
                    reply_markup=None,
                )
                edited = True
            except Exception:
                try:
                    await bot.edit_message_reply_markup(chat_id=int(telegram_user_id), message_id=mid, reply_markup=None)
                    edited = True
                except Exception:
                    pass
        db.execute("UPDATE subscriber_gate_prompt_history SET status='closed',closed_at=? WHERE id=? AND status='active'", (now,int(row['id'])))
        closed += 1
    return closed


async def _close_campaign_prompts(bot: Any, campaign_id: int, now: int | None = None) -> int:
    """Expire previously sent mandatory-group prompts once recruiting stops.

    Public Telegram groups cannot be made unjoinable by the bot, but the bot
    can remove its own old Join/Check buttons so stale DMs do not look like a
    live recruitment request. Any later organic/old-link joins are recorded as
    gate-only and are excluded from the paid target.
    """
    now = int(now or time.time())
    rows = db.all_rows(
        "SELECT id,telegram_user_id,message_id FROM subscriber_gate_prompt_history "
        "WHERE campaign_id=? AND status='active' ORDER BY id LIMIT 500",
        (int(campaign_id),),
    )
    closed = 0
    for row in rows:
        uid, mid = int(row['telegram_user_id']), int(row['message_id'])
        text = (
            "Bu majburiy guruh taklifi yakunlandi. Buyurtmaning maqsadi to‘lgan yoki so‘rov to‘xtatilgan. "
            "Bu eski xabar orqali qo‘shilish buyurtma hisobiga kiritilmaydi. Botdan foydalanish uchun /start ni bosing."
        )
        edited = False
        try:
            await bot.edit_message_text(chat_id=uid, message_id=mid, text=text, reply_markup=None)
            edited = True
        except Exception as first_error:
            try:
                await bot.edit_message_reply_markup(chat_id=uid, message_id=mid, reply_markup=None)
                edited = True
            except Exception as exc:
                # Keep the record active so a transient Telegram/network error
                # can be retried by the scheduler on its next pass.
                log.debug("campaign prompt close deferred campaign=%s user=%s error=%s/%s",
                          campaign_id, uid, type(first_error).__name__, type(exc).__name__)
        if edited:
            db.execute(
                "UPDATE subscriber_gate_prompt_history SET status='closed',closed_at=? WHERE id=? AND status='active'",
                (now, int(row['id'])),
            )
            closed += 1
    return closed


async def _close_stopped_campaign_prompts(bot: Any, now: int | None = None, limit: int = 100) -> int:
    """Sweep full/paused/expired orders so no old prompt remains actionable."""
    now = int(now or time.time())
    rows = db.all_rows(
        "SELECT DISTINCT h.campaign_id FROM subscriber_gate_prompt_history h "
        "JOIN subscriber_campaigns c ON c.id=h.campaign_id "
        "WHERE h.status='active' ORDER BY h.campaign_id LIMIT ?", (max(1, int(limit)),)
    )
    closed = 0
    for row in rows:
        cid = int(row['campaign_id'])
        campaign = refresh_campaign_state(cid, now)
        if not campaign:
            continue
        active = int(campaign.get('active_count') or 0)
        target = int(campaign.get('target_count') or 0)
        status = str(campaign.get('status') or '')
        stopped = status not in {'active', 'retaining'} or active >= target
        if stopped:
            closed += await _close_campaign_prompts(bot, cid, now)
    return closed


def _notify_join(campaign: dict[str, Any], refreshed: dict[str, Any], user_id: int, join_no: int, now: int, target_reached: bool = False) -> list[dict[str, Any]]:
    cid = int(campaign["id"])
    owner = int(campaign["telegram_id"])
    target = int(campaign["target_count"])
    link = f"https://t.me/{campaign['chat_username']}" if campaign.get("chat_username") else None
    db.create_notification(owner, "campaign", "Yangi ishtirokchi tasdiqlandi",
        f"{campaign['chat_title']}: yangi ixtiyoriy a’zolik qayd etildi. Faol natija {refreshed['active_count']}/{target}.",
        action_url=link, dedupe_key=f"campaign-join:{cid}:{user_id}:{join_no}", created_at=now)
    notices = [{"telegram_id": owner, "member_user_id": int(user_id), "kind": "join", "campaign_id": cid,
                "active_count": int(refreshed["active_count"]), "target_count": target}]
    if target_reached:
        body = (f"{campaign['name']}: maqsad {refreshed['active_count']}/{target} ga yetdi. "
                + (f"{campaign['retention_days']} kunlik saqlanish nazorati boshlandi. Hozir maqsad to‘ldi, takliflar to‘xtadi; a’zo chiqsa, bo‘shagan joy qolgan muddat ichida qayta to‘ldiriladi."
                   if int(campaign["retention_days"]) else "Maqsad bajarildi va buyurtma yakunlandi."))
        db.create_notification(owner, "campaign", "Kampaniya maqsadiga yetdi", body,
            action_url=link, dedupe_key=f"campaign-target:{cid}", created_at=now)
        notices.append({"telegram_id": owner, "kind": "target", "campaign_id": cid,
                        "active_count": int(refreshed["active_count"]), "target_count": target})
    return notices


def record_start_gate_join(campaign_id: int, telegram_user_id: int, now: int | None = None) -> dict[str, Any] | None:
    """Confirm a voluntary membership after the bot checked Telegram membership."""
    now = int(now or time.time())
    cid, uid = int(campaign_id), int(telegram_user_id)
    campaign = refresh_campaign_state(cid, now)
    if not campaign or campaign['status'] not in {'active', 'retaining'}:
        return None
    if int(campaign.get('active_count') or 0) >= int(campaign.get('target_count') or 0):
        db.execute("DELETE FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=?", (cid, uid))
        return None
    if not has_pending_gate(cid, uid, now):
        existing = db.one('SELECT is_active FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?', (cid, uid))
        return campaign if existing and int(existing.get('is_active') or 0) else None
    active_before = _active_count(cid)
    refreshed, join_no = _record_join(campaign, uid, now)
    db.execute('DELETE FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=?', (cid, uid))
    member = db.one('SELECT is_active FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?', (cid, uid))
    if not refreshed or not member or not int(member.get('is_active') or 0):
        return None
    if join_no:
        _notify_join(campaign, refreshed, uid, join_no, now,
                     target_reached=active_before < int(campaign['target_count']) <= int(refreshed['active_count']))
    return refreshed


def record_existing_member_access(campaign_id: int, telegram_user_id: int, now: int | None = None) -> dict[str, Any] | None:
    """Remember an existing member; a recorded leaver returning can refill a vacancy."""
    now = int(now or time.time())
    cid, uid = int(campaign_id), int(telegram_user_id)
    campaign = refresh_campaign_state(cid, now)
    if not campaign or campaign['status'] not in {'active', 'retaining'}:
        return None
    existing = db.one('SELECT * FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?', (cid, uid))
    if existing and int(existing.get('is_active') or 0):
        # A user who first joined after this campaign started may already be in
        # the group when a retention vacancy opens. Promote them immediately
        # into that vacancy; people who pre-dated the campaign remain gate-only.
        if (not int(existing.get('counts_toward_target') or 0)
                and int(existing.get('target_eligible') or 0)
                and _active_count(cid) < int(campaign.get('target_count') or 0)):
            active_before = _active_count(cid)
            refreshed, join_no = _record_join(campaign, uid, now)
            if refreshed and join_no:
                _notify_join(campaign, refreshed, uid, join_no, now,
                             target_reached=active_before < int(campaign['target_count']) <= int(refreshed['active_count']))
            return refreshed
        db.execute('UPDATE subscriber_campaign_members SET last_checked_at=? WHERE id=?', (now, int(existing['id'])))
        return campaign
    if existing:
        # They voluntarily returned; count only if the paid target has a vacancy.
        refreshed, join_no = _record_join(campaign, uid, now)
        if refreshed and join_no:
            _notify_join(campaign, refreshed, uid, join_no, now,
                         target_reached=int(campaign['active_count']) < int(campaign['target_count']) <= int(refreshed['active_count']))
        return refreshed
    db.execute(
        "INSERT OR IGNORE INTO subscriber_campaign_members "
        "(campaign_id,telegram_user_id,first_joined_at,last_joined_at,left_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target,target_eligible) "
        "VALUES(?,?,?, ?,0,1,0,?,?,0,0)", (cid, uid, now, now, now, now)
    )
    return refresh_campaign_state(cid, now)


async def ensure_mandatory_group_access(bot: Any, telegram_user_id: int, now: int | None = None) -> dict[str, Any]:
    """Fail closed unless a Free user belongs to a live mandatory group.

    Gate assignments are reserved atomically. If another request fills the
    last slot while this request is checking Telegram membership, this
    function never returns a stale prompt or grants access based on that race.
    """
    now = int(now or time.time())
    uid = int(telegram_user_id)
    if _premium_user(uid):
        return {'allowed': True, 'reason': 'premium', 'campaign': None}
    try:
        import os
        admin_ids = {int(x.strip()) for x in os.getenv('ADMIN_IDS', '').split(',') if x.strip().isdigit()}
        if uid in admin_ids:
            return {'allowed': True, 'reason': 'admin', 'campaign': None}
    except Exception:
        pass

    connected_account = bool(db.one('SELECT telegram_id FROM accounts WHERE telegram_id=?', (uid,)))

    # An unconnected account is NOT an exemption: the user can join manually,
    # but the Web App remains locked until Telegram confirms membership.
    memberships = db.all_rows(
        "SELECT c.*,m.last_checked_at,m.counts_toward_target FROM subscriber_campaign_members m "
        "JOIN subscriber_campaigns c ON c.id=m.campaign_id "
        "WHERE m.telegram_user_id=? AND m.is_active=1 AND c.status IN ('active','retaining') "
        "ORDER BY m.counts_toward_target DESC,m.last_joined_at DESC LIMIT 100", (uid,)
    )
    verify_error = None
    for member in memberships:
        campaign = refresh_campaign_state(int(member['id']), now)
        if not campaign or campaign['status'] not in {'active', 'retaining'}:
            continue
        # No stale membership cache: an exit must revoke API access immediately.
        try:
            telegram_member = await bot.get_chat_member(int(campaign['chat_id']), uid)
        except Exception as exc:
            verify_error = type(exc).__name__
            continue
        if member_is_present(telegram_member):
            record_existing_member_access(int(campaign['id']), uid, now)
            db.execute('UPDATE subscriber_campaign_members SET last_checked_at=? WHERE campaign_id=? AND telegram_user_id=?', (now, int(campaign['id']), uid))
            await close_user_campaign_prompt(bot, int(campaign['id']), uid, now)
            return {'allowed': True, 'reason': 'verified_member', 'campaign': campaign}
        notices = mark_member_reconciled(int(campaign['id']), uid, False, now)
        if notices:
            try:
                await _deliver_member_notices(bot, notices)
            except Exception:
                log.exception('failed delivering membership reconciliation notices')

    # Two attempts are enough to select a different order if the first order's
    # last vacancy is consumed concurrently. We never loop on an unstable DB.
    for _attempt in range(2):
        campaign = get_campaign_for_user(uid, now)
        if not campaign:
            break
        cid = int(campaign['id'])
        auto_sub = db.get_auto_sub_settings(uid)
        previous_member = db.one(
            'SELECT is_active FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
            (cid, uid),
        )
        is_rejoin = bool(previous_member and not int(previous_member.get('is_active') or 0))
        retention_started = int(campaign.get('retention_started_at') or 0)
        retention_days = int(campaign.get('retention_days') or 0)
        retention_open = not (retention_started and retention_days and now >= retention_started + retention_days * 86400)
        decision = auto_subscribe_policy(
            auto_subscribe=bool(auto_sub.get('auto_subscribe')),
            account_connected=connected_account,
            campaign_status=str(campaign.get('status') or ''),
            slot_available=int(campaign.get('active_count') or 0) < int(campaign.get('target_count') or 0),
            retention_open=retention_open,
            is_rejoin=is_rejoin,
        )
        if decision in {'auto_join', 'auto_rejoin'}:
            try:
                joined = await _join_campaign_via_userbot(bot, uid, campaign, now, is_rejoin=is_rejoin)
            except Exception as exc:
                log.warning('Immediate auto-subscribe failed uid=%s campaign=%s err=%s', uid, cid, type(exc).__name__)
                joined = False
            if joined:
                return {'allowed': True, 'reason': 'auto_subscribe_joined', 'campaign': refresh_campaign_state(cid, now)}
            # Failed userbot join falls through to the manual join/check flow.
        try:
            telegram_member = await bot.get_chat_member(int(campaign['chat_id']), uid)
        except Exception as exc:
            return {'allowed': False, 'reason': 'telegram_verification_error', 'error': type(exc).__name__, 'campaign': campaign}

        pending = has_pending_gate(cid, uid, now)
        if member_is_present(telegram_member):
            if pending:
                accepted = record_start_gate_join(cid, uid, now)
            else:
                accepted = record_existing_member_access(cid, uid, now)
            if accepted is not None:
                await close_user_campaign_prompt(bot, cid, uid, now)
                if int(accepted.get('active_count') or 0) >= int(accepted.get('target_count') or 0):
                    await _close_campaign_prompts(bot, cid, now)
                return {'allowed': True, 'reason': 'verified_member', 'campaign': accepted}
            # The final place was consumed while the API check was in flight.
            clear_pending_gate(cid, uid)
            continue

        if not pending:
            reserved = mark_gate_prompted(cid, uid, now)
            if not reserved and not has_pending_gate(cid, uid, now):
                # The order filled or another user won the race. Do not return
                # its old group URL; try another genuinely open campaign.
                continue
        refreshed = refresh_campaign_state(cid, now)
        if (refreshed and refreshed.get('status') in {'active', 'retaining'}
                and int(refreshed.get('active_count') or 0) < int(refreshed.get('target_count') or 0)
                and has_pending_gate(cid, uid, now)):
            return {'allowed': False, 'reason': 'mandatory_group_required', 'campaign': refreshed}
        clear_pending_gate(cid, uid)

    live = db.one("SELECT COUNT(*) AS n FROM subscriber_campaigns WHERE status IN ('active','retaining') AND active_count<target_count AND (COALESCE(retention_started_at,0)=0 OR retention_days=0 OR retention_started_at + retention_days*86400>?)", (now,)) or {}
    if verify_error:
        return {'allowed': False, 'reason': 'telegram_verification_error', 'error': verify_error, 'campaign': None}
    if int(live.get('n') or 0) == 0:
        return {'allowed': True, 'reason': 'no_active_mandatory_group', 'campaign': None}
    return {'allowed': True, 'reason': 'campaigns_fulfilled', 'campaign': None}


def parse_public_telegram_target(raw: str) -> str:
    value = (raw or "").strip()
    if value.startswith("@"):
        username = value[1:]
    else:
        if "://" not in value:
            value = "https://" + value
        parsed = urlparse(value)
        if (parsed.hostname or "").lower() not in {"t.me", "telegram.me", "www.t.me", "www.telegram.me"}:
            raise ValueError("Faqat ommaviy t.me guruh yoki kanal havolasini kiriting.")
        parts = [part for part in parsed.path.split("/") if part]
        if parts and parts[0].lower() == "s":
            parts = parts[1:]
        if not parts or parts[0].lower() in {"joinchat", "c"} or parts[0].startswith("+"):
            raise ValueError("Yopiq invite link emas, @username yoki ommaviy t.me/username manzilini kiriting.")
        username = parts[0]
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", username or ""):
        raise ValueError("Telegram username formati noto‘g‘ri. Masalan: @mening_kanalim.")
    return "@" + username


def validate_campaign_options(retention_days: int, active_post_enabled: bool,
                              active_post_text: str | None, active_interval_hours: int) -> dict[str, Any]:
    retention_days = int(retention_days)
    interval = int(active_interval_hours)
    if retention_days not in RETENTION_DAYS:
        raise ValueError("Saqlanish muddati 0, 3, 7, 15, 30, 90 yoki 180 kun bo‘lishi kerak.")
    if interval < MIN_INTERVAL_HOURS or interval > MAX_INTERVAL_HOURS:
        raise ValueError("Faollik posti oralig‘i kamida 1 soat bo‘lishi kerak.")
    text = str(active_post_text or "").strip()
    if active_post_enabled and not text:
        raise ValueError("Faollik posti yoqilgan bo‘lsa, xabar matni kiritilishi shart.")
    return {"retention_days": retention_days, "active_post_enabled": bool(active_post_enabled),
            "active_post_text": text if active_post_enabled else None,
            "active_interval_hours": interval}


def member_is_present(chat_member: Any) -> bool:
    status = getattr(chat_member, "status", "")
    status = getattr(status, "value", status)
    if str(status) in {"member", "administrator", "creator"}:
        return True
    if str(status) == "restricted":
        return bool(getattr(chat_member, "is_member", False))
    return False


def progress(active_count: int, target_count: int, total_join_events: int = 0) -> dict[str, Any]:
    active = max(0, int(active_count))
    target = max(1, int(target_count))
    return {"active_count": active, "target_count": target, "remaining": max(0, target-active),
            "progress_percent": min(100, int(active*100/target)), "target_reached": active >= target,
            "total_join_events": max(active, int(total_join_events))}


def _active_count(campaign_id: int) -> int:
    row = db.one("SELECT COUNT(*) AS n FROM subscriber_campaign_members WHERE campaign_id=? AND is_active=1 AND counts_toward_target=1", (int(campaign_id),))
    return int((row or {}).get("n") or 0)


def refresh_campaign_state(campaign_id: int, now: int | None = None) -> dict[str, Any] | None:
    """Refresh counters without ever pausing or resetting the retention clock."""
    now = int(now or time.time())
    campaign = db.one("SELECT * FROM subscriber_campaigns WHERE id=?", (int(campaign_id),))
    if not campaign:
        return None
    active = _active_count(campaign_id)
    totals = db.one("SELECT COALESCE(SUM(join_events),0) AS n FROM subscriber_campaign_members WHERE campaign_id=?", (int(campaign_id),)) or {}
    total_events = int(totals.get("n") or 0)
    status = str(campaign["status"])
    started = int(campaign.get("retention_started_at") or 0)
    completed = int(campaign.get("retention_completed_at") or 0)
    retention_days = int(campaign.get("retention_days") or 0)
    target = int(campaign["target_count"])
    shortage_since = int(campaign.get("shortage_since") or 0)

    if status in {"archived", "error", "completed"}:
        # Terminal and administrative error states never reopen from a late join.
        pass
    elif status == "paused":
        # Pausing or waiting for a global slot does not pause a retention contract.
        # A paused order can still lose members; record the shortage without
        # restarting its fixed retention deadline or recruiting while paused.
        if started and retention_days > 0 and now >= started + retention_days * 86400:
            status = "completed"
            completed = completed or (started + retention_days * 86400)
            shortage_since = 0
        elif status == "paused":
            shortage_since = (shortage_since or now) if active < target else 0
    elif started and retention_days > 0:
        if now >= started + retention_days * 86400:
            status = "completed"
            completed = completed or (started + retention_days * 86400)
            shortage_since = 0
        else:
            status = "retaining"
            shortage_since = (shortage_since or now) if active < target else 0
    elif active >= target:
        if retention_days > 0:
            started = now
            status = "retaining"
            shortage_since = 0
        else:
            status = "completed"
            completed = completed or now
            shortage_since = 0
    else:
        status = "active"
        shortage_since = shortage_since or int(campaign.get("created_at") or now)

    db.execute(
        "UPDATE subscriber_campaigns SET active_count=?,total_join_events=?,retention_started_at=?,retention_completed_at=?,status=?,shortage_since=?,updated_at=? WHERE id=?",
        (active, total_events, started, completed, status, shortage_since, now, int(campaign_id)),
    )
    if status in {"retaining", "completed", "paused", "archived"} and active >= target:
        db.execute("DELETE FROM subscriber_gate_pending WHERE campaign_id=?", (int(campaign_id),))
    if status in {"completed", "archived", "paused"}:
        db.execute("DELETE FROM subscriber_gate_pending WHERE campaign_id=?", (int(campaign_id),))
    if status in {"completed", "archived", "error"}:
        try:
            from . import missions as mission_service
            mission_service.close_mission_for_campaign(int(campaign_id), now)
        except Exception:
            pass
    campaign.update({"active_count": active, "total_join_events": total_events,
                     "retention_started_at": started, "retention_completed_at": completed,
                     "status": status, "shortage_since": shortage_since, "updated_at": now})
    return campaign


def active_campaign_count(now: int | None = None) -> int:
    """Return live paid slots, finalizing stale expired retention contracts first."""
    now = int(now or time.time())
    rows = db.all_rows("SELECT id FROM subscriber_campaigns WHERE status IN ('active','retaining','paused')")
    count = 0
    for row in rows:
        fresh = refresh_campaign_state(int(row['id']), now)
        if fresh and fresh.get('status') in {'active', 'retaining'}:
            count += 1
    return count


def campaign_quote(target_count: int, retention_days: int, now: int | None = None) -> dict[str, Any]:
    now = int(now or time.time())
    target = max(1, min(MAX_TARGET, int(target_count)))
    if int(retention_days) not in RETENTION_DAYS:
        raise ValueError("Saqlanish muddati noto‘g‘ri.")
    active_now = active_campaign_count(now)
    max_active = 0  # v17: no global active-campaign cap.
    base = max(1, _setting("subscriber_campaign_price_per_member", 1))
    retention_mult = max(1, _setting("subscriber_campaign_retention_multiplier", 2)) if int(retention_days) > 0 else 1
    overflow_mult = 1  # v17: no overflow pricing; all orders start immediately.
    price = int(target * base * retention_mult * overflow_mult)
    return {"target_count": target, "retention_days": int(retention_days), "price": price,
            "currency_name": str(db.setting("currency_name", "kredit")), "base_price_per_member": base,
            "retention_multiplier": retention_mult, "overflow_multiplier": overflow_mult,
            "active_campaigns": active_now, "max_active_campaigns": max_active,
            "queue_required": False,
            "explanation": ("Buyurtma yaratilishi bilan mustaqil ravishda darhol faollashadi." if not int(retention_days) else "Buyurtma darhol faollashadi; tanlangan saqlanish muddati alohida kuzatiladi.")}


def create_paid_campaign(*, telegram_id: int, name: str, chat_id: int, chat_title: str,
                         chat_username: str | None, chat_type: str, baseline_member_count: int,
                         target_count: int, retention_days: int, active_post_enabled: bool,
                         active_post_text: str | None, active_interval_hours: int,
                         now: int | None = None, expected_price: int | None = None) -> tuple[int, dict[str, Any]]:
    """Atomically quote, debit balance, create order and reserve a global slot."""
    now = int(now or time.time())
    uid = int(telegram_id)
    with db._lock:
        c = db._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            def setting_conn(key: str, default: int) -> int:
                row = c.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
                try:
                    import json
                    return max(0, int(json.loads(row["value"]))) if row else default
                except Exception:
                    return default
            active_now = int(c.execute(
                "SELECT COUNT(*) FROM subscriber_campaigns WHERE status IN ('active','retaining') "
                "AND (retention_days=0 OR retention_started_at=0 OR retention_started_at + retention_days*86400 > ?)",
                (now,)).fetchone()[0])
            max_active = 0  # v17: no global active campaign cap.
            base = max(1, setting_conn("subscriber_campaign_price_per_member", 1))
            retention_mult = max(1, setting_conn("subscriber_campaign_retention_multiplier", 2)) if int(retention_days)>0 else 1
            overflow_mult = 1  # v17: no overflow price.
            price = int(target_count) * base * retention_mult * overflow_mult
            if expected_price is not None and int(expected_price) != price:
                raise ValueError(f"Narx_OZGARDI:{price}")
            user = c.execute("SELECT balance FROM users WHERE telegram_id=?", (uid,)).fetchone()
            if not user:
                raise ValueError("Foydalanuvchi hisobini topib bo‘lmadi.")
            balance = int(user["balance"] or 0)
            if balance < price:
                raise ValueError(f"Balans yetarli emas. Buyurtma narxi {price} kredit, balansingiz {balance} kredit. Avval balansni to‘ldiring.")
            status = "active"
            next_post = now + int(active_interval_hours)*3600 if active_post_enabled and status == "active" else 0
            c.execute("UPDATE users SET balance=balance-?,updated_at=? WHERE telegram_id=?", (price, now, uid))
            balance_after = balance - price
            cur = c.execute(
                """INSERT INTO subscriber_campaigns
                (telegram_id,name,chat_id,chat_title,chat_username,chat_type,current_invite_link,
                 baseline_member_count,target_count,active_count,total_join_events,retention_days,
                 retention_started_at,retention_completed_at,active_post_enabled,active_post_text,
                 active_interval_hours,next_post_at,last_post_at,post_lease_until,last_error,status,
                 created_at,updated_at,price_paid,shortage_since,last_shortage_notice_at)
                VALUES(?,?,?,?,? ,?,?,?, ?,0,0,?,0,0,?,?,?, ?,0,0,NULL,?,?,?, ?,?,0)""",
                (uid, str(name), int(chat_id), str(chat_title), chat_username, str(chat_type), "",
                 int(baseline_member_count), int(target_count), int(retention_days), int(bool(active_post_enabled)),
                 active_post_text, int(active_interval_hours), next_post, status, now, now, price,
                 now if status == "active" else 0),
            )
            campaign_id = int(cur.lastrowid)
            c.execute("INSERT INTO transactions(telegram_id,kind,amount,balance_after,note,created_at) VALUES(?,?,?,?,?,?)",
                      (uid, "subscriber_campaign", -price, balance_after,
                       f"Obunachi buyurtmasi #{campaign_id}: {target_count} a’zo, {retention_days} kun", now))
            c.commit()
            quote = {"target_count": int(target_count), "retention_days": int(retention_days), "price": price,
                     "currency_name": str(db.setting("currency_name", "kredit")), "base_price_per_member": base,
                     "retention_multiplier": retention_mult, "overflow_multiplier": overflow_mult,
                     "active_campaigns": active_now, "max_active_campaigns": max_active,
                     "queue_required": False}
            return campaign_id, quote
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()


def create_campaign_record(*, telegram_id: int, name: str, chat_id: int, chat_title: str,
                           chat_username: str | None, chat_type: str, invite_link: str,
                           baseline_member_count: int, target_count: int, retention_days: int,
                           active_post_enabled: bool, active_post_text: str | None,
                           active_interval_hours: int, now: int | None = None,
                           status: str = "active", price_paid: int = 0) -> int:
    """Low-level non-billing helper retained for migration tests and old tooling."""
    now = int(now or time.time())
    next_post = now + int(active_interval_hours)*3600 if active_post_enabled and status == "active" else 0
    return db.execute(
        """INSERT INTO subscriber_campaigns
        (telegram_id,name,chat_id,chat_title,chat_username,chat_type,current_invite_link,
         baseline_member_count,target_count,retention_days,active_post_enabled,active_post_text,
         active_interval_hours,next_post_at,status,created_at,updated_at,price_paid,shortage_since)
         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (int(telegram_id), name, int(chat_id), chat_title, chat_username, chat_type,
         invite_link or "", int(baseline_member_count), int(target_count), int(retention_days),
         int(bool(active_post_enabled)), active_post_text, int(active_interval_hours), next_post,
         status, now, now, int(price_paid), now if status == "active" else 0),
    )


def campaign_list(telegram_id: int, now: int | None = None) -> list[dict[str, Any]]:
    now = int(now or time.time())
    rows = db.all_rows("SELECT * FROM subscriber_campaigns WHERE telegram_id=? AND status<>'archived' ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'retaining' THEN 1 WHEN 'paused' THEN 2 ELSE 3 END,id DESC", (int(telegram_id),))
    items = []
    for row in rows:
        fresh = refresh_campaign_state(int(row['id']), now) if row.get('status') in {'active','retaining','paused'} else row
        items.append(serialize_campaign(fresh or row))
    return items


def campaign_stats(campaign_id: int, telegram_id: int) -> dict[str, Any]:
    row = db.one("SELECT * FROM subscriber_campaigns WHERE id=? AND telegram_id=?", (int(campaign_id), int(telegram_id)))
    if not row:
        raise ValueError("Buyurtma topilmadi yoki sizga tegishli emas.")
    if row.get('status') in {'active','retaining','paused'}:
        refresh_campaign_state(int(campaign_id))
        row = db.one("SELECT * FROM subscriber_campaigns WHERE id=? AND telegram_id=?", (int(campaign_id), int(telegram_id))) or row
    # Paid acquisition totals exclude gate-only/pre-existing/late organic
    # members. Those may satisfy a mandatory gate, but must never make a full
    # paid order's reported result grow beyond its target.
    total = db.one(
        "SELECT COUNT(*) AS unique_joined,COALESCE(SUM(join_events),0) AS join_events "
        "FROM subscriber_campaign_members WHERE campaign_id=? AND (counts_toward_target=1 OR join_events>0)",
        (int(campaign_id),),
    ) or {}
    access = db.one(
        "SELECT COUNT(*) AS active_access, "
        "SUM(CASE WHEN is_active=1 AND counts_toward_target=0 THEN 1 ELSE 0 END) AS active_gate_only "
        "FROM subscriber_campaign_members WHERE campaign_id=?",
        (int(campaign_id),),
    ) or {}
    active = _active_count(campaign_id)
    fresh = serialize_campaign(row)
    counted_unique = int(total.get("unique_joined") or 0)
    return {"campaign": fresh, "active_members": active,
            "unique_joined": counted_unique,
            "join_events": int(total.get("join_events") or 0),
            "left_members": max(0, counted_unique-active),
            "active_access_members": int(access.get("active_access") or 0),
            "active_gate_only_members": int(access.get("active_gate_only") or 0),
            "retention_started_at": int(row.get("retention_started_at") or 0),
            "retention_days": int(row.get("retention_days") or 0),
            "retention_remaining_seconds": fresh.get("retention_remaining_seconds"),
            "price_paid": int(row.get("price_paid") or 0), "shortage_since": int(row.get("shortage_since") or 0)}


def _record_join(campaign: dict[str, Any], user_id: int, now: int) -> tuple[dict[str, Any] | None, int]:
    """Record gate membership and count it only while a paid target has a vacancy."""
    cid, uid = int(campaign['id']), int(user_id)
    join_no = 0
    with db._lock:
        c = db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            current = c.execute('SELECT * FROM subscriber_campaigns WHERE id=?', (cid,)).fetchone()
            if not current or current['status'] not in {'active', 'retaining'}:
                c.rollback()
                return None, 0
            started = int(current['retention_started_at'] or 0)
            days = int(current['retention_days'] or 0)
            if started and days and now >= started + days * 86400:
                c.execute("UPDATE subscriber_campaigns SET status='completed',retention_completed_at=COALESCE(NULLIF(retention_completed_at,0),?),shortage_since=0,updated_at=? WHERE id=?",
                          (started + days * 86400, now, cid))
                c.execute('DELETE FROM subscriber_gate_pending WHERE campaign_id=?', (cid,))
                c.commit()
                return refresh_campaign_state(cid, now), 0
            active = int(c.execute('SELECT COUNT(*) FROM subscriber_campaign_members WHERE campaign_id=? AND is_active=1 AND counts_toward_target=1', (cid,)).fetchone()[0])
            target = int(current['target_count'])
            existing = c.execute('SELECT * FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?', (cid, uid)).fetchone()
            # A user first seen as a pre-existing gate-only member is never
            # converted into a paid acquisition just because somebody leaves.
            eligible = not existing or bool(int(existing['target_eligible'] or 0))
            should_count = 1 if active < target and eligible else 0
            if existing and int(existing['is_active'] or 0):
                # An already-verified access member can be promoted into the paid
                # count only before the campaign has reached its target for the first time.
                if should_count and not int(existing['counts_toward_target'] or 0) and int(existing['target_eligible'] or 0):
                    c.execute('UPDATE subscriber_campaign_members SET counts_toward_target=1,join_events=join_events+1,updated_at=?,last_checked_at=? WHERE id=?',
                              (now, now, int(existing['id'])))
                    updated = c.execute('SELECT join_events FROM subscriber_campaign_members WHERE id=?', (int(existing['id']),)).fetchone()
                    join_no = int(updated['join_events'] or 1) if updated else 1
                c.execute('DELETE FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=?', (cid, uid))
                c.commit()
                return refresh_campaign_state(cid, now), join_no
            memberships = int(c.execute(
                "SELECT COUNT(*) FROM subscriber_campaign_members m JOIN subscriber_campaigns x ON x.id=m.campaign_id "
                "WHERE m.telegram_user_id=? AND m.is_active=1 AND x.status IN ('active','retaining')", (uid,)).fetchone()[0])
            if not existing:
                c.execute(
                    'INSERT INTO subscriber_campaign_members(campaign_id,telegram_user_id,first_joined_at,last_joined_at,left_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target,target_eligible) VALUES(?,?,?, ?,0,1,?,?,?,?,1)',
                    (cid, uid, now, now, 1 if should_count else 0, now, now, 1 if should_count else 0)
                )
                join_no = 1 if should_count else 0
            else:
                c.execute(
                    "UPDATE subscriber_campaign_members SET is_active=1,left_at=0,last_joined_at=?,join_events=join_events+?,updated_at=?,last_checked_at=?,counts_toward_target=?,target_eligible=CASE WHEN target_eligible=1 THEN 1 ELSE 0 END,auto_join_blocked=0,auto_rejoin_last_error='' WHERE id=? AND is_active=0",
                    (now, 1 if should_count else 0, now, now, should_count, int(existing['id']))
                )
                updated = c.execute('SELECT join_events FROM subscriber_campaign_members WHERE id=?', (int(existing['id']),)).fetchone()
                join_no = int(updated['join_events'] or 0) if should_count and updated else 0
            c.execute('DELETE FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=?', (cid, uid))
            c.commit()
        except Exception:
            if c.in_transaction:
                c.rollback()
            raise
        finally:
            c.close()
    return refresh_campaign_state(cid, now), join_no


def record_membership_update(update: Any, now: int | None = None) -> list[dict[str, Any]]:
    """Record Bot API membership changes; no invite link is required for new orders."""
    now = int(now or time.time())
    chat_id = int(getattr(getattr(update, "chat", None), "id", 0) or 0)
    new_member = getattr(update, "new_chat_member", None)
    old_member = getattr(update, "old_chat_member", None)
    user = getattr(new_member, "user", None)
    user_id = int(getattr(user, "id", 0) or 0)
    if not chat_id or not user_id or getattr(user, "is_bot", False):
        return []
    was_present, is_present = member_is_present(old_member), member_is_present(new_member)
    notices: list[dict[str, Any]] = []

    if not was_present and is_present:
        # The real Bot API chat_member stream is the campaign ledger. Count
        # actual joins after order creation, including organic public joins.
        # Historical members are not fabricated from getChatMemberCount.
        # Once target is full, _record_join still remembers gate membership
        # but does not over-count the paid target.
        campaigns = db.all_rows(
            "SELECT c.* FROM subscriber_campaigns c WHERE c.chat_id=? "
            "AND c.status IN ('active','retaining') ORDER BY c.created_at,c.id LIMIT 1",
            (chat_id,))
        for campaign in campaigns:
            cid = int(campaign["id"])
            fresh = refresh_campaign_state(cid, now)
            if not fresh or fresh["status"] not in {"active", "retaining"}:
                continue
            existing = db.one(
                "SELECT is_active,join_events FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?",
                (cid, user_id))
            if existing and int(existing.get("is_active") or 0):
                continue  # Telegram duplicate/replayed update: idempotent.
            active_before = int(fresh["active_count"])
            refreshed, join_no = _record_join(campaign, user_id, now)
            if refreshed and join_no:
                join_notices = _notify_join(campaign, refreshed, user_id, join_no, now,
                    target_reached=active_before < int(campaign["target_count"]) <= int(refreshed["active_count"]))
                if join_notices:
                    join_notices[0]["rejoined"] = bool(existing)
                notices.extend(join_notices)

    elif was_present and not is_present:
        rows = db.all_rows(
            "SELECT c.*,m.id AS member_row_id,m.counts_toward_target AS member_counts_toward_target FROM subscriber_campaigns c JOIN subscriber_campaign_members m ON m.campaign_id=c.id "
            "WHERE c.chat_id=? AND m.telegram_user_id=? AND m.is_active=1 AND c.status IN ('active','retaining','paused')",
            (chat_id, user_id))
        for campaign in rows:
            cid = int(campaign["id"])
            # Expired contracts are immutable and cannot reopen on a late leave.
            fresh_before = refresh_campaign_state(cid, now)
            if not fresh_before or fresh_before["status"] not in {"active", "retaining", "paused"}:
                continue
            changed = db.execute_changes("UPDATE subscriber_campaign_members SET is_active=0,left_at=?,updated_at=?,last_checked_at=?,auto_rejoin_retry_after=0 WHERE id=? AND is_active=1",
                                         (now, now, now, int(campaign["member_row_id"])))
            if not changed:
                continue
            try:
                from . import missions as mission_service
                penalty = mission_service.handle_mission_member_leave(cid, user_id, now)
                if penalty:
                    notices.append({"telegram_id": user_id, "member_user_id": user_id, "kind": "mission_penalty", **penalty})
            except Exception:
                log.debug('mission leave penalty check failed', exc_info=True)
            refreshed = refresh_campaign_state(cid, now)
            if not refreshed:
                continue
            # Leaving a mandatory group revokes access for free users. Do not
            # grant the old permanent gate exemption; middleware will prompt for
            # rejoin or another current campaign on the next bot/API action.
            # No 72-hour prompt cooldown remains; pending rows control single-flight prompts.
            db.execute("INSERT INTO subscriber_gate_user_state(telegram_user_id,last_prompted_at,prompt_count,last_campaign_id,gate_exempt) "
                       "VALUES(?,?,0,?,0) ON CONFLICT(telegram_user_id) DO UPDATE SET last_prompted_at=excluded.last_prompted_at,gate_exempt=0,last_campaign_id=excluded.last_campaign_id",
                       (user_id, now, cid))
            link = f"https://t.me/{campaign['chat_username']}" if campaign.get("chat_username") else None
            counted_leave = bool(int(campaign.get("member_counts_toward_target") or 0))
            is_paused = refreshed.get('status') == 'paused'
            if is_paused:
                link = None  # a paused group cannot currently satisfy the mandatory gate
            if counted_leave:
                notice_title = "A’zo chiqdi — buyurtma pauzada" if is_paused else "A’zo chiqdi — saqlanish nazorati"
                notice_text = (f"{campaign['name']}: hisobga olingan a’zo chiqdi. Natija {refreshed['active_count']}/{campaign['target_count']}. "
                               "Saqlanish muddati davom etadi. Bo‘shagan joy qayta to‘ldiriladi; muddatning boshlanish va tugash vaqti o‘zgarmaydi.")
                db.create_notification(int(campaign["telegram_id"]), "campaign", notice_title,
                    notice_text, action_url=link, dedupe_key=f"campaign-leave:{cid}:{user_id}:{now//60}", created_at=now)
            preference = db.get_auto_sub_settings(user_id)
            connected = bool(db.one('SELECT telegram_id FROM accounts WHERE telegram_id=?', (user_id,)))
            notices.append({"telegram_id": int(campaign["telegram_id"]), "member_user_id": user_id,
                            "kind": "leave", "counted_leave": counted_leave,
                            "auto_subscribe_enabled": bool(preference.get('auto_subscribe')),
                            "account_connected": connected, "campaign_id": cid,
                            "campaign_status": str(refreshed.get('status') or campaign.get('status') or ''),
                            "active_count": int(refreshed["active_count"]), "target_count": int(campaign["target_count"]),
                            "group_link": link, "retention_days": int(campaign.get("retention_days") or 0),
                            "retention_remaining_seconds": max(0, int(refreshed.get("retention_started_at") or 0) + int(campaign.get("retention_days") or 0)*86400-now) if campaign.get("retention_started_at") and campaign.get("retention_days") else None})
    return notices


def mark_member_reconciled(campaign_id: int, telegram_user_id: int, present: bool, now: int | None = None) -> list[dict[str, Any]]:
    """Apply a scheduled membership reconciliation result."""
    now = int(now or time.time())
    cid, uid = int(campaign_id), int(telegram_user_id)
    row = db.one("SELECT c.*,m.* FROM subscriber_campaigns c JOIN subscriber_campaign_members m ON m.campaign_id=c.id WHERE c.id=? AND m.telegram_user_id=?", (cid, uid))
    if not row or row["status"] not in {"active", "retaining", "paused"}:
        return []
    was_active = bool(row.get("is_active"))
    is_counted = bool(row.get("counts_toward_target"))
    db.execute("UPDATE subscriber_campaign_members SET last_checked_at=? WHERE campaign_id=? AND telegram_user_id=?", (now, cid, uid))
    if present and row['status'] != 'paused' and (not was_active or (not is_counted and _active_count(cid) < int(row['target_count']))):
        campaign = db.one("SELECT * FROM subscriber_campaigns WHERE id=?", (cid,)) or row
        active_before = _active_count(cid)
        refreshed, join_no = _record_join(campaign, uid, now)
        if refreshed and join_no:
            target_reached = active_before < int(campaign["target_count"]) <= int(refreshed["active_count"])
            return _notify_join(campaign, refreshed, uid, join_no, now, target_reached=target_reached)
    if not present and was_active:
        fake_user = type("User", (), {"id": uid, "is_bot": False})()
        old = type("Member", (), {"status": "member", "user": fake_user})()
        new = type("Member", (), {"status": "left", "user": fake_user})()
        fake_update = type("Update", (), {"chat": type("Chat", (), {"id": int(row["chat_id"])})(), "old_chat_member": old, "new_chat_member": new, "invite_link": None})()
        return record_membership_update(fake_update, now)
    return []


def serialize_campaign(row: dict[str, Any]) -> dict[str, Any]:  # noqa: F811 - keep public API near lifecycle helpers
    r = dict(row)
    cid = int(r["id"])
    active = _active_count(cid)
    total = db.one("SELECT COALESCE(SUM(join_events),0) AS n,COALESCE(SUM(CASE WHEN join_events>0 THEN 1 ELSE 0 END),0) AS unique_n FROM subscriber_campaign_members WHERE campaign_id=?", (cid,)) or {}
    r.update(progress(active, int(r["target_count"]), int(total.get("n") or 0)))
    r["unique_joined"] = int(total.get("unique_n") or 0)
    r["left_members"] = max(0, r["unique_joined"]-active)
    access = db.one(
        "SELECT SUM(CASE WHEN is_active=1 AND counts_toward_target=0 THEN 1 ELSE 0 END) AS n "
        "FROM subscriber_campaign_members WHERE campaign_id=?", (cid,)
    ) or {}
    r["active_gate_only_members"] = int(access.get("n") or 0)
    started = int(r.get("retention_started_at") or 0)
    days = int(r.get("retention_days") or 0)
    expires = started + days*86400 if started and days else 0
    r["retention_remaining_seconds"] = max(0, expires-int(time.time())) if expires else None
    r["shortage_since"] = int(r.get("shortage_since") or 0)
    r["shortage_seconds"] = max(0, int(time.time())-r["shortage_since"]) if r["shortage_since"] else 0
    r["recruitment_open"] = r.get("status") in {"active", "retaining"} and active < int(r["target_count"]) and (not started or not days or int(time.time()) < started + days*86400)
    r["is_start_gate"] = bool(r["recruitment_open"])
    r["group_link"] = f"https://t.me/{r['chat_username']}" if r.get("chat_username") else None
    r.pop("current_invite_link", None)
    r.pop("post_lease_until", None)
    r.pop("last_shortage_notice_at", None)
    return r


def claim_due_posts(now: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
    now = int(now or time.time())
    rows = db.all_rows("SELECT * FROM subscriber_campaigns WHERE active_post_enabled=1 AND status IN ('active','retaining') AND next_post_at>0 AND next_post_at<=? AND COALESCE(post_lease_until,0)<? ORDER BY next_post_at LIMIT ?",
                       (now, now, max(1, min(100, int(limit)))))
    claimed = []
    for row in rows:
        changed = db.execute_changes("UPDATE subscriber_campaigns SET post_lease_until=?,updated_at=? WHERE id=? AND next_post_at<=? AND COALESCE(post_lease_until,0)<? AND status IN ('active','retaining')",
                                     (now+300, now, row["id"], now, now))
        if changed:
            claimed.append(row)
    return claimed


def mark_post_success(campaign_id: int, now: int | None = None) -> None:
    now = int(now or time.time())
    row = db.one("SELECT active_interval_hours FROM subscriber_campaigns WHERE id=?", (int(campaign_id),))
    if row:
        db.execute("UPDATE subscriber_campaigns SET last_post_at=?,next_post_at=?,post_lease_until=0,last_error=NULL,updated_at=? WHERE id=?",
                   (now, now+int(row["active_interval_hours"])*3600, now, int(campaign_id)))


def mark_post_error(campaign_id: int, error: str, now: int | None = None) -> None:
    now = int(now or time.time())
    db.execute("UPDATE subscriber_campaigns SET next_post_at=?,post_lease_until=0,last_error=?,updated_at=? WHERE id=?",
               (now+3600, str(error)[:500], now, int(campaign_id)))


def notify_owner(bot: Any, telegram_id: int, message: str, *, dedupe_key: str) -> None:
    db.create_notification(telegram_id, "campaign", "Obunachi buyurtmasi", message, dedupe_key=dedupe_key)


async def _reconcile_members(bot: Any, now: int) -> None:
    batch = min(50, max(1, _setting("subscriber_campaign_recheck_batch", 10)))
    interval = max(300, _setting("subscriber_campaign_recheck_interval_seconds", 900))
    # Pending users were observed as non-members before the gate was shown. If
    # they are now members, a missed chat_member update can safely be recovered.
    pending_limit = max(1, batch // 2)
    pending = db.all_rows(
        "SELECT p.campaign_id,p.telegram_user_id,c.chat_id FROM subscriber_gate_pending p "
        "JOIN subscriber_campaigns c ON c.id=p.campaign_id "
        "WHERE c.status IN ('active','retaining') AND c.active_count<c.target_count "
        "AND COALESCE(p.last_checked_at,0)<=? ORDER BY p.prompted_at LIMIT ?",
        (now-interval, pending_limit))
    checked = 0
    for item in pending:
        if checked >= batch:
            break
        checked += 1
        try:
            member = await bot.get_chat_member(int(item["chat_id"]), int(item["telegram_user_id"]))
            if member_is_present(member):
                record_start_gate_join(int(item["campaign_id"]), int(item["telegram_user_id"]), now)
            else:
                db.execute("UPDATE subscriber_gate_pending SET last_checked_at=? WHERE campaign_id=? AND telegram_user_id=?",
                           (now, int(item["campaign_id"]), int(item["telegram_user_id"])))
        except Exception as exc:
            db.execute("UPDATE subscriber_gate_pending SET last_checked_at=? WHERE campaign_id=? AND telegram_user_id=?",
                       (now, int(item["campaign_id"]), int(item["telegram_user_id"])))
            log.debug("campaign pending reconciliation failed: %s", type(exc).__name__)

    remaining = max(0, batch-checked)
    if not remaining:
        return
    members = db.all_rows(
        "SELECT m.campaign_id,m.telegram_user_id,c.chat_id FROM subscriber_campaign_members m "
        "JOIN subscriber_campaigns c ON c.id=m.campaign_id "
        "WHERE c.status IN ('active','retaining','paused') AND COALESCE(m.last_checked_at,0)<=? "
        "ORDER BY COALESCE(m.last_checked_at,0),m.updated_at LIMIT ?",
        (now-interval, remaining))
    for item in members:
        try:
            member = await bot.get_chat_member(int(item["chat_id"]), int(item["telegram_user_id"]))
            notices = mark_member_reconciled(int(item["campaign_id"]), int(item["telegram_user_id"]), member_is_present(member), now)
            await _deliver_member_notices(bot, notices)
        except Exception as exc:
            db.execute("UPDATE subscriber_campaign_members SET last_checked_at=? WHERE campaign_id=? AND telegram_user_id=?",
                       (now, int(item["campaign_id"]), int(item["telegram_user_id"])))
            log.debug("campaign member reconciliation failed: %s", type(exc).__name__)


async def _prompt_waiting_users(bot: Any, now: int, limit: int = 5) -> int:
    """Prompt users for unreserved vacancies, including replacements during retention.

    A slot is reserved before the message is sent. The original retention deadline
    never resets; a replacement only restores the missing active headcount.
    """
    campaigns = db.all_rows(
        "SELECT id FROM subscriber_campaigns WHERE status IN ('active','retaining') "
        "ORDER BY RANDOM()"
    )
    if not campaigns:
        return 0
    try:
        import os
        admin_ids = {int(x.strip()) for x in os.getenv('ADMIN_IDS', '').split(',') if x.strip().isdigit()}
    except Exception:
        admin_ids = set()
    prompted = 0
    checked_total = 0
    max_checks_per_tick = 20
    cutoff = 0
    for item in campaigns:
        if prompted >= max(1, int(limit)) or checked_total >= max_checks_per_tick:
            break
        cid = int(item['id'])
        campaign = refresh_campaign_state(cid, now)
        if not campaign or campaign.get('status') not in {'active', 'retaining'}:
            continue
        active = int(campaign.get('active_count') or 0)
        target = int(campaign.get('target_count') or 0)
        if active >= target:
            continue  # Recruit only while the paid headcount has a real vacancy.
        reserved = int((db.one(
            "SELECT COUNT(*) AS n FROM subscriber_gate_pending WHERE campaign_id=? AND prompted_at>0",
            (cid,),
        ) or {}).get('n') or 0)
        slots_to_reserve = max(0, target-active-reserved)
        if not slots_to_reserve:
            continue

        admin_clause = ''
        admin_params: list[int] = []
        if admin_ids:
            admin_clause = " AND u.telegram_id NOT IN (" + ",".join("?" for _ in admin_ids) + ") "
            admin_params = sorted(admin_ids)
        candidates_sql = (
            "SELECT u.telegram_id FROM users u "
            "LEFT JOIN subscriber_gate_user_state gs ON gs.telegram_user_id=u.telegram_id "
            "WHERE u.telegram_id<>? AND COALESCE(u.premium_until,0)<=? " + admin_clause + " "
            "AND NOT EXISTS (SELECT 1 FROM subscriber_campaign_members m "
            "  JOIN subscriber_campaigns x ON x.id=m.campaign_id "
            "  WHERE m.telegram_user_id=u.telegram_id AND m.is_active=1 AND x.status IN ('active','retaining') "
            "  AND m.campaign_id=?) "
            "AND NOT EXISTS (SELECT 1 FROM subscriber_gate_pending p "
            "  JOIN subscriber_campaigns x3 ON x3.id=p.campaign_id "
            "  WHERE p.telegram_user_id=u.telegram_id AND x3.status IN ('active','retaining') "
            "  AND p.prompted_at>?) "
            "ORDER BY COALESCE(gs.last_prompted_at,0),u.created_at,u.telegram_id LIMIT ?"
        )
        candidates = db.all_rows(
            candidates_sql,
            (int(campaign['telegram_id']), now, *admin_params,
             cid, cutoff,
             max(1, min(30, max_checks_per_tick-checked_total))),
        )
        campaign_prompted = 0
        for candidate in candidates:
            if prompted >= max(1, int(limit)) or checked_total >= max_checks_per_tick:
                break
            if campaign_prompted >= slots_to_reserve:
                break
            uid = int(candidate['telegram_id'])
            if uid in admin_ids:
                continue
            checked_total += 1
            try:
                member = await bot.get_chat_member(int(campaign['chat_id']), uid)
            except Exception as exc:
                mark_gate_attempt_deferred(uid, now, 900)
                log.debug('campaign recruitment member check deferred user=%s error=%s', uid, type(exc).__name__)
                continue
            if member_is_present(member):
                # Already-present members satisfy the gate but do not create a
                # paid acquisition and therefore do not consume a reserved slot.
                record_existing_member_access(cid, uid, now)
                continue
            if not mark_gate_prompted(cid, uid, now):
                # Another join/prompt may have filled or reserved the remaining
                # vacancy after the candidate query. Re-read before continuing.
                current = refresh_campaign_state(cid, now)
                current_active = int((current or {}).get('active_count') or 0)
                current_reserved = int((db.one(
                    "SELECT COUNT(*) AS n FROM subscriber_gate_pending WHERE campaign_id=? AND prompted_at>0",
                    (cid,),
                ) or {}).get('n') or 0)
                if not current or current_active + current_reserved >= int(current.get('target_count') or 0):
                    break
                continue

            group_username = str(campaign.get('chat_username') or '').strip().lstrip('@')
            group_url = f'https://t.me/{group_username}' if group_username else None
            keyboard = None
            if group_url:
                try:
                    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
                    keyboard = InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text='Majburiy guruhga qo‘shilish', url=group_url)],
                        [InlineKeyboardButton(text='A’zolikni tekshirish', callback_data=f'gatecheck:{cid}')],
                    ])
                except Exception:
                    keyboard = None
            title = str(campaign.get('chat_title') or 'majburiy guruh')
            text = (
                f"Reklama Manager’dan bepul tarifda foydalanish uchun «{title}» guruhiga a’zo bo‘lish talab qilinadi. "
                "Auto-obuna standart yoqilgan: ulangan akkaunt bo‘lsa, bot avtomatik qo‘shadi. "
                "Auto-obunani o‘chirgan bo‘lsangiz, guruhga o‘zingiz qo‘shiling va a’zolikni tekshiring. "
                "Premium tarifida majburiy guruh talabi yo‘q."
            )
            try:
                sent_message = await bot.send_message(uid, text, reply_markup=keyboard)
                message_id = int(getattr(sent_message, 'message_id', 0) or 0)
                if message_id:
                    record_gate_prompt_message(cid, uid, message_id, now)
                prompted += 1
                campaign_prompted += 1
                # A different user may have filled the final place while the
                # Telegram send request was in flight. Close this message before
                # leaving the scheduler tick if the order is now full.
                after_send = refresh_campaign_state(cid, int(time.time()))
                if (after_send and (after_send.get('status') not in {'active', 'retaining'}
                        or int(after_send.get('active_count') or 0) >= int(after_send.get('target_count') or 0))):
                    await _close_campaign_prompts(bot, cid, int(time.time()))
                    break
            except Exception as exc:
                # Release the reservation when delivery definitively failed.
                db.execute("DELETE FROM subscriber_gate_pending WHERE campaign_id=? AND telegram_user_id=?", (cid, uid))
                db.execute(
                    "UPDATE subscriber_gate_user_state SET last_prompted_at=? WHERE telegram_user_id=?",
                    (now, uid),
                )
                log.debug('campaign recruitment prompt could not be delivered user=%s error=%s', uid, type(exc).__name__)
    return prompted


async def _deliver_member_notices(bot: Any, notices: list[dict[str, Any]]) -> None:
    for notice in notices:
        kind = notice.get('kind')
        cid = int(notice.get('campaign_id') or 0)
        campaign = db.one("SELECT name,retention_days,retention_started_at,chat_title FROM subscriber_campaigns WHERE id=?", (cid,)) or {}
        if kind == 'mission_penalty':
            uid = int(notice['uid'])
            v = int(notice['violations'])
            title = str(notice.get('chat_title') or 'Guruh')
            if v == 1:
                msg = f"⚠️ «{title}» missiya guruhidan muddatidan oldin chiqib ketdingiz (1-qoidabuzarlik). Jarima sifatida mukofotning 50% i chegirildi; joriy balans: {notice['balance']}."
            elif v == 2:
                msg = f"🚨 «{title}» missiya guruhidan muddatidan oldin chiqib ketdingiz (2-qoidabuzarlik). Hisobingizdagi barcha mablag‘ olinib, {notice['balance']} qarz yozildi."
            else:
                msg = f"⛔ «{title}» missiya guruhidan 3-marta muddatidan oldin chiqib ketdingiz. Premium tarifi bekor qilindi va 3 oydan (90 kundan) kichik Premium olish cheklandi."
            try:
                await bot.send_message(uid, msg)
            except Exception:
                pass
            db.create_notification(uid, 'mission', 'Missiya jarimasi', msg, dedupe_key=f"mpen:{notice['mission_id']}:{v}")
            continue
        if kind == 'leave':
            remaining = notice.get('retention_remaining_seconds')
            remaining_text = (f"Saqlanish hisoblagichida {math.ceil(int(remaining)/86400)} kuncha qoldi. "
                              if remaining is not None else "Saqlanish muddati hali boshlanmagan. ")
            group_link = notice.get('group_link')
            paused = notice.get('campaign_status') == 'paused'
            auto_on = bool(notice.get('auto_subscribe_enabled'))
            uid = int(notice['member_user_id'])
            # Auto-ON users are handled immediately by process_auto_subscribe_queue
            # in the chat_member handler. Do not send a misleading manual invite first.
            if not auto_on or paused:
                try:
                    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
                except ImportError:
                    InlineKeyboardMarkup = InlineKeyboardButton = None
                rows = []
                if InlineKeyboardButton:
                    if group_link and not paused:
                        rows.append([InlineKeyboardButton(text='Majburiy guruhga qo‘shilish', url=group_link)])
                    if auto_on:
                        rows.append([InlineKeyboardButton(text='Auto-obunani o‘chirish', callback_data='autosub:off')])
                keyboard = InlineKeyboardMarkup(inline_keyboard=rows) if rows and InlineKeyboardMarkup else None
                if paused:
                    body = (f"Siz «{campaign.get('name') or 'obuna buyurtmasi'}» guruhidan chiqdingiz. {remaining_text}"
                            "Buyurtma pauzada, shu guruh hozir majburiy obunani bajarmaydi. /start orqali faol guruh tekshiriladi.")
                elif auto_on and not notice.get('account_connected'):
                    body = (f"Siz «{campaign.get('name') or 'obuna buyurtmasi'}» guruhidan chiqdingiz. {remaining_text}"
                            "Auto-obuna yoqilgan, lekin Telegram akkauntingiz ulanmagan. Akkauntni ulang yoki Auto-obunani o‘chirib, guruhga qo‘lda qo‘shiling. "
                            "Botdan bepul foydalanish uchun kamida bitta faol majburiy guruh a’zoligi tekshiriladi.")
                else:
                    body = (f"Siz «{campaign.get('name') or 'obuna buyurtmasi'}» guruhidan chiqdingiz. {remaining_text}"
                            "Auto-obuna o‘chirilgan. Bo‘shagan joy boshqa foydalanuvchi bilan to‘ldiriladi. "
                            "Botdan bepul foydalanish uchun faol majburiy guruhga o‘zingiz a’zo bo‘ling va /start ni bosing.")
                try:
                    await bot.send_message(uid, body, reply_markup=keyboard)
                except Exception as exc:
                    log.debug("campaign leaver notice DM unavailable user=%s error=%s", uid, type(exc).__name__)
            if notice.get('counted_leave'):
                try:
                    if paused:
                        owner_text = (f"⚠️ {campaign.get('name') or 'Buyurtma'}: hisobga olingan a’zo chiqdi. "
                                      f"Natija {notice['active_count']}/{notice['target_count']}. Buyurtma pauzada; muddat hisoblagichi davom etadi.")
                    else:
                        owner_text = (f"⚠️ {campaign.get('name') or 'Buyurtma'}: hisobga olingan a’zo chiqdi. "
                                      f"Natija {notice['active_count']}/{notice['target_count']}. Bo‘shagan joy shu saqlanish davri ichida qayta to‘ldiriladi; "
                                      "boshlang‘ich muddat o‘zgarmaydi.")
                    await bot.send_message(int(notice['telegram_id']), owner_text)
                except Exception:
                    log.debug("campaign owner leave notice delivery failed", exc_info=True)
        elif kind == 'target':
            await _close_campaign_prompts(bot, cid, int(time.time()))
            try:
                await bot.send_message(int(notice['telegram_id']), f"🎯 Buyurtma to‘ldi: {notice['active_count']}/{notice['target_count']}. Yangi takliflar to‘xtatildi; eski taklif xabarlari yopilmoqda. Belgilangan saqlanish hisoblagichi boshlandi.")
            except Exception:
                log.debug("campaign target notice delivery failed", exc_info=True)
        else:
            try:
                await bot.send_message(int(notice['telegram_id']), f"✅ Buyurtma bo‘yicha faol a’zolar: {notice['active_count']}/{notice['target_count']}.")
            except Exception:
                log.debug("campaign member notice delivery failed", exc_info=True)




def _campaign_url(campaign: dict[str, Any]) -> str:
    username = str(campaign.get('chat_username') or '').lstrip('@')
    return f'https://t.me/{username}' if username else ''


def _auto_sub_keyboard(enabled: bool = True) -> dict[str, Any]:
    if enabled:
        return {'inline_keyboard': [[{'text': '🔕 Auto-obunani o‘chirish', 'callback_data': 'autosub:off'}]]}
    return {'inline_keyboard': [[{'text': '🔔 Auto-obunani yoqish', 'callback_data': 'autosub:on'}]]}


async def _apply_post_join_preferences(client: Any, entity: Any, settings: dict[str, Any]) -> None:
    if settings.get('auto_mute'):
        try:
            from telethon.tl.functions.account import UpdateNotifySettingsRequest
            from telethon.tl.types import InputNotifyPeer, InputPeerNotifySettings
            peer = await client.get_input_entity(entity)
            await client(UpdateNotifySettingsRequest(
                peer=InputNotifyPeer(peer=peer),
                settings=InputPeerNotifySettings(silent=True, mute_until=2147483647),
            ))
        except Exception:
            log.debug('auto_mute failed', exc_info=True)
    if settings.get('auto_archive'):
        try:
            from telethon.tl.functions.folders import EditPeerFoldersRequest
            from telethon.tl.types import InputFolderPeer
            peer = await client.get_input_entity(entity)
            await client(EditPeerFoldersRequest(folder_peers=[InputFolderPeer(peer=peer, folder_id=1)]))
        except Exception:
            log.debug('auto_archive failed', exc_info=True)


def _defer_auto_rejoin(campaign_id: int, telegram_user_id: int, retry_after: int, *, is_rejoin: bool, error: str = '') -> None:
    """Defer only a failed rejoin; successful new joins use the separate user cooldown."""
    if not is_rejoin:
        return
    db.execute(
        'UPDATE subscriber_campaign_members SET auto_rejoin_retry_after=?,auto_rejoin_last_error=?,updated_at=? WHERE campaign_id=? AND telegram_user_id=? AND is_active=0',
        (max(0, int(retry_after)), str(error or ''), int(time.time()), int(campaign_id), int(telegram_user_id)),
    )


async def _telethon_membership_present(client: Any, entity: Any) -> bool:
    """Ask the connected MTProto account itself whether it belongs to entity.

    Bot API membership for the Web App owner is not sufficient: the linked
    Telethon session could belong to a different Telegram account. A missing
    participant is a normal False result; transport/permission errors are
    raised so callers fail closed instead of inventing a successful rejoin.
    """
    try:
        permissions = await asyncio.wait_for(client.get_permissions(entity, 'me'), timeout=15)
        return permissions is not None
    except Exception as exc:
        if type(exc).__name__ in {
            'UserNotParticipantError', 'ChannelParticipantNotFoundError',
            'ParticipantIdInvalidError',
        }:
            return False
        raise


async def _bot_membership_present(bot: Any, chat_id: int, telegram_user_id: int) -> bool:
    member = await asyncio.wait_for(
        bot.get_chat_member(int(chat_id), int(telegram_user_id)), timeout=12
    )
    return member_is_present(member)


async def _join_campaign_via_userbot(bot: Any, uid: int, campaign: dict[str, Any], now: int, *, is_rejoin: bool = False) -> bool:
    """Join and report success only after the exact linked account is verified twice.

    The account owner ID, encrypted-session Telegram ID, Telethon get_me ID,
    campaign peer ID, Telethon participant check and Bot API check must all
    agree. This prevents a different/stale session or a Bot API check of the
    wrong user from producing a fake "rejoined" notification.
    """
    from .security import client_pool
    cid = int(campaign['id'])
    uid = int(uid)
    settings = db.get_auto_sub_settings(uid)
    fresh = refresh_campaign_state(cid, now)
    if (not fresh or fresh.get('status') not in {'active', 'retaining'}
            or int(fresh.get('active_count') or 0) >= int(fresh.get('target_count') or 0)):
        return False
    started = int(fresh.get('retention_started_at') or 0)
    days = int(fresh.get('retention_days') or 0)
    retention_open = not (started and days and now >= started + days * 86400)
    account = db.one('SELECT tg_user_id FROM accounts WHERE telegram_id=?', (uid,))
    connected_account = bool(account)
    decision = auto_subscribe_policy(
        auto_subscribe=bool(settings.get('auto_subscribe')),
        account_connected=connected_account,
        campaign_status=str(fresh.get('status') or ''),
        slot_available=True,
        retention_open=retention_open,
        is_rejoin=is_rejoin,
    )
    if decision not in {'auto_join', 'auto_rejoin'}:
        return False

    had_pending = has_pending_gate(cid, uid, now)
    reserved = mark_gate_prompted(cid, uid, now)
    if not reserved and not had_pending:
        return False

    def failed(error: str, delay: int = 120) -> bool:
        clear_pending_gate(cid, uid)
        _defer_auto_rejoin(cid, uid, now + max(30, int(delay)), is_rejoin=is_rejoin, error=error)
        log.warning('Auto-subscribe not confirmed uid=%s campaign=%s error=%s', uid, cid, error)
        return False

    try:
        client = await asyncio.wait_for(client_pool.get(uid), timeout=20)
        me = await asyncio.wait_for(client.get_me(), timeout=12)
        me_id = int(getattr(me, 'id', 0) or 0)
        stored_id = int((account or {}).get('tg_user_id') or 0)
        if not me_id or me_id != uid or stored_id != uid or me_id != stored_id:
            return failed(
                f'AccountIdentityMismatch:owner={uid}:stored={stored_id}:session={me_id}',
                6 * 3600,
            )

        username = str(fresh.get('chat_username') or '').strip().lstrip('@')
        target_ref: Any = username or int(fresh['chat_id'])
        entity = await asyncio.wait_for(client.get_entity(target_ref), timeout=15)
        resolved_chat_id = int(await asyncio.wait_for(client.get_peer_id(entity), timeout=12))
        if resolved_chat_id != int(fresh['chat_id']):
            return failed(
                f'TargetIdentityMismatch:expected={int(fresh["chat_id"])}:resolved={resolved_chat_id}',
                6 * 3600,
            )

        # Read both Telegram views before acting. A mismatch is not success and
        # must not be "fixed" by simply writing is_active=1 into SQLite.
        userbot_present = await _telethon_membership_present(client, entity)
        bot_present = await _bot_membership_present(bot, int(fresh['chat_id']), uid)
        if userbot_present != bot_present:
            return failed(
                f'MembershipMismatch:mtproto={int(userbot_present)}:bot_api={int(bot_present)}',
                120,
            )
        already_member = userbot_present and bot_present

        if not already_member:
            from telethon.tl.functions.channels import JoinChannelRequest
            try:
                await asyncio.wait_for(client(JoinChannelRequest(entity)), timeout=25)
            except Exception as exc:
                name = type(exc).__name__
                if name == 'UserAlreadyParticipantError':
                    # This exception is not proof by itself. Continue to both
                    # independent membership checks below.
                    pass
                elif name == 'FloodWaitError':
                    wait_sec = int(getattr(exc, 'seconds', 60) or 60)
                    db.update_auto_sub_settings(uid, cooldown_until=now + wait_sec + 15)
                    return failed(f'{name}:floodwait', wait_sec + 15)
                elif name in {'UserBannedInChannelError', 'ChatWriteForbiddenError', 'ChannelPrivateError'}:
                    db.execute(
                        "INSERT INTO subscriber_campaign_members(campaign_id,telegram_user_id,first_joined_at,last_joined_at,left_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target,target_eligible,auto_join_blocked,auto_rejoin_last_error) "
                        "VALUES(?,?,?,?,0,0,0,?,?,0,0,1,?) "
                        "ON CONFLICT(campaign_id,telegram_user_id) DO UPDATE SET auto_join_blocked=1,auto_rejoin_last_error=excluded.auto_rejoin_last_error,updated_at=excluded.updated_at",
                        (cid, uid, now, now, now, now, name),
                    )
                    clear_pending_gate(cid, uid)
                    return False
                elif name == 'ChannelsTooMuchError':
                    db.update_auto_sub_settings(uid, cooldown_until=now + 6 * 3600)
                    return failed(f'{name}:channel_limit', 6 * 3600)
                else:
                    db.update_auto_sub_settings(uid, cooldown_until=now + 120)
                    return failed(f'{name}:join_request', 120)

            try:
                await _apply_post_join_preferences(client, entity, settings)
            except Exception as exc:
                # Archiving/muting is optional; it must never alter membership
                # truth or prevent the mandatory confirmation below.
                log.info('Post-join preference skipped uid=%s campaign=%s error=%s', uid, cid, type(exc).__name__)

        # JoinChannelRequest's return value is not accepted as proof. Verify the
        # actual signed-in account over MTProto and the same Telegram user over
        # Bot API. Retry Bot API briefly for Telegram update propagation.
        confirmed = False
        last_state = 'not_member'
        for attempt in range(3):
            userbot_present = await _telethon_membership_present(client, entity)
            bot_present = await _bot_membership_present(bot, int(fresh['chat_id']), uid)
            if userbot_present and bot_present:
                confirmed = True
                break
            if userbot_present != bot_present:
                last_state = f'mismatch_mtproto={int(userbot_present)}_bot_api={int(bot_present)}'
            else:
                last_state = 'both_not_member'
            if attempt < 2:
                await asyncio.sleep(0.7)
        if not confirmed:
            return failed(f'NotConfirmed:{last_state}', 120)

    except Exception as exc:
        name = type(exc).__name__
        delay = 120
        if name in {'FloodWaitError', 'ChannelsTooMuchError'}:
            delay = max(120, int(getattr(exc, 'seconds', 0) or 0) + 15)
        db.update_auto_sub_settings(uid, cooldown_until=now + delay)
        return failed(f'{name}:verification', delay)

    # Only now is it safe to mutate the campaign ledger or send a success text.
    accepted = record_start_gate_join(cid, uid, now) if (had_pending or reserved) else record_existing_member_access(cid, uid, now)
    if not accepted:
        return failed('LedgerRejected:slot_or_pending_changed', 120)
    await close_user_campaign_prompt(bot, cid, uid, now)
    db.update_auto_sub_settings(uid, cooldown_until=now + 90)
    if int(accepted.get('active_count') or 0) >= int(accepted.get('target_count') or 0):
        await _close_campaign_prompts(bot, cid, now)

    if is_rejoin:
        today = now // 86400
        db.execute(
            "UPDATE subscriber_campaign_members SET auto_rejoin_day=?, auto_rejoin_retry_after=0, auto_rejoin_last_error='', "
            "auto_rejoin_count=CASE WHEN auto_rejoin_day=? THEN auto_rejoin_count+1 ELSE 1 END "
            "WHERE campaign_id=? AND telegram_user_id=?",
            (today, today, cid, uid),
        )

    title = str(fresh.get('chat_title') or 'Guruh/kanal')
    url = _campaign_url(fresh)
    safe_title = title.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    link_html = f'<a href="{url}">{safe_title}</a>' if url else f'<b>{safe_title}</b>'
    if already_member:
        bot_text = (
            f'✅ {link_html} guruhida Telegram akkauntingiz a’zoligi ikki tekshiruv orqali tasdiqlandi.\n\n'
            'Siz allaqachon guruhda edingiz; bot qayta qo‘shish so‘rovini yubormadi.'
        )
        notif_title = f'A’zolik tasdiqlandi: {title}'
        notif_body = f'{title} guruhida ulangan Telegram akkauntingiz a’zoligi tasdiqlandi; yangi qo‘shilish bajarilmadi.'
    elif is_rejoin:
        bot_text = (
            f'🔄 Siz {link_html} guruhiga qayta qo‘shildingiz. Telegram akkauntingiz a’zoligi MTProto va Bot API orqali tasdiqlandi.\n\n'
            'Auto-obunani o‘chirmoqchi bo‘lsangiz, quyidagi tugmani bosing.'
        )
        notif_title = f'Qayta qo‘shilish tasdiqlandi: {title}'
        notif_body = f'{title} guruhiga qayta qo‘shilish bajarildi va ikki mustaqil tekshiruvda tasdiqlandi.'
    else:
        bot_text = (
            f'✅ Siz {link_html} guruhiga avtomatik qo‘shildingiz. Telegram akkauntingiz a’zoligi ikki tekshiruv orqali tasdiqlandi.\n\n'
            'Auto-obunani o‘chirmoqchi bo‘lsangiz, quyidagi tugmani bosing.'
        )
        notif_title = f'Obuna tasdiqlandi: {title}'
        notif_body = f'{title} guruhiga avtomatik qo‘shilish bajarildi va ikki mustaqil tekshiruvda tasdiqlandi.'

    db.create_notification(
        uid, 'auto_subscribe', notif_title, notif_body,
        action_url=url or None,
        dedupe_key=f'autosub:{cid}:{uid}:{now // 60}',
        metadata={'campaign_id': cid, 'url': url, 'is_rejoin': is_rejoin,
                  'mtproto_verified': True, 'bot_api_verified': True,
                  'already_member_before_join': bool(already_member)},
    )
    try:
        await bot.send_message(uid, bot_text, parse_mode='HTML', reply_markup=_auto_sub_keyboard(True), disable_web_page_preview=True)
    except Exception:
        log.debug('auto-subscribe bot notice failed', exc_info=True)
    return True


async def process_auto_subscribe_queue(bot: Any, now: int | None = None, limit: int = 4) -> int:
    """Restore opted-in leavers first, then fill remaining live vacancies with eligible users."""
    now = int(now or time.time())
    joined_total = 0
    try:
        import os
        admin_ids = {int(x.strip()) for x in os.getenv('ADMIN_IDS', '').split(',') if x.strip().isdigit()}
    except Exception:
        admin_ids = set()

    # 1. Retention rejoins: members who left an active/retaining campaign that still needs retention count.
    rejoin_rows = db.all_rows(
        "SELECT m.campaign_id, m.telegram_user_id, m.auto_rejoin_day, m.auto_rejoin_count "
        "FROM subscriber_campaign_members m "
        "JOIN subscriber_campaigns c ON c.id=m.campaign_id "
        "JOIN users u ON u.telegram_id=m.telegram_user_id "
        "JOIN accounts a ON a.telegram_id=m.telegram_user_id "
        "WHERE m.is_active=0 AND m.auto_join_blocked=0 AND c.status IN ('active','retaining') "
        "AND c.active_count<c.target_count AND c.telegram_id<>m.telegram_user_id "
        "AND u.auto_subscribe=1 AND u.auto_subscribe_consent=1 "
        "AND COALESCE(m.auto_rejoin_retry_after,0)<=? "
        "ORDER BY m.left_at DESC LIMIT ?",
        (now, max(1, int(limit)))
    )
    today = now // 86400
    for row in rejoin_rows:
        if joined_total >= limit:
            break
        uid = int(row['telegram_user_id'])
        cid = int(row['campaign_id'])
        if uid in admin_ids or _premium_user(uid):
            continue
        campaign = refresh_campaign_state(cid, now)
        if not campaign or campaign.get('status') not in {'active', 'retaining'}:
            continue
        started = int(campaign.get('retention_started_at') or 0)
        days = int(campaign.get('retention_days') or 0)
        if started and days and now >= started + days * 86400:
            continue
        if int(campaign.get('active_count') or 0) >= int(campaign.get('target_count') or 0):
            continue
        if await _join_campaign_via_userbot(bot, uid, campaign, now, is_rejoin=True):
            joined_total += 1

    if joined_total >= limit:
        return joined_total

    # 2. New joins for open campaigns (active_count < target_count).
    open_campaigns = db.all_rows(
        "SELECT * FROM subscriber_campaigns WHERE status IN ('active','retaining') AND active_count<target_count "
        "AND (COALESCE(retention_started_at,0)=0 OR retention_days=0 OR retention_started_at + retention_days*86400>?) "
        "ORDER BY RANDOM() LIMIT 100", (now,)
    )
    if not open_campaigns:
        return joined_total

    candidates = db.all_rows(
        "SELECT u.telegram_id FROM users u "
        "JOIN accounts a ON a.telegram_id=u.telegram_id "
        "WHERE u.auto_subscribe=1 AND u.auto_subscribe_consent=1 AND u.auto_join_cooldown_until<=? "
        "ORDER BY u.auto_join_cooldown_until ASC, u.updated_at DESC LIMIT 20",
        (now,),
    )
    for cand in candidates:
        if joined_total >= limit:
            break
        uid = int(cand['telegram_id'])
        if uid in admin_ids or _premium_user(uid):
            continue
        for camp in open_campaigns:
            cid = int(camp['id'])
            if int(camp['telegram_id']) == uid:
                continue
            existing = db.one(
                'SELECT is_active, auto_join_blocked FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                (cid, uid),
            )
            if existing and (int(existing.get('is_active') or 0) or int(existing.get('auto_join_blocked') or 0)):
                continue
            fresh = refresh_campaign_state(cid, now)
            if not fresh or fresh.get('status') not in {'active', 'retaining'}:
                continue
            if int(fresh.get('active_count') or 0) >= int(fresh.get('target_count') or 0):
                continue
            if await _join_campaign_via_userbot(bot, uid, fresh, now, is_rejoin=False):
                joined_total += 1
                break
    return joined_total


async def scheduler(bot: Any, stop_event: asyncio.Event) -> None:
    """24/7 update/reconciliation, fixed retention, queue activation and optional posts."""
    while not stop_event.is_set():
        now = int(time.time())
        try:
            for row in db.all_rows("SELECT * FROM subscriber_campaigns WHERE status IN ('active','retaining','paused')"):
                old_status = str(row["status"])
                refreshed = refresh_campaign_state(int(row["id"]), now)
                if refreshed and old_status != "completed" and refreshed["status"] == "completed":
                    notify_owner(bot, int(row["telegram_id"]),
                        f"{row['name']}: {row['retention_days']} kunlik shartnoma muddati tugadi. Hisob yakunlandi; endi bu buyurtmaga yangi a’zo yig‘ilmaydi.",
                        dedupe_key=f"campaign-complete:{row['id']}")
            # Notify the order owner if a vacancy has remained open for 3+ days.
            reminder_days = min(30, max(1, _setting("subscriber_campaign_shortage_remind_days", 3)))
            for row in db.all_rows("SELECT * FROM subscriber_campaigns WHERE status IN ('active','retaining') AND active_count<target_count AND shortage_since>0"):
                last_notice = int(row.get("last_shortage_notice_at") or 0)
                if now-int(row["shortage_since"]) >= reminder_days*86400 and now-last_notice >= reminder_days*86400:
                    db.execute("UPDATE subscriber_campaigns SET last_shortage_notice_at=?,updated_at=? WHERE id=?",
                               (now, now, int(row["id"])))
                    notify_owner(bot, int(row["telegram_id"]),
                        f"{row['name']}: {reminder_days} kundan beri {int(row['target_count'])-int(row['active_count'])} ta joy bo‘sh. Saqlanish muddati davomida bo‘sh joyni to‘ldirish ishlaydi.",
                        dedupe_key=f"campaign-shortage:{row['id']}:{now//(reminder_days*86400)}")
            await _close_stopped_campaign_prompts(bot, now, limit=100)
            await _prompt_waiting_users(bot, now, limit=5)
            await _reconcile_members(bot, now)
            await process_auto_subscribe_queue(bot, now, limit=4)
            from . import missions as mission_service
            await mission_service.process_auto_mission_queue(bot, now, limit=5)
            for row in claim_due_posts(now):
                try:
                    await bot.send_message(int(row["chat_id"]), str(row["active_post_text"] or ""))
                    mark_post_success(int(row["id"]), int(time.time()))
                except Exception as exc:
                    mark_post_error(int(row["id"]), f"{type(exc).__name__}: {str(exc)[:350]}")
                    db.create_notification(int(row["telegram_id"]), "campaign", "Faollik posti yuborilmadi",
                        f"{row['chat_title']}: bot xabar yubora olmadi. Bot admin huquqi va yuborish ruxsatlarini tekshiring. Xato: {type(exc).__name__}.",
                        dedupe_key=f"campaign-post-error:{row['id']}:{now//3600}")
        except Exception:
            log.exception("subscriber campaign scheduler iteration failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=15)
        except asyncio.TimeoutError:
            pass
