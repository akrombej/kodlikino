from __future__ import annotations
import json, os, sqlite3, threading, time
from pathlib import Path
from typing import Any

DB_PATH = os.getenv('DATABASE_PATH', str(Path(__file__).resolve().parent.parent / 'data' / 'reklama_manager.db'))
_lock = threading.RLock()

SCHEMA = r'''
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users (
  telegram_id INTEGER PRIMARY KEY,
  username TEXT,
  first_name TEXT,
  plan TEXT NOT NULL DEFAULT 'free',
  premium_until INTEGER NOT NULL DEFAULT 0,
  balance REAL NOT NULL DEFAULT 0,
  auto_subscribe INTEGER NOT NULL DEFAULT 1,
  auto_subscribe_consent INTEGER NOT NULL DEFAULT 1,
  auto_archive INTEGER NOT NULL DEFAULT 1,
  auto_mute INTEGER NOT NULL DEFAULT 1,
  auto_join_cooldown_until INTEGER NOT NULL DEFAULT 0,
  auto_mission INTEGER NOT NULL DEFAULT 0,
  mission_violations INTEGER NOT NULL DEFAULT 0,
  min_premium_days_required INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pin_login_limits (
  telegram_id INTEGER PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
  failed_count INTEGER NOT NULL DEFAULT 0,
  window_started INTEGER NOT NULL DEFAULT 0,
  blocked_until INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS login_tickets (
  token_hash TEXT PRIMARY KEY,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL,
  used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS accounts (
  telegram_id INTEGER PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
  tg_user_id INTEGER NOT NULL,
  tg_username TEXT,
  phone_last4 TEXT,
  session_cipher BLOB NOT NULL,
  session_nonce BLOB NOT NULL,
  dek_master_cipher BLOB NOT NULL,
  dek_master_nonce BLOB NOT NULL,
  dek_pin_cipher BLOB NOT NULL,
  dek_pin_nonce BLOB NOT NULL,
  pin_salt BLOB NOT NULL,
  connected_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auto_clock_settings (
  telegram_id INTEGER PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
  tg_user_id INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 0,
  pending_restore INTEGER NOT NULL DEFAULT 0,
  font_style TEXT NOT NULL DEFAULT 'sans_bold',
  time_format TEXT NOT NULL DEFAULT '24h',
  timezone TEXT NOT NULL DEFAULT 'Asia/Tashkent',
  bot_username TEXT NOT NULL DEFAULT '',
  original_first_name TEXT NOT NULL DEFAULT '',
  original_last_name TEXT NOT NULL DEFAULT '',
  original_bio TEXT NOT NULL DEFAULT '',
  last_applied_first_name TEXT NOT NULL DEFAULT '',
  last_applied_last_name TEXT NOT NULL DEFAULT '',
  last_applied_bio TEXT NOT NULL DEFAULT '',
  last_applied_suffix TEXT NOT NULL DEFAULT '',
  last_applied_at INTEGER NOT NULL DEFAULT 0,
  next_retry_at INTEGER NOT NULL DEFAULT 0,
  error_count INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_auto_clock_due ON auto_clock_settings(enabled,pending_restore,next_retry_at);
CREATE TABLE IF NOT EXISTS text_sets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'empty',
  collect_mode TEXT NOT NULL DEFAULT 'text',
  pinned INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS text_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  set_id INTEGER NOT NULL REFERENCES text_sets(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  content_type TEXT NOT NULL,
  text TEXT,
  file_path TEXT,
  file_name TEXT,
  button_label TEXT,
  button_url TEXT,
  parse_mode TEXT NOT NULL DEFAULT 'plain',
  forward_chat_id INTEGER,
  forward_message_id INTEGER,
  created_at INTEGER NOT NULL,
  UNIQUE(set_id, position)
);
CREATE TABLE IF NOT EXISTS group_sets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0,
  auto_remove INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS group_set_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  set_id INTEGER NOT NULL REFERENCES group_sets(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL,
  group_title TEXT NOT NULL,
  group_kind TEXT NOT NULL DEFAULT 'group',
  group_username TEXT,
  group_link TEXT,
  created_at INTEGER NOT NULL,
  UNIQUE(set_id, group_id)
);
CREATE TABLE IF NOT EXISTS processes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  group_set_id INTEGER NOT NULL REFERENCES group_sets(id),
  text_set_id INTEGER NOT NULL REFERENCES text_sets(id),
  cycle_minutes INTEGER NOT NULL,
  group_delay_seconds INTEGER NOT NULL,
  reply_enabled INTEGER NOT NULL DEFAULT 0,
  final_ad_enabled INTEGER NOT NULL DEFAULT 0,
  auto_remove INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'stopped',
  current_cycle INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ad_templates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  cycle_minutes INTEGER NOT NULL,
  group_delay_seconds INTEGER NOT NULL,
  reply_enabled INTEGER NOT NULL DEFAULT 0,
  final_ad_enabled INTEGER NOT NULL DEFAULT 0,
  auto_remove INTEGER NOT NULL DEFAULT 0,
  materialized_text_set_id INTEGER,
  materialized_group_set_id INTEGER,
  materialized_process_id INTEGER,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  last_applied_at INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_ad_templates_owner ON ad_templates(telegram_id,updated_at DESC);
CREATE TABLE IF NOT EXISTS ad_template_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  template_id INTEGER NOT NULL REFERENCES ad_templates(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  content_type TEXT NOT NULL,
  text TEXT,
  file_path TEXT,
  file_name TEXT,
  button_label TEXT,
  button_url TEXT,
  parse_mode TEXT NOT NULL DEFAULT 'plain',
  forward_chat_id INTEGER,
  forward_message_id INTEGER,
  created_at INTEGER NOT NULL,
  UNIQUE(template_id,position)
);
CREATE TABLE IF NOT EXISTS ad_template_groups (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  template_id INTEGER NOT NULL REFERENCES ad_templates(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL,
  group_title TEXT NOT NULL,
  group_kind TEXT NOT NULL DEFAULT 'group',
  group_username TEXT,
  group_link TEXT,
  position INTEGER NOT NULL,
  UNIQUE(template_id,group_id)
);
CREATE TABLE IF NOT EXISTS deliveries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL REFERENCES processes(id) ON DELETE CASCADE,
  cycle_no INTEGER NOT NULL,
  group_id INTEGER NOT NULL,
  item_index INTEGER NOT NULL,
  state TEXT NOT NULL,
  message_id INTEGER,
  error TEXT,
  group_title TEXT,
  group_link TEXT,
  updated_at INTEGER NOT NULL,
  UNIQUE(process_id, cycle_no, group_id, item_index)
);
CREATE TABLE IF NOT EXISTS replies (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL,
  process_id INTEGER NOT NULL,
  group_id INTEGER NOT NULL,
  original_message_id INTEGER NOT NULL,
  reply_message_id INTEGER NOT NULL,
  reply_text TEXT,
  group_title TEXT,
  group_link TEXT,
  original_message_link TEXT,
  reply_message_link TEXT,
  created_at INTEGER NOT NULL,
  UNIQUE(telegram_id, group_id, reply_message_id)
);
CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS promo_codes (
  code TEXT PRIMARY KEY,
  amount INTEGER NOT NULL,
  uses_left INTEGER NOT NULL DEFAULT 1,
  expires_at INTEGER NOT NULL DEFAULT 0,
  created_by INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS transactions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  amount INTEGER NOT NULL,
  balance_after REAL NOT NULL,
  note TEXT,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL,
  payload TEXT NOT NULL UNIQUE,
  currency TEXT NOT NULL,
  amount INTEGER NOT NULL,
  days INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  telegram_charge_id TEXT,
  created_at INTEGER NOT NULL,
  paid_at INTEGER
);
CREATE TABLE IF NOT EXISTS dm_settings (
  telegram_id INTEGER PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
  personal_enabled INTEGER NOT NULL DEFAULT 0,
  personal_reply_mode TEXT NOT NULL DEFAULT 'first_only',
  personal_text TEXT NOT NULL DEFAULT 'Salom! Xabaringiz uchun rahmat, tez orada aloqaga chiqaman.',
  personal_reply_to INTEGER NOT NULL DEFAULT 1,
  personal_daily_limit INTEGER NOT NULL DEFAULT 3,
  personal_delay_min INTEGER NOT NULL DEFAULT 1,
  personal_delay_max INTEGER NOT NULL DEFAULT 3,
  personal_schedule_enabled INTEGER NOT NULL DEFAULT 0,
  personal_schedule_mode TEXT NOT NULL DEFAULT 'every_day',
  personal_work_start TEXT NOT NULL DEFAULT '09:00',
  personal_work_end TEXT NOT NULL DEFAULT '18:00',
  personal_timezone TEXT NOT NULL DEFAULT 'Asia/Tashkent',
  personal_work_reply TEXT NOT NULL DEFAULT 'Salom! Hozir ish vaqtimiz. Xabaringiz uchun rahmat, tez orada javob beramiz.',
  personal_off_reply TEXT NOT NULL DEFAULT 'Salom! Hozir ish vaqtidan tashqaridamiz. Ish vaqtida siz bilan aloqaga chiqamiz.',
  personal_greeting_reply TEXT NOT NULL DEFAULT 'Salom! Xabaringiz uchun rahmat. Sizga qanday yordam bera olaman?',
  personal_greetings_enabled INTEGER NOT NULL DEFAULT 0,
  group_reply_enabled INTEGER NOT NULL DEFAULT 0,
  group_reply_text TEXT NOT NULL DEFAULT 'Javobingiz uchun rahmat! Tez orada aloqaga chiqaman.',
  group_reply_to INTEGER NOT NULL DEFAULT 1,
  group_delay_min INTEGER NOT NULL DEFAULT 1,
  group_delay_max INTEGER NOT NULL DEFAULT 3,
  group_daily_limit INTEGER NOT NULL DEFAULT 3,
  manual_pause_minutes INTEGER NOT NULL DEFAULT 30,
  group_cooldown_until INTEGER NOT NULL DEFAULT 0,
  send_cooldown_until INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dm_chat_states (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  account_user_id INTEGER NOT NULL,
  chat_id INTEGER NOT NULL,
  state TEXT NOT NULL DEFAULT 'active',
  paused_until INTEGER NOT NULL DEFAULT 0,
  manual_pause_until INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL,
  UNIQUE(telegram_id,account_user_id,chat_id)
);
CREATE TABLE IF NOT EXISTS dm_private_reply_guard (
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  account_user_id INTEGER NOT NULL,
  chat_id INTEGER NOT NULL,
  outbox_id INTEGER NOT NULL,
  source_message_id INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  updated_at INTEGER NOT NULL,
  PRIMARY KEY(telegram_id,account_user_id,chat_id)
);
CREATE INDEX IF NOT EXISTS idx_dm_private_reply_guard_outbox ON dm_private_reply_guard(outbox_id,status);
CREATE TABLE IF NOT EXISTS dm_processed_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  account_user_id INTEGER NOT NULL,
  chat_id INTEGER NOT NULL,
  message_id INTEGER NOT NULL,
  event_kind TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  UNIQUE(telegram_id,account_user_id,chat_id,message_id,event_kind)
);
CREATE TABLE IF NOT EXISTS dm_group_processed_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  sender_id INTEGER NOT NULL,
  chat_id INTEGER NOT NULL,
  message_id INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  created_at INTEGER NOT NULL,
  account_user_id INTEGER NOT NULL DEFAULT 0,
  reply_text TEXT NOT NULL DEFAULT '',
  reply_to_message_id INTEGER,
  send_at INTEGER NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  quota_day_start INTEGER NOT NULL DEFAULT 0,
  quota_reserved INTEGER NOT NULL DEFAULT 0,
  sent_message_id INTEGER,
  lease_until INTEGER NOT NULL DEFAULT 0,
  UNIQUE(telegram_id,chat_id,message_id)
);
CREATE TABLE IF NOT EXISTS dm_outbox (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  account_user_id INTEGER NOT NULL,
  transport_ref TEXT NOT NULL DEFAULT 'mtproto',
  transport TEXT NOT NULL DEFAULT 'mtproto',
  chat_id INTEGER NOT NULL,
  source_message_id INTEGER NOT NULL,
  reply_to_message_id INTEGER,
  text TEXT NOT NULL,
  send_at INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  attempts INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  created_at INTEGER NOT NULL,
  sent_at INTEGER,
  sent_message_id INTEGER,
  rule_id INTEGER,
  idempotency_key TEXT NOT NULL UNIQUE,
  quota_day_start INTEGER NOT NULL DEFAULT 0,
  quota_kind TEXT NOT NULL DEFAULT 'private',
  quota_reserved INTEGER NOT NULL DEFAULT 0,
  lease_until INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS dm_reply_rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  match_type TEXT NOT NULL DEFAULT 'contains',
  match_value TEXT NOT NULL DEFAULT '',
  reply_text TEXT NOT NULL,
  priority INTEGER NOT NULL DEFAULT 50,
  is_enabled INTEGER NOT NULL DEFAULT 1,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  UNIQUE(telegram_id,title)
);
CREATE INDEX IF NOT EXISTS idx_dm_rules_owner_enabled_priority ON dm_reply_rules(telegram_id,is_enabled,priority DESC,id ASC);
CREATE TABLE IF NOT EXISTS dm_event_health (
  telegram_id INTEGER PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
  last_userbot_connection_at INTEGER NOT NULL DEFAULT 0,
  last_incoming_at INTEGER NOT NULL DEFAULT 0,
  last_queued_at INTEGER NOT NULL DEFAULT 0,
  last_sent_at INTEGER NOT NULL DEFAULT 0,
  last_failed_at INTEGER NOT NULL DEFAULT 0,
  last_reason TEXT,
  last_error TEXT,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dm_reply_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  account_user_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  chat_id INTEGER NOT NULL,
  source_message_id INTEGER NOT NULL,
  sender_id INTEGER,
  sent_message_id INTEGER,
  reply_text TEXT NOT NULL,
  status TEXT NOT NULL,
  error TEXT,
  created_at INTEGER NOT NULL,
  sent_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_dm_outbox_due ON dm_outbox(status,send_at,id);
CREATE INDEX IF NOT EXISTS idx_dm_logs_daily ON dm_reply_logs(telegram_id,kind,chat_id,status,sent_at);
CREATE INDEX IF NOT EXISTS idx_dm_group_quota ON dm_group_processed_messages(telegram_id,sender_id,status,created_at);
CREATE INDEX IF NOT EXISTS idx_text_sets_owner ON text_sets(telegram_id);
CREATE INDEX IF NOT EXISTS idx_group_sets_owner ON group_sets(telegram_id);
CREATE INDEX IF NOT EXISTS idx_process_owner ON processes(telegram_id);
CREATE INDEX IF NOT EXISTS idx_delivery_state ON deliveries(process_id, state);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  action_url TEXT,
  dedupe_key TEXT NOT NULL,
  metadata TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL,
  read_at INTEGER,
  UNIQUE(telegram_id,dedupe_key)
);
CREATE INDEX IF NOT EXISTS idx_notifications_owner_unread ON notifications(telegram_id,read_at,created_at DESC);
CREATE TABLE IF NOT EXISTS subscriber_campaigns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  chat_id INTEGER NOT NULL,
  chat_title TEXT NOT NULL,
  chat_username TEXT,
  chat_type TEXT NOT NULL,
  current_invite_link TEXT NOT NULL,
  baseline_member_count INTEGER NOT NULL DEFAULT 0,
  target_count INTEGER NOT NULL,
  active_count INTEGER NOT NULL DEFAULT 0,
  total_join_events INTEGER NOT NULL DEFAULT 0,
  retention_days INTEGER NOT NULL DEFAULT 0,
  retention_started_at INTEGER NOT NULL DEFAULT 0,
  retention_completed_at INTEGER NOT NULL DEFAULT 0,
  active_post_enabled INTEGER NOT NULL DEFAULT 0,
  active_post_text TEXT,
  active_interval_hours INTEGER NOT NULL DEFAULT 24,
  next_post_at INTEGER NOT NULL DEFAULT 0,
  last_post_at INTEGER NOT NULL DEFAULT 0,
  post_lease_until INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  status TEXT NOT NULL DEFAULT 'active',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS subscriber_campaign_invites (
  invite_link TEXT PRIMARY KEY,
  campaign_id INTEGER NOT NULL REFERENCES subscriber_campaigns(id) ON DELETE CASCADE,
  created_at INTEGER NOT NULL,
  revoked_at INTEGER
);
CREATE TABLE IF NOT EXISTS subscriber_campaign_members (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  campaign_id INTEGER NOT NULL REFERENCES subscriber_campaigns(id) ON DELETE CASCADE,
  telegram_user_id INTEGER NOT NULL,
  username TEXT,
  first_name TEXT,
  first_joined_at INTEGER NOT NULL,
  last_joined_at INTEGER NOT NULL,
  left_at INTEGER NOT NULL DEFAULT 0,
  is_active INTEGER NOT NULL DEFAULT 1,
  join_events INTEGER NOT NULL DEFAULT 1,
  updated_at INTEGER NOT NULL,
  last_checked_at INTEGER NOT NULL DEFAULT 0,
  counts_toward_target INTEGER NOT NULL DEFAULT 1,
  target_eligible INTEGER NOT NULL DEFAULT 1,
  UNIQUE(campaign_id,telegram_user_id)
);
CREATE TABLE IF NOT EXISTS subscriber_gate_pending (
  campaign_id INTEGER NOT NULL REFERENCES subscriber_campaigns(id) ON DELETE CASCADE,
  telegram_user_id INTEGER NOT NULL,
  prompted_at INTEGER NOT NULL,
  last_checked_at INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(campaign_id,telegram_user_id)
);
CREATE TABLE IF NOT EXISTS subscriber_gate_user_state (
  telegram_user_id INTEGER PRIMARY KEY,
  last_prompted_at INTEGER NOT NULL DEFAULT 0,
  prompt_count INTEGER NOT NULL DEFAULT 0,
  last_campaign_id INTEGER NOT NULL DEFAULT 0,
  gate_exempt INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS subscriber_gate_prompt_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  campaign_id INTEGER NOT NULL REFERENCES subscriber_campaigns(id) ON DELETE CASCADE,
  telegram_user_id INTEGER NOT NULL,
  message_id INTEGER NOT NULL,
  prompted_at INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  closed_at INTEGER NOT NULL DEFAULT 0,
  UNIQUE(campaign_id,telegram_user_id,message_id)
);
CREATE INDEX IF NOT EXISTS idx_subscriber_gate_prompt_active ON subscriber_gate_prompt_history(campaign_id,status,prompted_at);
CREATE INDEX IF NOT EXISTS idx_subscriber_gate_pending_user ON subscriber_gate_pending(telegram_user_id,prompted_at);
CREATE INDEX IF NOT EXISTS idx_subscriber_campaign_owner ON subscriber_campaigns(telegram_id,status,id DESC);
CREATE INDEX IF NOT EXISTS idx_subscriber_campaign_chat ON subscriber_campaigns(chat_id,status);
CREATE INDEX IF NOT EXISTS idx_subscriber_campaign_due ON subscriber_campaigns(status,active_post_enabled,next_post_at,post_lease_until);
CREATE INDEX IF NOT EXISTS idx_subscriber_campaign_member_active ON subscriber_campaign_members(campaign_id,is_active);
CREATE INDEX IF NOT EXISTS idx_subscriber_campaign_member_user ON subscriber_campaign_members(telegram_user_id,is_active);
CREATE TABLE IF NOT EXISTS dm_plan_state (
  telegram_id INTEGER PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
  trial_started_at INTEGER NOT NULL DEFAULT 0,
  trial_ends_at INTEGER NOT NULL DEFAULT 0,
  trial_used_at INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dm_quota_usage (
  telegram_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  day_start INTEGER NOT NULL,
  kind TEXT NOT NULL,
  used INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL,
  PRIMARY KEY(telegram_id,day_start,kind)
);
CREATE TABLE IF NOT EXISTS missions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  campaign_id INTEGER NOT NULL UNIQUE REFERENCES subscriber_campaigns(id) ON DELETE CASCADE,
  total_budget REAL NOT NULL DEFAULT 0,
  admin_share REAL NOT NULL DEFAULT 0,
  user_pool REAL NOT NULL DEFAULT 0,
  reward_per_user REAL NOT NULL DEFAULT 0,
  max_slots INTEGER NOT NULL DEFAULT 20,
  claims_count INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS mission_claims (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  mission_id INTEGER NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
  campaign_id INTEGER NOT NULL,
  telegram_user_id INTEGER NOT NULL,
  gross_reward REAL NOT NULL,
  auto_fee REAL NOT NULL DEFAULT 0,
  net_reward REAL NOT NULL,
  via_auto INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'completed',
  penalized INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  UNIQUE(mission_id, telegram_user_id)
);
CREATE TABLE IF NOT EXISTS mission_reservations (
  mission_id INTEGER NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
  telegram_user_id INTEGER NOT NULL,
  reserved_at INTEGER NOT NULL,
  PRIMARY KEY (mission_id, telegram_user_id)
);
'''

