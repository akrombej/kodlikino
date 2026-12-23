from __future__ import annotations
import asyncio
import time
import unittest
from types import SimpleNamespace

from test_dm import FakeClient
from app import db, dm


class FloodWaitError(Exception):
    def __init__(self, seconds):
        super().__init__(f'flood wait {seconds}')
        self.seconds = seconds


class DMFixture:
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        self.old_path = db.DB_PATH
        db.DB_PATH = Path(self.tmp.name) / 'userbot.sqlite3'
        db.init_db()
        db.register_user(100, 'owner', 'Owner')
        dm.ensure_settings(100)
        db.execute('''INSERT INTO accounts(telegram_id,tg_user_id,tg_username,phone_last4,session_cipher,session_nonce,
          dek_master_cipher,dek_master_nonce,dek_pin_cipher,dek_pin_nonce,pin_salt,connected_at)
          VALUES(100,900,'owneruser','1234',x'01',x'01',x'01',x'01',x'01',x'01',x'01',1)''')
        dm.start_trial(100)
        dm.personal_userbot_supervisor._attached.clear()
        dm.personal_userbot_supervisor._stop=asyncio.Event()
        self.client=FakeClient()
        self.old_pool=dm.client_pool
        dm.client_pool=type('Pool', (), {'get': lambda _self, owner_id: _async_return(self.client)})()

    def tearDown(self):
        dm.client_pool=self.old_pool
        dm.personal_userbot_supervisor._attached.clear()
        db.DB_PATH=self.old_path
        self.tmp.cleanup()

    def event(self, message_id=1, chat_id=500, sender_id=500, text='Salom', is_private=True, bot=False):
        return SimpleNamespace(message=SimpleNamespace(id=message_id), is_private=is_private,
          chat_id=chat_id, sender_id=sender_id, sender=SimpleNamespace(bot=bot), raw_text=text)

    def enable(self):
        dm.update_settings(100, {'personal_enabled':1})

    def group_event(self, message_id=901):
        async def get_chat():
            return SimpleNamespace(megagroup=True, broadcast=False)
        async def get_sender():
            return SimpleNamespace(bot=False, is_self=False)
        async def get_reply_message():
            return SimpleNamespace(sender_id=900)
        return SimpleNamespace(chat_id=-100123, id=message_id, sender_id=555,
            is_private=False, is_group=True, get_chat=get_chat,
            get_sender=get_sender, get_reply_message=get_reply_message)

    def enable_group(self):
        dm.update_settings(100, {'group_reply_enabled': 1, 'group_delay_min': 0,
                                 'group_delay_max': 0, 'group_reply_text': 'Guruh reply testi'})


def _async_return(value):
    async def _inner():
        return value
    return _inner()


