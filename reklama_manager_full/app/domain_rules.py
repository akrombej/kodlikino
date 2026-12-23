"""Deterministic domain decisions shared by QA scenario generation and runtime design.

This module deliberately contains no Telegram calls. It models safe decisions that
can be tested offline and then called by integrations where appropriate.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True)
class QuotaDecision:
    allowed: bool
    remaining: int
    reason: str


def quota_decision(used: int, cap: int) -> QuotaDecision:
    used = max(0, int(used))
    cap = max(0, int(cap))
    return QuotaDecision(used < cap, max(0, cap - used), 'available' if used < cap else 'limit_reached')


def should_start_countdown(active_count: int, target_count: int) -> bool:
    target = max(1, int(target_count))
    return max(0, int(active_count)) >= target


def campaign_progress(active_count: int, total_joined: int, target_count: int) -> dict[str, int | bool]:
    target = max(1, int(target_count))
    active = max(0, int(active_count))
    total = max(active, int(total_joined))
    return {
        'active': active,
        'historical_joined': total,
        'target': target,
        'remaining_slots': max(0, target - active),
        'progress_percent': min(100, int(active * 100 / target)),
        'countdown_started': active >= target,
    }


def membership_event_decision(event: str, participant_consented: bool = False) -> dict[str, Any]:
    """Never auto-add or silently re-add a participant who left voluntarily."""
    event = str(event)
    if event == 'joined':
        return {'action': 'count_join' if participant_consented else 'ignore_unconsented',
                'counts_active': bool(participant_consented), 'auto_rejoin': False}
    if event == 'left_voluntary':
        return {'action': 'notify_and_wait_reconsent', 'counts_active': False, 'auto_rejoin': False}
    if event == 'admin_removed':
        return {'action': 'mark_slot_vacant_and_notify_owner', 'counts_active': False, 'auto_rejoin': False}
    if event == 'session_lost':
        return {'action': 'mark_membership_unverified', 'counts_active': None, 'auto_rejoin': False}
    if event == 'temporary_check_error':
        return {'action': 'retry_read_only_check_later', 'counts_active': None, 'auto_rejoin': False}
    if event == 'reconsent':
        return {'action': 'offer_join_link_again', 'counts_active': False, 'auto_rejoin': False}
    return {'action': 'quarantine_unknown_event', 'counts_active': None, 'auto_rejoin': False}


def choose_volunteer(candidates: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """Choose a least-loaded volunteer to receive an invitation, not auto-join them."""
    eligible = []
    for item in candidates:
        if not item.get('active_session') or not item.get('campaign_consent'):
            continue
        if item.get('left_voluntarily') or item.get('excluded'):
            continue
        eligible.append(item)
    if not eligible:
        return None
    chosen = min(eligible, key=lambda x: (int(x.get('active_campaigns', 0)),
                                          int(x.get('last_assigned_at', 0)),
                                          int(x.get('user_id', 0))))
    return {'user_id': int(chosen['user_id']), 'action': 'send_invitation', 'requires_user_confirmation': True}


def notification_destination(reply_message_url: str | None, group_url: str | None) -> tuple[str | None, str | None]:
    if reply_message_url and reply_message_url.startswith(('https://t.me/', 'tg://')):
        return reply_message_url, 'Xabarga o‘tish'
    if group_url and group_url.startswith(('https://t.me/', 'tg://')):
        return group_url, 'Guruhga o‘tish'
    return None, None


def delivery_retry_policy(state: str, retry_after: int | None = None) -> dict[str, Any]:
    state = str(state)
    if state in {'unknown', 'sending_after_restart'}:
        return {'retry': False, 'action': 'manual_reconciliation', 'delay': 0}
    if state == 'floodwait':
        return {'retry': True, 'action': 'wait_telegram_interval', 'delay': max(1, min(int(retry_after or 1), 86400))}
    if state == 'temporary_pre_send_error':
        return {'retry': True, 'action': 'bounded_retry_with_backoff', 'delay': max(1, min(int(retry_after or 5), 300))}
    if state == 'permanent_error':
        return {'retry': False, 'action': 'stop_and_notify', 'delay': 0}
    return {'retry': False, 'action': 'classify_before_retry', 'delay': 0}


def mute_decision(enabled: bool, original_muted: bool | None) -> dict[str, Any]:
    if enabled:
        return {'action': 'mute_selected_chat', 'restore_to': original_muted}
    if original_muted is None:
        return {'action': 'leave_unchanged_unknown_original', 'restore_to': None}
    return {'action': 'restore_original_state', 'restore_to': bool(original_muted)}


def premium_access(plan: str, feature: str) -> bool:
    plan = str(plan).lower()
    if feature in {'personal_dm', 'notifications', 'basic_campaign_stats'}:
        return plan in {'free', 'trial', 'premium'}
    if feature in {'group_auto_reply', 'multiple_userbot_accounts', 'advanced_dm_rules'}:
        return plan in {'trial', 'premium'}
    return plan == 'premium'



def group_dm_decision(*, private_chat: bool, group_chat: bool, broadcast: bool,
                      sender_is_bot: bool, sender_is_owner: bool,
                      reply_target_is_owner: bool) -> dict[str, Any]:
    """Only reply to a real human in a group replying to the owner's own message."""
    if private_chat or not group_chat or broadcast:
        return {'allowed': False, 'reason': 'not_supported_group'}
    if sender_is_bot:
        return {'allowed': False, 'reason': 'bot_sender'}
    if sender_is_owner:
        return {'allowed': False, 'reason': 'outgoing_message'}
    if not reply_target_is_owner:
        return {'allowed': False, 'reason': 'not_reply_to_own'}
    return {'allowed': True, 'reason': 'ready'}