DEFAULT_SETTINGS: dict[str, Any] = {
    'free_max_group_sets': 3, 'premium_max_group_sets': 10,
    'free_max_groups_per_set': 5, 'premium_max_groups_per_set': 20,
    'free_max_text_sets': 3, 'premium_max_text_sets': 15,
    'free_max_messages_per_text': 1, 'premium_max_messages_per_text': 5,
    'free_max_ad_templates': 1, 'premium_max_ad_templates': 3,
    'free_allowed_types': ['text'],
    'premium_allowed_types': ['text','photo','video','audio','document','voice','animation','video_note'],
    'free_max_processes': 1, 'premium_max_processes': 3,
    'free_cycle_minutes': 30, 'free_group_delay_seconds': 30,
    'min_cycle_minutes': 1, 'min_group_delay_seconds': 1,
    'cycle_red_max': 2, 'cycle_yellow_max': 15, 'group_red_max': 10, 'group_yellow_max': 30,
    'max_cycle_minutes': 10080, 'max_group_delay_seconds': 86400,
    'premium_auto_remove_default': 1,
    'premium_reply_enabled': 1, 'premium_final_ad_optional': 1,
    'premium_price_stars': 100, 'premium_price_credits': 100, 'premium_days': 30,
    'bot_ad_text': 'Reklama Manager orqali joylashtirildi',
    'currency_name': 'kredit',
    'dm_trial_days': 3,
    'dm_free_daily_total': 20, 'dm_trial_daily_total': 100, 'dm_premium_daily_total': 300,
    'dm_free_per_chat_daily': 1, 'dm_trial_per_chat_daily': 3, 'dm_premium_per_chat_daily': 5,
    'dm_free_max_userbot_accounts': 1, 'dm_trial_max_userbot_accounts': 1, 'dm_premium_max_userbot_accounts': 3,
    'dm_free_group_reply': 0, 'dm_trial_group_reply': 1, 'dm_premium_group_reply': 1,
    'dm_trial_enabled': 1,
    'subscriber_campaign_price_per_member': 1,
    'subscriber_campaign_retention_multiplier': 2,
    'subscriber_campaign_shortage_remind_days': 3,
    'subscriber_campaign_recheck_batch': 50,
    'subscriber_campaign_recheck_interval_seconds': 300
}