class DMReliabilityTests(DMFixture, unittest.TestCase):
    def test_private_cancel_refunds_quota_exactly_once(self):
        self.enable()
        self.assertTrue(dm.enqueue_userbot_private_message(100, self.event())['queued'])
        row = db.one("SELECT quota_day_start,quota_reserved FROM dm_outbox")
        used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND day_start=? AND kind='private'", (row['quota_day_start'],))['used']
        self.assertEqual(used, 1)
        self.assertEqual(dm._cancel_queued_private(100, 'manual pause'), 1)
        self.assertEqual(dm._cancel_queued_private(100, 'repeat pause'), 0)
        used2 = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND day_start=? AND kind='private'", (row['quota_day_start'],))['used']
        self.assertEqual(used2, 0)
        self.assertEqual(db.one('SELECT quota_reserved,status FROM dm_outbox')['quota_reserved'], 0)
        self.assertEqual(db.one('SELECT status FROM dm_outbox')['status'], 'cancelled')

    def test_private_definite_failure_refunds_reserved_quota(self):
        self.enable()
        dm.enqueue_userbot_private_message(100, self.event())
        row = db.one('SELECT id,quota_day_start FROM dm_outbox')
        dm._finish_private_outbox(row['id'], 'failed', 'blocked', refund=True)
        used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND day_start=? AND kind='private'", (row['quota_day_start'],))['used']
        self.assertEqual(used, 0)

    def test_private_unknown_result_does_not_refund_to_prevent_duplicate(self):
        self.enable()
        dm.enqueue_userbot_private_message(100, self.event())
        row = db.one('SELECT id,quota_day_start FROM dm_outbox')
        dm._finish_private_outbox(row['id'], 'unknown', 'network timeout', refund=False)
        used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND day_start=? AND kind='private'", (row['quota_day_start'],))['used']
        self.assertEqual(used, 1)

    def test_private_floodwait_respects_full_server_wait(self):
        self.enable()
        dm.enqueue_userbot_private_message(100, self.event())
        row = db.one('SELECT id FROM dm_outbox')
        db.execute('UPDATE dm_outbox SET send_at=0 WHERE id=?', (row['id'],))
        stop = asyncio.Event()
        async def reject_once(chat, text, reply_to=None):
            stop.set()
            raise FloodWaitError(7200)
        self.client.send_message = reject_once
        before = int(time.time())
        asyncio.run(dm.outbox_worker(None, stop))
        item = db.one('SELECT status,send_at,attempts,quota_reserved FROM dm_outbox WHERE id=?', (row['id'],))
        self.assertEqual(item['status'], 'queued')
        self.assertGreaterEqual(item['send_at'], before + 7199)
        self.assertEqual(item['attempts'], 0)
        self.assertEqual(item['quota_reserved'], 1)
        cooldown = db.one('SELECT send_cooldown_until FROM dm_settings WHERE telegram_id=100')['send_cooldown_until']
        self.assertGreaterEqual(cooldown, before + 7199)

    def group_event(self, message_id=901):
        async def get_chat():
            return SimpleNamespace(megagroup=True, broadcast=False)
        async def get_sender():
            return SimpleNamespace(bot=False, is_self=False)
        async def get_reply_message():
            return SimpleNamespace(sender_id=900)
        return SimpleNamespace(chat_id=-100123, id=message_id, sender_id=555,
            is_private=False, is_group=True, get_chat=get_chat,
            get_sender=get_sender, get_reply_message=get_reply_message)

    def enable_group(self):
        dm.update_settings(100, {'group_reply_enabled': 1, 'group_delay_min': 0,
                                 'group_delay_max': 0, 'group_reply_text': 'Guruh reply testi'})

    def test_group_reply_is_persisted_not_sent_inside_event_handler(self):
        self.enable_group()
        asyncio.run(dm.group_supervisor._handle_group_reply(100, self.client, self.group_event()))
        row = db.one('SELECT * FROM dm_group_processed_messages WHERE telegram_id=100')
        self.assertEqual(row['status'], 'queued')
        self.assertEqual(row['account_user_id'], 900)
        self.assertEqual(row['reply_text'], 'Guruh reply testi')
        self.assertEqual(row['quota_reserved'], 1)
        self.assertEqual(len(self.client.sent), 0)

    def test_group_outbox_sends_once_and_records_sent(self):
        self.enable_group()
        asyncio.run(dm.group_supervisor._handle_group_reply(100, self.client, self.group_event()))
        row = db.one('SELECT id FROM dm_group_processed_messages WHERE telegram_id=100')
        db.execute('UPDATE dm_group_processed_messages SET send_at=0 WHERE id=?', (row['id'],))
        stop = asyncio.Event()
        async def send_and_stop(chat, text, reply_to=None):
            msg = await FakeClient.send_message(self.client, chat, text, reply_to)
            stop.set()
            return msg
        self.client.send_message = send_and_stop
        asyncio.run(dm.group_outbox_worker(stop))
        item = db.one('SELECT status,quota_reserved,sent_message_id FROM dm_group_processed_messages WHERE id=?', (row['id'],))
        self.assertEqual(item['status'], 'sent')
        self.assertEqual(item['quota_reserved'], 0)
        self.assertEqual(item['sent_message_id'], 9001)
        self.assertEqual(len(self.client.sent), 1)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM dm_reply_logs WHERE kind='group' AND status='sent'")['n'], 1)

    def test_group_floodwait_keeps_durable_queue_and_full_wait(self):
        self.enable_group()
        asyncio.run(dm.group_supervisor._handle_group_reply(100, self.client, self.group_event()))
        row = db.one('SELECT id FROM dm_group_processed_messages WHERE telegram_id=100')
        db.execute('UPDATE dm_group_processed_messages SET send_at=0 WHERE id=?', (row['id'],))
        stop = asyncio.Event()
        async def reject_once(chat, text, reply_to=None):
            stop.set()
            raise FloodWaitError(3600)
        self.client.send_message = reject_once
        before = int(time.time())
        asyncio.run(dm.group_outbox_worker(stop))
        item = db.one('SELECT status,send_at,attempts,quota_reserved FROM dm_group_processed_messages WHERE id=?', (row['id'],))
        self.assertEqual(item['status'], 'queued')
        self.assertGreaterEqual(item['send_at'], before + 3599)
        self.assertEqual(item['attempts'], 0)
        self.assertEqual(item['quota_reserved'], 1)

    def test_disabling_group_reply_cancels_queued_and_refunds(self):
        self.enable_group()
        asyncio.run(dm.group_supervisor._handle_group_reply(100, self.client, self.group_event()))
        row = db.one('SELECT quota_day_start FROM dm_group_processed_messages WHERE telegram_id=100')
        self.assertEqual(dm._cancel_queued_group(100, 'off'), 1)
        used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND day_start=? AND kind='group'", (row['quota_day_start'],))['used']
        self.assertEqual(used, 0)
        self.assertEqual(db.one('SELECT status FROM dm_group_processed_messages WHERE telegram_id=100')['status'], 'cancelled')

    def test_duplicate_group_event_never_creates_second_queue_item(self):
        self.enable_group()
        first = asyncio.run(dm.group_supervisor._handle_group_reply(100, self.client, self.group_event()))
        second = asyncio.run(dm.group_supervisor._handle_group_reply(100, self.client, self.group_event()))
        self.assertEqual(db.one('SELECT COUNT(*) n FROM dm_group_processed_messages')['n'], 1)

    def test_operator_pause_cancels_queued_private_and_refunds(self):
        self.enable()
        dm.enqueue_userbot_private_message(100, self.event())
        row = db.one('SELECT quota_day_start FROM dm_outbox')
        dm._mark_manual_pause(100, 900, 500, 30)
        item = db.one('SELECT status,quota_reserved FROM dm_outbox')
        used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND day_start=? AND kind='private'", (row['quota_day_start'],))['used']
        self.assertEqual(item['status'], 'cancelled')
        self.assertEqual(item['quota_reserved'], 0)
        self.assertEqual(used, 0)

    def test_private_chat_count_does_not_charge_failed_items(self):
        self.enable()
        dm.enqueue_userbot_private_message(100, self.event())
        row = db.one('SELECT id FROM dm_outbox')
        dm._finish_private_outbox(row['id'], 'failed', 'known not sent', refund=True)
        self.assertTrue(dm.enqueue_userbot_private_message(100, self.event(message_id=2))['queued'])
        self.assertEqual(db.one("SELECT COUNT(*) n FROM dm_outbox WHERE status='queued'")['n'], 1)


