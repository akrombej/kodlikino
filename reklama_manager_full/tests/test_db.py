import tempfile
import unittest
from pathlib import Path

from app import db


class DatabaseSmokeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_path = db.DB_PATH
        db.DB_PATH = str(Path(self.tmp.name) / 'test.sqlite3')
        db.init_db()

    def tearDown(self):
        db.DB_PATH = self.old_path
        self.tmp.cleanup()

    def test_text_collection_state_transitions(self):
        db.register_user(101, 'alpha', 'Alpha')
        first = db.create_text_set(101, 'First')
        db.add_text_item(first, 'text', 'first message', None, None)
        second = db.create_text_set(101, 'Second')
        self.assertEqual(db.one('SELECT state FROM text_sets WHERE id=?', (first,))['state'], 'paused')
        self.assertEqual(db.one('SELECT state FROM text_sets WHERE id=?', (second,))['state'], 'collecting')
        self.assertEqual(db.get_text_items(first)[0]['text'], 'first message')

    def test_same_group_can_belong_to_multiple_sets_but_not_twice_in_one(self):
        db.register_user(202, 'beta', 'Beta')
        now = 1
        one = db.execute('INSERT INTO group_sets(telegram_id,name,created_at,updated_at) VALUES(?,?,?,?)', (202, 'Sales', now, now))
        two = db.execute('INSERT INTO group_sets(telegram_id,name,created_at,updated_at) VALUES(?,?,?,?)', (202, 'Gaming', now, now))
        for set_id in (one, two):
            db.execute('INSERT INTO group_set_items(set_id,group_id,group_title,created_at) VALUES(?,?,?,?)', (set_id, -100555, 'Shared group', now))
        with self.assertRaises(Exception):
            db.execute('INSERT INTO group_set_items(set_id,group_id,group_title,created_at) VALUES(?,?,?,?)', (one, -100555, 'Shared group', now))

    def test_admin_stars_analytics_counts_only_paid_xtr(self):
        import time
        now = int(time.time())
        db.register_user(303, 'gamma', 'Gamma')
        db.execute('INSERT INTO payments(telegram_id,payload,currency,amount,days,status,created_at,paid_at) VALUES(?,?,?,?,?,?,?,?)',
                   (303, 'paid-xtr', 'XTR', 75, 30, 'paid', now, now))
        db.execute('INSERT INTO payments(telegram_id,payload,currency,amount,days,status,created_at,paid_at) VALUES(?,?,?,?,?,?,?,?)',
                   (303, 'pending-xtr', 'XTR', 100, 30, 'pending', now, None))
        db.execute('INSERT INTO payments(telegram_id,payload,currency,amount,days,status,created_at,paid_at) VALUES(?,?,?,?,?,?,?,?)',
                   (303, 'paid-other', 'USD', 10, 30, 'paid', now, now))
        query = ("SELECT strftime('%Y-%m-%d', paid_at, 'unixepoch', 'localtime') AS day, "
                 "SUM(amount) AS stars, COUNT(*) AS count FROM payments "
                 "WHERE status='paid' AND currency='XTR' AND paid_at>=? AND paid_at IS NOT NULL GROUP BY day ORDER BY day")
        rows = db.all_rows(query, (now-86400,))
        self.assertEqual(sum(r['stars'] for r in rows), 75)
        self.assertEqual(sum(r['count'] for r in rows), 1)
        self.assertEqual(db.one("SELECT COUNT(*) AS n FROM payments WHERE status='pending'")['n'], 1)

    def test_default_free_and_premium_limits(self):
        self.assertEqual(db.setting('free_max_group_sets'), 3)
        self.assertEqual(db.setting('premium_max_group_sets'), 10)
        self.assertEqual(db.setting('free_max_groups_per_set'), 5)
        self.assertEqual(db.setting('premium_max_groups_per_set'), 20)
        self.assertEqual(db.setting('free_max_text_sets'), 3)
        self.assertEqual(db.setting('premium_max_text_sets'), 15)
        self.assertEqual(db.setting('free_max_processes'), 1)
        self.assertEqual(db.setting('premium_max_processes'), 3)


if __name__ == '__main__':
    unittest.main()