def _conn() -> sqlite3.Connection:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA busy_timeout=30000')
    return c

def init_db() -> None:
    with _lock:
        c = _conn()
        try:
            c.executescript(SCHEMA)
            cols={r['name'] for r in c.execute('PRAGMA table_info(group_sets)').fetchall()}
            if 'auto_remove' not in cols: c.execute('ALTER TABLE group_sets ADD COLUMN auto_remove INTEGER NOT NULL DEFAULT 0')
            # Safe additive migrations. Existing users' records and encrypted sessions remain untouched.
            campaign_member_cols_before = {r['name'] for r in c.execute('PRAGMA table_info(subscriber_campaign_members)').fetchall()}
            campaign_target_eligible_added = 'target_eligible' not in campaign_member_cols_before
            migrations = {
                'dm_settings': {
                    'group_cooldown_until': 'INTEGER NOT NULL DEFAULT 0',
                    'send_cooldown_until': 'INTEGER NOT NULL DEFAULT 0',
                    'personal_schedule_enabled': 'INTEGER NOT NULL DEFAULT 0',
                    'personal_schedule_mode': "TEXT NOT NULL DEFAULT 'every_day'",
                    'personal_work_start': "TEXT NOT NULL DEFAULT '09:00'",
                    'personal_work_end': "TEXT NOT NULL DEFAULT '18:00'",
                    'personal_timezone': "TEXT NOT NULL DEFAULT 'Asia/Tashkent'",
                    'personal_work_reply': "TEXT NOT NULL DEFAULT 'Salom! Hozir ish vaqtimiz. Xabaringiz uchun rahmat, tez orada javob beramiz.'",
                    'personal_off_reply': "TEXT NOT NULL DEFAULT 'Salom! Hozir ish vaqtidan tashqaridamiz. Ish vaqtida siz bilan aloqaga chiqamiz.'",
                    'personal_greeting_reply': "TEXT NOT NULL DEFAULT 'Salom! Xabaringiz uchun rahmat. Sizga qanday yordam bera olaman?'",
                    'personal_greetings_enabled': 'INTEGER NOT NULL DEFAULT 0',
                    'personal_reply_mode': "TEXT NOT NULL DEFAULT 'first_only'",
                },
                'dm_outbox': {'rule_id': 'INTEGER', 'quota_day_start': 'INTEGER NOT NULL DEFAULT 0', 'quota_kind': "TEXT NOT NULL DEFAULT 'private'", 'quota_reserved': 'INTEGER NOT NULL DEFAULT 0', 'lease_until': 'INTEGER NOT NULL DEFAULT 0'},
                'dm_group_processed_messages': {
                    'account_user_id': 'INTEGER NOT NULL DEFAULT 0', 'reply_text': "TEXT NOT NULL DEFAULT ''",
                    'reply_to_message_id': 'INTEGER', 'send_at': 'INTEGER NOT NULL DEFAULT 0',
                    'attempts': 'INTEGER NOT NULL DEFAULT 0', 'last_error': 'TEXT',
                    'quota_day_start': 'INTEGER NOT NULL DEFAULT 0', 'quota_reserved': 'INTEGER NOT NULL DEFAULT 0',
                    'sent_message_id': 'INTEGER', 'lease_until': 'INTEGER NOT NULL DEFAULT 0',
                },
                'subscriber_campaigns': {
                    'price_paid': 'INTEGER NOT NULL DEFAULT 0',
                    'shortage_since': 'INTEGER NOT NULL DEFAULT 0',
                    'last_shortage_notice_at': 'INTEGER NOT NULL DEFAULT 0'
                },
                'users': {
                    'auto_subscribe': 'INTEGER NOT NULL DEFAULT 1',
                    'auto_subscribe_consent': 'INTEGER NOT NULL DEFAULT 1',
                    'auto_archive': 'INTEGER NOT NULL DEFAULT 1',
                    'auto_mute': 'INTEGER NOT NULL DEFAULT 1',
                    'auto_join_cooldown_until': 'INTEGER NOT NULL DEFAULT 0',
                    'auto_mission': 'INTEGER NOT NULL DEFAULT 0',
                    'mission_violations': 'INTEGER NOT NULL DEFAULT 0',
                    'min_premium_days_required': 'INTEGER NOT NULL DEFAULT 0',
                },
                'subscriber_campaign_members': {
                    'last_checked_at': 'INTEGER NOT NULL DEFAULT 0',
                    'counts_toward_target': 'INTEGER NOT NULL DEFAULT 1',
                    'target_eligible': 'INTEGER NOT NULL DEFAULT 0',
                    'auto_rejoin_day': 'INTEGER NOT NULL DEFAULT 0',
                    'auto_rejoin_count': 'INTEGER NOT NULL DEFAULT 0',
                    'auto_rejoin_retry_after': 'INTEGER NOT NULL DEFAULT 0',
                    'auto_join_blocked': 'INTEGER NOT NULL DEFAULT 0',
                    'auto_rejoin_last_error': "TEXT NOT NULL DEFAULT ''",
                },
                'subscriber_gate_pending': {'last_checked_at': 'INTEGER NOT NULL DEFAULT 0'},
                'subscriber_gate_user_state': {'gate_exempt': 'INTEGER NOT NULL DEFAULT 0'},
                'auto_clock_settings': {'operation_state': "TEXT NOT NULL DEFAULT 'idle'"},
                'text_items': {'button_label': 'TEXT', 'button_url': 'TEXT', 'parse_mode': "TEXT NOT NULL DEFAULT 'plain'", 'forward_chat_id': 'INTEGER', 'forward_message_id': 'INTEGER'},
                'text_sets': {'collect_mode': "TEXT NOT NULL DEFAULT 'text'"},
                'ad_template_items': {'forward_chat_id': 'INTEGER', 'forward_message_id': 'INTEGER'},
                'group_set_items': {'group_username': 'TEXT', 'group_link': 'TEXT'},
                'deliveries': {'group_title': 'TEXT', 'group_link': 'TEXT'},
                'replies': {
                    'group_title': 'TEXT', 'group_link': 'TEXT',
                    'original_message_link': 'TEXT', 'reply_message_link': 'TEXT'
                },
            }
            legacy_renames = {
                'dm_chat_states': {'business_user_id': 'account_user_id'},
                'dm_processed_messages': {'business_user_id': 'account_user_id'},
                'dm_outbox': {'business_user_id': 'account_user_id', 'business_connection_id': 'transport_ref'},
                'dm_reply_logs': {'business_user_id': 'account_user_id'},
                'dm_event_health': {'last_business_connection_at': 'last_userbot_connection_at'},
            }
            for table, renames in legacy_renames.items():
                present = {r['name'] for r in c.execute(f'PRAGMA table_info({table})').fetchall()}
                for old_name, new_name in renames.items():
                    if old_name in present and new_name not in present:
                        c.execute(f'ALTER TABLE {table} RENAME COLUMN {old_name} TO {new_name}')
                        present.remove(old_name); present.add(new_name)
            # Remove obsolete Bot API Business-link bookkeeping. Encrypted
            # Telethon accounts are stored separately in `accounts` and are untouched.
            for legacy_table in ('dm_account_links', 'dm_link_codes', 'dm_connections'):
                c.execute(f'DROP TABLE IF EXISTS {legacy_table}')
            c.execute("DELETE FROM app_settings WHERE key LIKE 'dm_%_max_business_accounts'")
            outbox_cols = {r['name'] for r in c.execute('PRAGMA table_info(dm_outbox)').fetchall()}
            if 'transport' not in outbox_cols:
                c.execute("ALTER TABLE dm_outbox ADD COLUMN transport TEXT NOT NULL DEFAULT 'legacy'")
            # Never send pending rows that were created for the old Bot API transport.
            c.execute("UPDATE dm_outbox SET status='cancelled',last_error='Old transport disabled during MTProto migration.' WHERE transport<>'mtproto' AND status IN ('queued','sending')")
            c.execute('CREATE INDEX IF NOT EXISTS idx_dm_outbox_account_due ON dm_outbox(telegram_id,account_user_id,status,send_at)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_dm_states_account_chat ON dm_chat_states(telegram_id,account_user_id,chat_id)')
            for table, additions in migrations.items():
                present = {r['name'] for r in c.execute(f'PRAGMA table_info({table})').fetchall()}
                for column, definition in additions.items():
                    if column not in present:
                        c.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
            if campaign_target_eligible_added:
                # Legacy counted rows remain eligible. Legacy gate-only rows are
                # pre-existing/unknown members, so never promote them into paid
                # acquisitions based on a later vacancy.
                c.execute('UPDATE subscriber_campaign_members SET target_eligible=CASE WHEN counts_toward_target=1 THEN 1 ELSE 0 END')
            # A previous release exempted users permanently after they left a group.
            # Mandatory-group access is now re-checked; premium is the only exemption.
            c.execute("UPDATE subscriber_gate_user_state SET gate_exempt=0 WHERE gate_exempt<>0")
            # v18: Auto-obuna is ON by default. Preserve explicit OFF choices
            # (consent=1, auto_subscribe=0), but migrate legacy default-OFF rows
            # that never made a choice to the new default.
            c.execute("UPDATE users SET auto_subscribe=1,auto_subscribe_consent=1 WHERE COALESCE(auto_subscribe_consent,0)=0")
            # v17: old queued orders are activated immediately; there is no FIFO order queue.
            c.execute("UPDATE subscriber_campaigns SET status='active',updated_at=? WHERE status='queued'", (int(time.time()),))

            c.execute('''INSERT OR IGNORE INTO missions(campaign_id,total_budget,admin_share,user_pool,reward_per_user,max_slots,claims_count,status,created_at,updated_at)
                         SELECT id, price_paid, ROUND(price_paid*0.5,2), ROUND(price_paid*0.5,2), ROUND(price_paid*0.025,2), 20, 0, 'active', created_at, updated_at
                         FROM subscriber_campaigns
                         WHERE price_paid>0 AND status IN ('active','retaining')''')
            c.execute('CREATE INDEX IF NOT EXISTS idx_campaign_members_counted ON subscriber_campaign_members(campaign_id,is_active,counts_toward_target)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_dm_outbox_lease ON dm_outbox(status,lease_until,id)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_dm_group_due ON dm_group_processed_messages(status,send_at,id)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_dm_group_lease ON dm_group_processed_messages(status,lease_until,id)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_replies_owner_date ON replies(telegram_id, created_at DESC)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_dm_rules_owner_enabled_priority ON dm_reply_rules(telegram_id,is_enabled,priority DESC,id ASC)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_delivery_updated ON deliveries(updated_at DESC, state)')
            c.execute("UPDATE dm_outbox SET status='unknown',quota_reserved=0,lease_until=0,last_error='Server qayta ishga tushganda yuborish natijasi noaniq edi; takroriy javob xavfini oldini olish uchun avtomatik qayta yuborilmadi.' WHERE status='sending'")
            c.execute("UPDATE dm_group_processed_messages SET status='unknown',quota_reserved=0,lease_until=0,last_error='Server qayta ishga tushganda guruh javobi natijasi noaniq edi; takroriy yuborish bloklandi.' WHERE status='sending'")
            c.execute("UPDATE dm_group_processed_messages SET status='unknown',quota_reserved=0,last_error='Old pre-outbox queued group reply cannot be replayed safely.' WHERE status='queued' AND (account_user_id=0 OR reply_text='')")
            # Legacy `all` rules duplicated the universal standard reply. Keep
            # their rows as a non-destructive archive, but make personal_text the
            # one canonical fallback so schedule/greeting/default controls cannot
            # silently shadow one another.
            legacy_all = c.execute("SELECT telegram_id,reply_text FROM dm_reply_rules WHERE match_type='all' AND is_enabled=1 ORDER BY id").fetchall()
            default_standard = 'Salom! Xabaringiz uchun rahmat, tez orada aloqaga chiqaman.'
            for legacy in legacy_all:
                current = c.execute('SELECT personal_text FROM dm_settings WHERE telegram_id=?', (int(legacy['telegram_id']),)).fetchone()
                if current and (not str(current['personal_text'] or '').strip() or str(current['personal_text']).strip() == default_standard):
                    c.execute('UPDATE dm_settings SET personal_text=?,updated_at=? WHERE telegram_id=?',
                              (str(legacy['reply_text'] or '').strip() or default_standard, int(time.time()), int(legacy['telegram_id'])))
            c.execute("UPDATE dm_reply_rules SET is_enabled=0,updated_at=? WHERE match_type='all' AND is_enabled=1", (int(time.time()),))
            # If a process died during a send, its first-reply lock must be
            # converted to UNKNOWN as well; it must not remain stuck at SENDING.
            c.execute("UPDATE dm_private_reply_guard SET status='unknown',updated_at=? WHERE status='sending' AND outbox_id IN (SELECT id FROM dm_outbox WHERE status='unknown')", (int(time.time()),))
            now = int(time.time())
            for k, v in DEFAULT_SETTINGS.items():
                c.execute('INSERT OR IGNORE INTO app_settings(key,value) VALUES(?,?)', (k, json.dumps(v)))
            c.commit()
        finally:
            c.close()