def payment_decision(*, payer_matches: bool, amount_matches: bool,
                     currency_matches: bool, pending: bool) -> dict[str, Any]:
    """Gate one-time payment activation before any credit/plan mutation."""
    if not pending:
        return {'allowed': False, 'reason': 'already_processed'}
    if not payer_matches:
        return {'allowed': False, 'reason': 'payer_mismatch'}
    if not amount_matches:
        return {'allowed': False, 'reason': 'amount_mismatch'}
    if not currency_matches:
        return {'allowed': False, 'reason': 'currency_mismatch'}
    return {'allowed': True, 'reason': 'ready'}

def resolve_operational_case(module: str, fault: str, context: dict[str, Any]) -> dict[str, Any]:
    """Return a deterministic diagnosis/remediation tuple for a generated case."""
    # The catalogue supplies the human-readable diagnosis and remediation. This
    # resolver supplies enforceable policy decisions and stable QA metadata.
    module = str(module)
    fault = str(fault)
    severity = 'critical' if fault in {'session_key_mismatch', 'payment_duplicate', 'duplicate_delivery',
                                      'cross_user_access', 'db_corruption', 'secret_leak'} else (
               'high' if fault in {'telegram_disconnect', 'daily_quota', 'floodwait', 'permission_denied',
                                   'migration_failure', 'unknown_delivery'} else 'medium')
    if fault == 'unknown_delivery':
        policy = delivery_retry_policy('unknown')
    elif fault == 'floodwait':
        policy = delivery_retry_policy('floodwait', context.get('retry_after', 30))
    else:
        policy = delivery_retry_policy('temporary_pre_send_error', context.get('retry_after', 5))
    target = max(1, int(context.get('target_count', 1)))
    active = max(0, int(context.get('active_count', 0)))
    progress = campaign_progress(active, int(context.get('total_joined', active)), target)
    notification_url, notification_label = notification_destination(
        context.get('reply_message_url'), context.get('group_url'))
    return {
        'module': module,
        'fault': fault,
        'severity': severity,
        'delivery_policy': policy,
        'campaign': progress,
        'notification_url': notification_url,
        'notification_label': notification_label,
        'auto_rejoin': False,
        'countdown_started': should_start_countdown(active, target),
    }