if __name__ == '__main__':
    unittest.main()

class DMTimezoneQuotaTests(DMFixture, unittest.TestCase):
    def test_daily_quota_boundary_uses_owner_timezone(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        db.execute("UPDATE dm_settings SET personal_timezone='America/New_York' WHERE telegram_id=100")
        instant = int(datetime(2026, 11, 25, 0, 30, tzinfo=ZoneInfo('Asia/Tashkent')).timestamp())
        actual = dm._owner_day_start(100, instant)
        local = datetime.fromtimestamp(actual, ZoneInfo('America/New_York'))
        self.assertEqual((local.year, local.month, local.day), (2026, 11, 24))

    def test_group_listener_detach_removes_old_handler(self):
        supervisor = dm.GroupReplySupervisor()
        async def noop(event):
            return None
        self.client.add_event_handler(noop, ('event', {}))
        supervisor._attached[100] = (self.client, noop)
        asyncio.run(supervisor._detach(100))
        self.assertEqual(len(self.client.handlers), 0)
        self.assertNotIn(100, supervisor._attached)


class DMScenarioCatalogTests(unittest.TestCase):
    def test_500_dm_scenarios_are_complete_and_unique(self):
        import csv
        from pathlib import Path
        path = Path(__file__).resolve().parents[1] / 'reports' / 'DM_500_SENARIY.csv'
        with path.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 500)
        self.assertEqual(len({r['scenario_id'] for r in rows}), 500)
        self.assertEqual(len({r['predicted_event'] for r in rows}), 500)
        required = {'preconditions','expected_decision','expected_state','recovery_or_user_action','likelihood_estimate','severity','code_area'}
        self.assertTrue(all(required.issubset(r) and all(r[k].strip() for k in required) for r in rows))