def rowdict(row):
    return dict(row) if row is not None else None

def one(sql: str, params: tuple = ()):
    with _lock:
        c = _conn()
        try:
            return rowdict(c.execute(sql, params).fetchone())
        finally:
            c.close()

def all_rows(sql: str, params: tuple = ()):
    with _lock:
        c = _conn()
        try:
            return [dict(x) for x in c.execute(sql, params).fetchall()]
        finally:
            c.close()

def execute(sql: str, params: tuple = ()) -> int:
    with _lock:
        c = _conn()
        try:
            cur = c.execute(sql, params)
            c.commit()
            return cur.lastrowid
        finally:
            c.close()


def execute_changes(sql: str, params: tuple = ()) -> int:
    """Execute an UPDATE/DELETE and return the affected-row count."""
    with _lock:
        c = _conn()
        try:
            cur = c.execute(sql, params)
            c.commit()
            return int(cur.rowcount)
        finally:
            c.close()


def insert_once(sql: str, params: tuple = ()) -> bool:
    """Execute an INSERT OR IGNORE and return whether a row was inserted."""
    with _lock:
        c = _conn()
        try:
            cur = c.execute(sql, params)
            c.commit()
            return cur.rowcount > 0
        finally:
            c.close()

def executemany(sql: str, seq) -> None:
    with _lock:
        c = _conn()
        try:
            c.executemany(sql, seq)
            c.commit()
        finally:
            c.close()

