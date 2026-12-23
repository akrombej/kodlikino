import os
import tempfile
import unittest
from pathlib import Path

from app import db, campaigns


class AdditiveMigrationTests(unittest.TestCase):
    def setUp(self):
        self.old_path = db.DB_PATH
        self.tmp = tempfile.TemporaryDirectory()
        db.DB_PATH = Path(self.tmp.name) / "legacy.sqlite3"

    def tearDown(self):
        try:
            db._conn().close()
        except Exception:
            pass
        db._local = __import__('threading').local()
        db.DB_PATH = self.old_path
        self.tmp.cleanup()

    def test_legacy_business_named_dm_columns_migrate_to_mtproto_without_data_loss(self):
        conn = db._conn()
        conn.executescript("""
            CREATE TABLE users (telegram_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
                balance INTEGER DEFAULT 0, premium_until INTEGER DEFAULT 0, plan TEXT DEFAULT 'free',
                created_at INTEGER DEFAULT 0, updated_at INTEGER DEFAULT 0);
            CREATE TABLE dm_outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id INTEGER,
                business_user_id INTEGER, business_connection_id TEXT, chat_id INTEGER,
                source_message_id INTEGER, reply_to_message_id INTEGER, text TEXT, send_at INTEGER,
                status TEXT, attempts INTEGER DEFAULT 0, last_error TEXT, created_at INTEGER,
                sent_at INTEGER, sent_message_id INTEGER, idempotency_key TEXT UNIQUE);
            CREATE TABLE dm_event_health (telegram_id INTEGER PRIMARY KEY, last_business_connection_at INTEGER DEFAULT 0,
                last_incoming_at INTEGER DEFAULT 0, last_queued_at INTEGER DEFAULT 0, last_sent_at INTEGER DEFAULT 0,
                last_failed_at INTEGER DEFAULT 0, last_reason TEXT, last_error TEXT, updated_at INTEGER DEFAULT 0);
            CREATE TABLE dm_connections (business_user_id INTEGER PRIMARY KEY);
            CREATE TABLE dm_link_codes (code TEXT PRIMARY KEY);
            CREATE TABLE dm_account_links (id INTEGER PRIMARY KEY);
        """)
        conn.execute("INSERT INTO users(telegram_id,username,first_name) VALUES(7,'legacy','Legacy')")
        conn.execute("INSERT INTO dm_outbox(telegram_id,business_user_id,business_connection_id,chat_id,source_message_id,text,send_at,status,created_at,idempotency_key) VALUES(7,77,'old-link',770,1,'old queued text',0,'queued',1,'old-queue')")
        conn.execute("INSERT INTO dm_event_health(telegram_id,last_business_connection_at,updated_at) VALUES(7,123,123)")
        conn.commit()
        db.init_db()
        outbox = db.one('SELECT account_user_id,transport_ref,transport,status,text FROM dm_outbox WHERE id=1')
        self.assertEqual(outbox['account_user_id'],77)
        self.assertEqual(outbox['transport_ref'],'old-link')
        self.assertEqual(outbox['transport'],'legacy')
        self.assertEqual(outbox['status'],'cancelled')
        self.assertEqual(outbox['text'],'old queued text')
        health = db.one('SELECT last_userbot_connection_at FROM dm_event_health WHERE telegram_id=7')
        self.assertEqual(health['last_userbot_connection_at'],123)
        tables={r['name'] for r in db.all_rows("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertFalse({'dm_connections','dm_link_codes','dm_account_links'} & tables)
        self.assertIn('accounts',tables)

    def test_legacy_dm_settings_gain_schedule_and_greeting_columns(self):
        conn = db._conn()
        conn.executescript("""
            CREATE TABLE users (telegram_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
                balance INTEGER DEFAULT 0, premium_until INTEGER DEFAULT 0, plan TEXT DEFAULT 'free',
                created_at INTEGER DEFAULT 0, updated_at INTEGER DEFAULT 0);
            CREATE TABLE dm_settings (telegram_id INTEGER PRIMARY KEY, personal_enabled INTEGER NOT NULL DEFAULT 0,
                personal_text TEXT NOT NULL DEFAULT 'old default', updated_at INTEGER NOT NULL DEFAULT 0);
        """)
        conn.execute("INSERT INTO users(telegram_id,username,first_name) VALUES(55,'legacy','Legacy')")
        conn.execute("INSERT INTO dm_settings(telegram_id,personal_enabled,personal_text,updated_at) VALUES(55,1,'Old reply',1)")
        conn.commit()
        db.init_db()
        cols = {r['name'] for r in conn.execute('PRAGMA table_info(dm_settings)').fetchall()}
        required = {'personal_schedule_enabled','personal_schedule_mode','personal_work_start','personal_work_end',
                    'personal_timezone','personal_work_reply','personal_off_reply','personal_greeting_reply','personal_greetings_enabled'}
        self.assertTrue(required <= cols)
        row = db.one('SELECT * FROM dm_settings WHERE telegram_id=55')
        self.assertEqual(row['personal_text'], 'Old reply')
        self.assertEqual(row['personal_schedule_mode'], 'every_day')
        self.assertEqual(row['personal_timezone'], 'Asia/Tashkent')
        self.assertEqual(row['personal_greetings_enabled'], 0)
        self.assertTrue(row['personal_greeting_reply'])

    def test_legacy_all_rule_is_archived_and_promoted_to_standard_only_when_default(self):
        db.init_db()
        db.register_user(71, 'legacy71', 'Legacy 71')
        db.register_user(72, 'legacy72', 'Legacy 72')
        default_text = 'Salom! Xabaringiz uchun rahmat, tez orada aloqaga chiqaman.'
        db.execute('INSERT INTO dm_settings(telegram_id,personal_text,updated_at) VALUES(?,?,?)',
                   (71, default_text, 1))
        db.execute('INSERT INTO dm_settings(telegram_id,personal_text,updated_at) VALUES(?,?,?)',
                   (72, 'MY CUSTOM STANDARD', 1))
        now = 12345
        for owner, body in ((71, 'OLD CATCH ALL'), (72, 'OLD OTHER CATCH ALL')):
            db.execute("""INSERT INTO dm_reply_rules(telegram_id,title,match_type,match_value,reply_text,priority,is_enabled,created_at,updated_at)
                         VALUES(?, 'Legacy all', 'all', '*', ?, 100, 1, ?, ?)""", (owner, body, now, now))
        db.init_db()
        first = db.one('SELECT personal_text FROM dm_settings WHERE telegram_id=71')
        second = db.one('SELECT personal_text FROM dm_settings WHERE telegram_id=72')
        self.assertEqual(first['personal_text'], 'OLD CATCH ALL')
        self.assertEqual(second['personal_text'], 'MY CUSTOM STANDARD')
        rows = db.all_rows("SELECT telegram_id,is_enabled FROM dm_reply_rules WHERE match_type='all' ORDER BY telegram_id")
        self.assertEqual([(r['telegram_id'], r['is_enabled']) for r in rows], [(71, 0), (72, 0)])
        # Migration is safe to repeat: it never overwrites a user's chosen standard reply.
        db.init_db()
        self.assertEqual(db.one('SELECT personal_text FROM dm_settings WHERE telegram_id=72')['personal_text'], 'MY CUSTOM STANDARD')

    def test_legacy_delivery_and_reply_tables_gain_link_fields(self):
        conn = db._conn()
        conn.executescript("""
            CREATE TABLE users (telegram_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
                balance INTEGER DEFAULT 0, premium_until INTEGER DEFAULT 0, plan TEXT DEFAULT 'free',
                created_at INTEGER DEFAULT 0, updated_at INTEGER DEFAULT 0);
            CREATE TABLE processes (id INTEGER PRIMARY KEY, telegram_id INTEGER, group_set_id INTEGER,
                text_set_id INTEGER, name TEXT, state TEXT, current_cycle INTEGER DEFAULT 0,
                last_error TEXT, updated_at INTEGER DEFAULT 0);
            CREATE TABLE deliveries (id INTEGER PRIMARY KEY AUTOINCREMENT, process_id INTEGER,
                cycle_no INTEGER, group_id INTEGER, item_index INTEGER, state TEXT, message_id INTEGER,
                error TEXT, updated_at INTEGER, UNIQUE(process_id,cycle_no,group_id,item_index));
            CREATE TABLE replies (id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id INTEGER, process_id INTEGER,
                group_id INTEGER, original_message_id INTEGER, reply_message_id INTEGER, reply_text TEXT, created_at INTEGER);
            CREATE TABLE dm_outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id INTEGER,
                business_user_id INTEGER, business_connection_id TEXT, chat_id INTEGER,
                source_message_id INTEGER, reply_to_message_id INTEGER, text TEXT, send_at INTEGER,
                status TEXT, attempts INTEGER DEFAULT 0, last_error TEXT, created_at INTEGER,
                sent_at INTEGER, sent_message_id INTEGER, idempotency_key TEXT UNIQUE);
        """)
        conn.execute("INSERT INTO users(telegram_id,username,first_name,plan,premium_until,balance,created_at,updated_at) VALUES(1,'legacy','Legacy','free',0,0,1,1)")
        conn.commit()
        db.init_db()
        delivery_cols = {r['name'] for r in conn.execute('PRAGMA table_info(deliveries)').fetchall()}
        reply_cols = {r['name'] for r in conn.execute('PRAGMA table_info(replies)').fetchall()}
        self.assertTrue({'group_title','group_link'} <= delivery_cols)
        self.assertTrue({'group_title','group_link','original_message_link','reply_message_link'} <= reply_cols)
        outbox_cols = {r['name'] for r in conn.execute('PRAGMA table_info(dm_outbox)').fetchall()}
        self.assertIn('rule_id', outbox_cols)
        self.assertEqual(conn.execute('SELECT username FROM users WHERE telegram_id=1').fetchone()[0], 'legacy')
        self.assertTrue({'subscriber_campaigns','subscriber_campaign_invites','subscriber_campaign_members'} <= {r['name'] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()})

    def test_legacy_campaign_members_migrate_target_eligibility_without_reclassifying_gate_only_users(self):
        db.init_db()
        db.register_user(700, 'campaign_owner', 'Campaign Owner')
        now = 1_900_000_000
        campaign_id = campaigns.create_campaign_record(
            telegram_id=700, name='Legacy campaign', chat_id=-100700,
            chat_title='Legacy group', chat_username='legacy_group', chat_type='supergroup',
            invite_link='', baseline_member_count=10, target_count=10, retention_days=90,
            active_post_enabled=False, active_post_text=None, active_interval_hours=24, now=now,
        )
        db.execute("INSERT INTO subscriber_campaign_members(campaign_id,telegram_user_id,first_joined_at,last_joined_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target) VALUES(?,?,?,?,1,1,?,?,1)",
                   (campaign_id, 701, now, now, now, now))
        db.execute("INSERT INTO subscriber_campaign_members(campaign_id,telegram_user_id,first_joined_at,last_joined_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target) VALUES(?,?,?,?,1,0,?,?,0)",
                   (campaign_id, 702, now, now, now, now))

        conn = db._conn()
        try:
            conn.execute('PRAGMA foreign_keys=OFF')
            conn.execute('ALTER TABLE subscriber_campaign_members RENAME TO subscriber_campaign_members_newer')
            conn.execute("""CREATE TABLE subscriber_campaign_members (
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
                UNIQUE(campaign_id,telegram_user_id)
            )""")
            conn.execute("""INSERT INTO subscriber_campaign_members
                (id,campaign_id,telegram_user_id,username,first_name,first_joined_at,last_joined_at,left_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target)
                SELECT id,campaign_id,telegram_user_id,username,first_name,first_joined_at,last_joined_at,left_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target
                FROM subscriber_campaign_members_newer""")
            conn.execute('DROP TABLE subscriber_campaign_members_newer')
            conn.commit()
        finally:
            conn.close()
        db.init_db()
        rows = db.all_rows('SELECT telegram_user_id,counts_toward_target,target_eligible FROM subscriber_campaign_members WHERE campaign_id=? ORDER BY telegram_user_id',
                           (campaign_id,))
        self.assertEqual([(int(r['telegram_user_id']),int(r['counts_toward_target']),int(r['target_eligible'])) for r in rows],
                         [(701,1,1),(702,0,0)])


if __name__ == '__main__':
    unittest.main()