class DMWorkerSupervisorTests(unittest.IsolatedAsyncioTestCase):
    async def test_resilient_worker_restarts_after_unexpected_crash(self):
        stop = asyncio.Event()
        calls = {'n': 0}
        async def worker():
            calls['n'] += 1
            if calls['n'] == 1:
                raise RuntimeError('synthetic worker crash')
            stop.set()
        with self.assertLogs('reklama_manager.dm', level='ERROR'):
            await dm.resilient_worker(worker, stop, 'test-dm-worker', retry_delay=0.01)
        self.assertEqual(calls['n'], 2)

class DMLeaseRecoveryTests(DMFixture, unittest.TestCase):
    def test_expired_sending_items_become_unknown_without_quota_refund(self):
        self.enable()
        dm.enqueue_userbot_private_message(100, self.event())
        private = db.one('SELECT id,quota_day_start FROM dm_outbox')
        self.enable_group()
        asyncio.run(dm.group_supervisor._handle_group_reply(100, self.client, self.group_event()))
        group = db.one('SELECT id,quota_day_start FROM dm_group_processed_messages')
        db.execute("UPDATE dm_outbox SET status='sending',lease_until=100 WHERE id=?", (private['id'],))
        db.execute("UPDATE dm_group_processed_messages SET status='sending',lease_until=100 WHERE id=?", (group['id'],))
        result = dm.recover_stale_sending_items(now=101)
        self.assertEqual(result, {'private': 1, 'group': 1})
        self.assertEqual(db.one('SELECT status,quota_reserved FROM dm_outbox WHERE id=?', (private['id'],))['status'], 'unknown')
        self.assertEqual(db.one('SELECT quota_reserved FROM dm_outbox WHERE id=?', (private['id'],))['quota_reserved'], 0)
        self.assertEqual(db.one('SELECT status,quota_reserved FROM dm_group_processed_messages WHERE id=?', (group['id'],))['status'], 'unknown')
        self.assertEqual(db.one('SELECT quota_reserved FROM dm_group_processed_messages WHERE id=?', (group['id'],))['quota_reserved'], 0)
        p_used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND day_start=? AND kind='private'", (private['quota_day_start'],))['used']
        g_used = db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND day_start=? AND kind='group'", (group['quota_day_start'],))['used']
        self.assertEqual(p_used, 1)
        self.assertEqual(g_used, 1)

class DMLifespanSupervisorTests(unittest.TestCase):
    def test_group_and_personal_supervisors_are_restart_supervised(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / 'app' / 'main.py').read_text(encoding='utf-8')
        self.assertIn("resilient_worker(lambda: dm_service.group_supervisor.run()", source)
        self.assertIn("resilient_worker(lambda: dm_service.personal_userbot_supervisor.run()", source)