def setting(key: str, default=None):
    r = one('SELECT value FROM app_settings WHERE key=?', (key,))
    if not r:
        return default
    try:
        return json.loads(r['value'])
    except Exception:
        return default

def set_setting(key: str, value) -> None:
    execute('INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, json.dumps(value)))

def register_user(telegram_id: int, username: str | None, first_name: str | None):
    now = int(time.time())
    execute('''INSERT INTO users(telegram_id,username,first_name,created_at,updated_at)
               VALUES(?,?,?,?,?) ON CONFLICT(telegram_id) DO UPDATE SET
               username=excluded.username, first_name=excluded.first_name, updated_at=excluded.updated_at''',
            (telegram_id, username, first_name, now, now))

def user_is_premium(user: dict | None) -> bool:
    return bool(user and user.get('premium_until', 0) > int(time.time()))

def get_user(telegram_id: int):
    return one('SELECT * FROM users WHERE telegram_id=?', (telegram_id,))


def create_notification(telegram_id: int, kind: str, title: str, body: str,
                        action_url: str | None = None, dedupe_key: str | None = None,
                        metadata: dict | None = None, created_at: int | None = None) -> bool:
    """Persist an in-app notification exactly once for its dedupe key."""
    import secrets
    now = int(created_at or time.time())
    key = str(dedupe_key or secrets.token_hex(16))[:180]
    return insert_once(
        "INSERT OR IGNORE INTO notifications(telegram_id,kind,title,body,action_url,dedupe_key,metadata,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (int(telegram_id), str(kind)[:40], str(title)[:160], str(body)[:2000],
         action_url, key, json.dumps(metadata or {}, ensure_ascii=False), now)
    )


