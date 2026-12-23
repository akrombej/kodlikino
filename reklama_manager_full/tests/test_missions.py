from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from app import campaigns, db, missions


class MissionsAndPenaltiesTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self._old_db = db.DB_PATH
        db.DB_PATH = str(Path(self.tmpdir.name) / 'test_missions.db')
        db.init_db()
        self.now = 1_750_000_000
        db.register_user(1001, 'owner', 'Owner')
        db.execute("UPDATE users SET balance=1000 WHERE telegram_id=1001")
        self.cid = campaigns.create_campaign_record(
            telegram_id=1001, name='Test Order', chat_id=-100999888,
            chat_title='Test Group', chat_username='testgroup', chat_type='supergroup',
            invite_link=None, baseline_member_count=10, target_count=50, retention_days=90, active_post_enabled=False, active_post_text=None, active_interval_hours=24, now=self.now,
        )
        db.execute("UPDATE subscriber_campaigns SET price_paid=100 WHERE id=?", (self.cid,))
        self.mission = missions.create_mission_for_campaign(self.cid, 100.0, self.now)

    def tearDown(self):
        db.DB_PATH = self._old_db
        self.tmpdir.cleanup()

    def _make_premium(self, uid: int, balance: float = 0.0):
        db.register_user(uid, f'p{uid}', f'Prem {uid}')
        db.execute("UPDATE users SET plan='premium',premium_until=?,balance=? WHERE telegram_id=?",
                   (self.now + 86400 * 30, balance, uid))

    def test_reward_math_and_20_slot_limit(self):
        self.assertIsNotNone(self.mission)
        self.assertEqual(float(self.mission['admin_share']), 50.0)
        self.assertEqual(float(self.mission['user_pool']), 50.0)
        self.assertEqual(float(self.mission['reward_per_user']), 2.5)
        self.assertEqual(int(self.mission['max_slots']), 20)

        for i in range(20):
            uid = 2000 + i
            self._make_premium(uid)
            via_auto = (i == 0)
            res = missions.claim_mission(uid, int(self.mission['id']), via_auto=via_auto, now=self.now + 5)
            expected = 1.25 if via_auto else 2.5
            self.assertEqual(res['net_reward'], expected)
            self.assertEqual(missions.list_available_missions(uid, self.now + 6), [])

        # 21st Premium user must be rejected.
        self._make_premium(2099)
        with self.assertRaises(ValueError):
            missions.claim_mission(2099, int(self.mission['id']), now=self.now + 10)

    def test_free_user_and_owner_cannot_claim_mission(self):
        db.register_user(3001, 'free1', 'Free 1')
        self.assertEqual(missions.list_available_missions(3001, self.now + 1), [])
        with self.assertRaises(ValueError):
            missions.claim_mission(3001, int(self.mission['id']), now=self.now + 1)

        self._make_premium(1001, balance=1000)
        self.assertEqual(missions.list_available_missions(1001, self.now + 1), [])
        with self.assertRaises(ValueError):
            missions.claim_mission(1001, int(self.mission['id']), now=self.now + 1)

    def test_three_strike_penalties_on_early_leave(self):
        uid = 4001
        self._make_premium(uid, balance=10.0)

        # Strike 1: 50% of 2.5 = 1.25 deducted from 12.5 -> 11.25
        missions.claim_mission(uid, int(self.mission['id']), via_auto=False, now=self.now + 1)
        p1 = missions.handle_mission_member_leave(self.cid, uid, self.now + 10)
        self.assertEqual(p1['violations'], 1)
        self.assertEqual(p1['balance'], 11.25)

        # Strike 2 on another campaign: all balance taken and negative debt written
        cid2 = campaigns.create_campaign_record(
            telegram_id=1001, name='Order 2', chat_id=-100999889,
            chat_title='Group 2', chat_username='group2', chat_type='supergroup',
            invite_link=None, baseline_member_count=10, target_count=50, retention_days=90, active_post_enabled=False, active_post_text=None, active_interval_hours=24, now=self.now,
        )
        m2 = missions.create_mission_for_campaign(cid2, 100.0, self.now)
        missions.claim_mission(uid, int(m2['id']), via_auto=False, now=self.now + 20)
        # Balance is now 11.25 + 2.5 = 13.75 -> taken and -13.75 debt written
        p2 = missions.handle_mission_member_leave(cid2, uid, self.now + 30)
        self.assertEqual(p2['violations'], 2)
        self.assertEqual(p2['balance'], -13.75)

        # Strike 3: Premium revoked + min 90 days required
        cid3 = campaigns.create_campaign_record(
            telegram_id=1001, name='Order 3', chat_id=-100999890,
            chat_title='Group 3', chat_username='group3', chat_type='supergroup',
            invite_link=None, baseline_member_count=10, target_count=50, retention_days=90, active_post_enabled=False, active_post_text=None, active_interval_hours=24, now=self.now,
        )
        m3 = missions.create_mission_for_campaign(cid3, 100.0, self.now)
        missions.claim_mission(uid, int(m3['id']), via_auto=False, now=self.now + 40)
        p3 = missions.handle_mission_member_leave(cid3, uid, self.now + 50)
        self.assertEqual(p3['violations'], 3)
        u = db.get_user(uid)
        self.assertEqual(u['plan'], 'free')
        self.assertEqual(int(u['premium_until']), 0)
        self.assertEqual(int(u['min_premium_days_required']), 90)



    def test_pre_join_reservation_prevents_21st_join_and_releases_on_cancel(self):
        mid = int(self.mission['id'])
        for i in range(20):
            uid = 5000 + i
            self._make_premium(uid)
            self.assertTrue(missions.reserve_mission_slot(uid, mid, self.now + 1))
        # 21st user cannot reserve while 20 slots are reserved
        self._make_premium(5099)
        self.assertFalse(missions.reserve_mission_slot(5099, mid, self.now + 1))
        # Releasing one slot allows the 21st user to reserve
        missions.release_mission_slot(5000, mid)
        self.assertTrue(missions.reserve_mission_slot(5099, mid, self.now + 1))

if __name__ == '__main__':
    unittest.main()