def list_notifications(telegram_id: int, limit: int = 40, unread_only: bool = False) -> list[dict]:
    limit = max(1, min(100, int(limit)))
    where = ' AND read_at IS NULL' if unread_only else ''
    rows = all_rows(
        f"SELECT id,kind,title,body,action_url,metadata,created_at,read_at FROM notifications WHERE telegram_id=?{where} ORDER BY created_at DESC,id DESC LIMIT ?",
        (int(telegram_id), limit)
    )
    for row in rows:
        try: row['metadata'] = json.loads(row.get('metadata') or '{}')
        except Exception: row['metadata'] = {}
    return rows


def unread_notification_count(telegram_id: int) -> int:
    row = one('SELECT COUNT(*) AS n FROM notifications WHERE telegram_id=? AND read_at IS NULL', (int(telegram_id),))
    return int((row or {}).get('n') or 0)


def mark_notification_read(telegram_id: int, notification_id: int, now: int | None = None) -> bool:
    return execute_changes(
        'UPDATE notifications SET read_at=COALESCE(read_at,?) WHERE id=? AND telegram_id=?',
        (int(now or time.time()), int(notification_id), int(telegram_id))
    ) == 1


def mark_all_notifications_read(telegram_id: int, now: int | None = None) -> int:
    return execute_changes(
        'UPDATE notifications SET read_at=? WHERE telegram_id=? AND read_at IS NULL',
        (int(now or time.time()), int(telegram_id))
    )

def create_text_set(telegram_id: int, name: str) -> int:
    now = int(time.time())
    execute("UPDATE text_sets SET state='paused',updated_at=? WHERE telegram_id=? AND state='collecting'", (now,telegram_id))
    return execute('INSERT INTO text_sets(telegram_id,name,state,created_at,updated_at) VALUES(?,?,\'collecting\',?,?)', (telegram_id,name,now,now))

def add_text_item(set_id: int, content_type: str, text: str | None, file_path: str | None, file_name: str | None,
                  *, parse_mode: str = 'plain', forward_chat_id: int | None = None,
                  forward_message_id: int | None = None, button_label: str | None = None,
                  button_url: str | None = None):
    r = one('SELECT COALESCE(MAX(position),0)+1 AS n FROM text_items WHERE set_id=?', (set_id,))
    pos = (r or {}).get('n', 1)
    execute("""INSERT INTO text_items(set_id,position,content_type,text,file_path,file_name,button_label,button_url,
               parse_mode,forward_chat_id,forward_message_id,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (set_id,pos,content_type,text,file_path,file_name,button_label,button_url,parse_mode,
             forward_chat_id,forward_message_id,int(time.time())))
    execute("UPDATE text_sets SET state='collecting',updated_at=? WHERE id=?", (int(time.time()),set_id))
    return pos

def get_text_items(set_id: int):
    return all_rows('SELECT * FROM text_items WHERE set_id=? ORDER BY position', (set_id,))


def get_auto_sub_settings(telegram_id: int) -> dict[str, Any]:
    row = one(
        'SELECT auto_subscribe, auto_subscribe_consent, auto_archive, auto_mute, auto_join_cooldown_until FROM users WHERE telegram_id=?',
        (int(telegram_id),),
    ) or {}
    return {
        'auto_subscribe': bool(int(row.get('auto_subscribe') or 0)) and bool(int(row.get('auto_subscribe_consent') or 0)),
        'auto_subscribe_consent': bool(int(row.get('auto_subscribe_consent') or 0)),
        'auto_archive': bool(int(row.get('auto_archive') if row.get('auto_archive') is not None else 1)),
        'auto_mute': bool(int(row.get('auto_mute') if row.get('auto_mute') is not None else 1)),
        'auto_join_cooldown_until': int(row.get('auto_join_cooldown_until') or 0),
    }


def update_auto_sub_settings(
    telegram_id: int,
    *,
    auto_subscribe: bool | None = None,
    auto_archive: bool | None = None,
    auto_mute: bool | None = None,
    cooldown_until: int | None = None,
) -> dict[str, Any]:
    fields: list[str] = []
    params: list[Any] = []
    if auto_subscribe is not None:
        fields.append('auto_subscribe=?')
        params.append(1 if auto_subscribe else 0)
        fields.append('auto_subscribe_consent=1')
    if auto_archive is not None:
        fields.append('auto_archive=?')
        params.append(1 if auto_archive else 0)
    if auto_mute is not None:
        fields.append('auto_mute=?')
        params.append(1 if auto_mute else 0)
    if cooldown_until is not None:
        fields.append('auto_join_cooldown_until=?')
        params.append(max(0, int(cooldown_until)))
    if fields:
        fields.append('updated_at=?')
        params.append(int(time.time()))
        params.append(int(telegram_id))
        execute(f"UPDATE users SET {', '.join(fields)} WHERE telegram_id=?", tuple(params))
    return get_auto_sub_settings(telegram_id)
