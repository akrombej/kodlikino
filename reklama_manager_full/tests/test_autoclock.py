import asyncio
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from app import db
from app import autoclock


class FakeClient:
    def __init__(self):
        self.tg_user_id = 999001
        self.first_name = 'Aziz'
        self.last_name = 'Sattorov'
        self.about = 'Oldingi bio matni'
        self.updates = []


class FakePool:
    def __init__(self, client):
        self.client = client

    async def get(self, uid):
        return self.client


class AutoClockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_path = db.DB_PATH
        db.DB_PATH = str(Path(self.tmp.name) / 'clock.sqlite3')
        db.init_db()
        self.uid = 555100
        db.register_user(self.uid, 'rmuser', 'RM User')
        db.execute('''INSERT INTO accounts(telegram_id,tg_user_id,tg_username,phone_last4,
                     session_cipher,session_nonce,dek_master_cipher,dek_master_nonce,
                     dek_pin_cipher,dek_pin_nonce,pin_salt,connected_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (self.uid, 999001, 'aziz', '1234', b'a', b'b', b'c', b'd', b'e', b'f', b'g', int(time.time())))
        self.client = FakeClient()
        self.service = autoclock.AutoClockService()
        async def read_profile(client):
            return client.tg_user_id, client.first_name, client.last_name, client.about
        async def write_profile(client, first_name, last_name, about):
            client.updates.append((first_name, last_name, about))
            client.first_name, client.last_name = first_name, last_name
            if about is not None:
                client.about = about
        self.service._read_profile = read_profile
        self.service._write_profile = write_profile
        self.pool_patch = patch('app.autoclock._client_pool', return_value=FakePool(self.client))
        self.pool_patch.start()

    def tearDown(self):
        self.pool_patch.stop()
        db.DB_PATH = self.old_path
        self.tmp.cleanup()

    def test_clock_styles_are_real_unicode_digit_sets(self):
        sample = datetime(2026, 12, 3, 18, 46)
        values = {key: autoclock.format_clock_time(sample, key) for key in autoclock.CLOCK_STYLES}
        self.assertEqual(values['regular'], '18:46')
        self.assertEqual(values['bold'], '𝟏𝟖:𝟒𝟔')
        self.assertEqual(values['double_struck'], '𝟙𝟠:𝟜𝟞')
        self.assertEqual(values['sans'], '𝟣𝟪:𝟦𝟨')
        self.assertEqual(values['sans_bold'], '𝟭𝟴:𝟰𝟲')
        self.assertEqual(values['monospace'], '𝟷𝟾:𝟺𝟼')
        self.assertEqual(values['fullwidth'], '１８：４６')
        self.assertEqual(len(set(values.values())), len(values))

    def test_12_hour_format_and_timezone_validation(self):
        sample = datetime(2026, 12, 3, 18, 6)
        self.assertEqual(autoclock.format_clock_time(sample, 'regular', '12h'), '6:06 PM')
        self.assertEqual(autoclock.validate_timezone('Asia/Tashkent'), 'Asia/Tashkent')
        with self.assertRaises(autoclock.AutoClockError):
            autoclock.validate_timezone('Unknown/Nowhere')

    def test_free_activation_updates_visible_name_and_adds_attribution(self):
        asyncio.run(self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot'))
        self.assertEqual(self.client.first_name, 'Aziz')
        self.assertTrue(self.client.last_name.startswith('Sattorov | '))
        self.assertRegex(self.client.last_name.split(' | ', 1)[1], r'^[𝟬-𝟵]{2}:[𝟬-𝟵]{2}$')
        self.assertEqual(self.client.about, 'Ushbu soat @my_test_clock_bot orqali o‘rnatildi')
        self.assertTrue(self.service.status(self.uid)['enabled'])

    def test_disable_restores_original_name_and_bio(self):
        asyncio.run(self.service.enable(self.uid, 'bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot'))
        asyncio.run(self.service.disable(self.uid))
        self.assertEqual((self.client.first_name, self.client.last_name, self.client.about),
                         ('Aziz', 'Sattorov', 'Oldingi bio matni'))
        status = self.service.status(self.uid)
        self.assertFalse(status['enabled'])
        self.assertFalse(status['pending_restore'])

    def test_premium_upgrade_removes_attribution_and_downgrade_restores_it(self):
        asyncio.run(self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot'))
        db.execute('UPDATE users SET premium_until=? WHERE telegram_id=?', (int(time.time()) + 86400, self.uid))
        asyncio.run(self.service._process_user(self.uid, force=True))
        self.assertEqual(self.client.about, 'Oldingi bio matni')
        db.execute('UPDATE users SET premium_until=0 WHERE telegram_id=?', (self.uid,))
        asyncio.run(self.service._process_user(self.uid, force=True))
        self.assertEqual(self.client.about, 'Ushbu soat @my_test_clock_bot orqali o‘rnatildi')
        asyncio.run(self.service.disable(self.uid))
        self.assertEqual(self.client.about, 'Oldingi bio matni')

    def test_manual_profile_edits_are_captured_before_restore(self):
        asyncio.run(self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot'))
        row = db.one('SELECT last_applied_suffix FROM auto_clock_settings WHERE telegram_id=?', (self.uid,))
        self.client.first_name = 'Aziza'
        self.client.last_name = 'YangiFamiliya | ' + row['last_applied_suffix']
        self.client.about = 'Foydalanuvchi yozgan yangi bio'
        asyncio.run(self.service._process_user(self.uid, force=True))
        self.assertEqual(self.client.first_name, 'Aziza')
        self.assertTrue(self.client.last_name.startswith('YangiFamiliya | '))
        asyncio.run(self.service.disable(self.uid))
        self.assertEqual((self.client.first_name, self.client.last_name, self.client.about),
                         ('Aziza', 'YangiFamiliya', 'Foydalanuvchi yozgan yangi bio'))

    def test_manual_bio_with_similar_attribution_prefix_is_preserved(self):
        asyncio.run(self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot'))
        manual_bio = 'Ushbu soat @another_clock_bot orqali o‘rnatildi'
        self.client.about = manual_bio
        asyncio.run(self.service._process_user(self.uid, force=True))
        self.assertEqual(self.client.about, 'Ushbu soat @my_test_clock_bot orqali o‘rnatildi')
        asyncio.run(self.service.disable(self.uid))
        self.assertEqual(self.client.about, manual_bio)

    def test_bot_username_is_resolved_when_premium_expires(self):
        db.execute('UPDATE users SET premium_until=? WHERE telegram_id=?', (int(time.time()) + 86400, self.uid))
        async def username_provider():
            return 'my_test_clock_bot'
        self.service.bot_username_provider = username_provider
        asyncio.run(self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', ''))
        self.assertEqual(self.client.about, 'Oldingi bio matni')
        db.execute('UPDATE users SET premium_until=0 WHERE telegram_id=?', (self.uid,))
        asyncio.run(self.service._process_user(self.uid, force=True))
        self.assertEqual(self.client.about, 'Ushbu soat @my_test_clock_bot orqali o‘rnatildi')
        saved = db.one('SELECT bot_username FROM auto_clock_settings WHERE telegram_id=?', (self.uid,))
        self.assertEqual(saved['bot_username'], 'my_test_clock_bot')

    def test_restore_remains_pending_after_temporary_telegram_failure(self):
        asyncio.run(self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot'))
        original_writer = self.service._write_profile
        calls = {'count': 0}
        async def intermittent_writer(client, first_name, last_name, about):
            calls['count'] += 1
            if calls['count'] == 1:
                raise RuntimeError('temporary Telegram failure')
            await original_writer(client, first_name, last_name, about)
        self.service._write_profile = intermittent_writer
        asyncio.run(self.service.disable(self.uid))
        self.assertTrue(self.service.status(self.uid)['pending_restore'])
        self.service._write_profile = original_writer
        row = db.one('SELECT next_retry_at FROM auto_clock_settings WHERE telegram_id=?', (self.uid,))
        db.execute('UPDATE auto_clock_settings SET next_retry_at=0 WHERE telegram_id=?', (self.uid,))
        asyncio.run(self.service._process_user(self.uid, force=True))
        self.assertFalse(self.service.status(self.uid)['pending_restore'])
        self.assertEqual((self.client.first_name, self.client.last_name, self.client.about),
                         ('Aziz', 'Sattorov', 'Oldingi bio matni'))

    def test_settings_can_be_saved_while_clock_is_off(self):
        result = asyncio.run(self.service.configure(self.uid, enabled=False, font_style='monospace',
                                                     time_format='12h', timezone='UTC'))
        self.assertFalse(result['enabled'])
        self.assertEqual(result['font_style'], 'monospace')
        self.assertEqual(result['time_format'], '12h')
        self.assertEqual(result['timezone'], 'UTC')
        self.assertEqual(self.client.updates, [])

    def test_scheduler_survives_a_transient_database_error(self):
        class StopAfterFirstWait(asyncio.Event):
            async def wait(self):
                self.set()
                return True
        stop_event = StopAfterFirstWait()
        with patch('app.autoclock.db.all_rows', side_effect=RuntimeError('temporary database failure')) as query:
            asyncio.run(self.service.scheduler(stop_event))
        self.assertEqual(query.call_count, 1)
        self.assertTrue(stop_event.is_set())

    def test_telegram_utf16_name_limit_is_checked_without_truncation(self):
        self.client.last_name = '😀' * 30
        with self.assertRaises(autoclock.AutoClockError):
            asyncio.run(self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot'))
        self.assertEqual(self.client.last_name, '😀' * 30)
        self.assertIsNone(db.one('SELECT telegram_id FROM auto_clock_settings WHERE telegram_id=?', (self.uid,)))

    def test_disconnecting_when_clock_was_never_enabled_does_not_queue_restore(self):
        self.service._insert_inactive_options(self.uid, 'sans_bold', '24h', 'Asia/Tashkent')
        asyncio.run(self.service.disable(self.uid))
        self.assertFalse(self.service.status(self.uid)['pending_restore'])
        self.assertEqual(self.client.updates, [])


    def test_enable_request_returns_immediately_and_applies_in_background(self):
        async def scenario():
            started = asyncio.Event()
            release = asyncio.Event()
            original_read = self.service._read_profile
            async def slow_read(client):
                started.set()
                await release.wait()
                return await original_read(client)
            self.service._read_profile = slow_read
            result = await self.service.configure(self.uid, enabled=True, bot_username='my_test_clock_bot')
            self.assertTrue(result['busy'])
            self.assertEqual(result['operation_state'], 'enabling')
            await asyncio.wait_for(started.wait(), timeout=1)
            self.assertTrue(self.service.status(self.uid)['enabled'])
            self.assertTrue(self.service.status(self.uid)['busy'])
            release.set()
            await asyncio.wait_for(self.service._tasks[self.uid], timeout=2)
            final = self.service.status(self.uid)
            self.assertTrue(final['enabled'])
            self.assertFalse(final['busy'])
            self.assertFalse(final['last_error'])
            self.assertIn(' | ', self.client.last_name)
        asyncio.run(scenario())

    def test_disable_request_returns_immediately_and_restores_in_background(self):
        async def scenario():
            await self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot')
            started = asyncio.Event()
            release = asyncio.Event()
            original_writer = self.service._write_profile
            async def slow_writer(client, first_name, last_name, about):
                started.set()
                await release.wait()
                await original_writer(client, first_name, last_name, about)
            self.service._write_profile = slow_writer
            result = await self.service.configure(self.uid, enabled=False)
            self.assertTrue(result['busy'])
            self.assertEqual(result['operation_state'], 'disabling')
            self.assertFalse(result['enabled'])
            await asyncio.wait_for(started.wait(), timeout=1)
            release.set()
            await asyncio.wait_for(self.service._tasks[self.uid], timeout=2)
            final = self.service.status(self.uid)
            self.assertFalse(final['enabled'])
            self.assertFalse(final['pending_restore'])
            self.assertFalse(final['busy'])
            self.assertEqual((self.client.first_name, self.client.last_name, self.client.about),
                             ('Aziz', 'Sattorov', 'Oldingi bio matni'))
        asyncio.run(scenario())

    def test_parallel_toggle_is_rejected_while_operation_is_pending(self):
        async def scenario():
            started = asyncio.Event()
            release = asyncio.Event()
            original_read = self.service._read_profile
            async def slow_read(client):
                started.set()
                await release.wait()
                return await original_read(client)
            self.service._read_profile = slow_read
            await self.service.configure(self.uid, enabled=True, bot_username='my_test_clock_bot')
            with self.assertRaises(autoclock.AutoClockError):
                await self.service.configure(self.uid, enabled=False)
            await asyncio.wait_for(started.wait(), timeout=1)
            release.set()
            await asyncio.wait_for(self.service._tasks[self.uid], timeout=2)
            self.assertTrue(self.service.status(self.uid)['enabled'])
        asyncio.run(scenario())

    def test_transient_background_activation_failure_keeps_choice_and_reports_retry(self):
        async def scenario():
            async def fail_read(client):
                raise RuntimeError('Telegram vaqtincha ulanmayapti')
            self.service._read_profile = fail_read
            result = await self.service.configure(self.uid, enabled=True, bot_username='my_test_clock_bot')
            self.assertTrue(result['busy'])
            await asyncio.wait_for(self.service._tasks[self.uid], timeout=2)
            final = self.service.status(self.uid)
            self.assertTrue(final['enabled'])  # User consent is retained; the Telegram profile is not falsely marked as applied.
            self.assertFalse(final['busy'])
            self.assertFalse(final['applied'])
            self.assertGreater(final['next_retry_at'], int(time.time()))
            self.assertIn('Telegram vaqtincha ulanmayapti', final['last_error'])
        asyncio.run(scenario())

    def test_status_exposes_recoverable_operation_state(self):
        self.service._insert_inactive_options(self.uid, 'sans_bold', '24h', 'Asia/Tashkent')
        db.execute("UPDATE auto_clock_settings SET operation_state='disabling' WHERE telegram_id=?", (self.uid,))
        status = self.service.status(self.uid)
        self.assertTrue(status['busy'])
        self.assertEqual(status['operation_state'], 'disabling')
        self.assertFalse(status['applied'])

    def test_temporary_first_enable_failure_keeps_choice_and_retries_full_handshake(self):
        async def scenario():
            original_read = self.service._read_profile
            calls = {'count': 0}
            async def intermittent_read(client):
                calls['count'] += 1
                if calls['count'] == 1:
                    raise TimeoutError('Telegram vaqtincha javob bermadi')
                return await original_read(client)
            self.service._read_profile = intermittent_read
            first = await self.service.configure(self.uid, enabled=True, bot_username='my_test_clock_bot')
            self.assertTrue(first['busy'])
            await asyncio.wait_for(self.service._tasks[self.uid], timeout=2)
            failed = self.service.status(self.uid)
            self.assertTrue(failed['enabled'])
            self.assertFalse(failed['busy'])
            self.assertFalse(failed['applied'])
            self.assertIn('Telegram vaqtincha javob bermadi', failed['last_error'])
            db.execute('UPDATE auto_clock_settings SET next_retry_at=0 WHERE telegram_id=?', (self.uid,))
            retry = await self.service.configure(self.uid, enabled=True, bot_username='my_test_clock_bot')
            self.assertTrue(retry['busy'])
            await asyncio.wait_for(self.service._tasks[self.uid], timeout=2)
            final = self.service.status(self.uid)
            self.assertTrue(final['enabled'])
            self.assertTrue(final['applied'])
            self.assertFalse(final['last_error'])
            self.assertIn(' | ', self.client.last_name)
        asyncio.run(scenario())

    def test_turning_off_after_failed_first_enable_cancels_without_fake_restore(self):
        async def scenario():
            async def fail_read(client):
                raise TimeoutError('tarmoq uzildi')
            self.service._read_profile = fail_read
            await self.service.configure(self.uid, enabled=True, bot_username='my_test_clock_bot')
            await asyncio.wait_for(self.service._tasks[self.uid], timeout=2)
            self.assertTrue(self.service.status(self.uid)['enabled'])
            result = await self.service.configure(self.uid, enabled=False)
            self.assertFalse(result['enabled'])
            self.assertFalse(result['pending_restore'])
            self.assertFalse(result['busy'])
            self.assertEqual(self.client.updates, [])
        asyncio.run(scenario())

    def test_scheduler_tracks_user_task_so_api_cannot_start_parallel_profile_write(self):
        async def scenario():
            await self.service.enable(self.uid, 'sans_bold', '24h', 'Asia/Tashkent', 'my_test_clock_bot')
            started = asyncio.Event()
            release = asyncio.Event()
            original_read = self.service._read_profile
            async def slow_read(client):
                started.set()
                await release.wait()
                return await original_read(client)
            self.service._read_profile = slow_read
            class StopAfterCycle(asyncio.Event):
                async def wait(self):
                    self.set()
                    return True
            stop_event = StopAfterCycle()
            scheduler_task = asyncio.create_task(self.service.scheduler(stop_event))
            await asyncio.wait_for(started.wait(), timeout=2)
            self.assertTrue(self.service._task_is_running(self.uid))
            with self.assertRaises(autoclock.AutoClockError):
                await self.service.configure(self.uid, enabled=False)
            release.set()
            await asyncio.wait_for(scheduler_task, timeout=3)
            self.assertFalse(self.service._task_is_running(self.uid))
        asyncio.run(scenario())

    def test_bot_username_resolution_does_not_block_the_initial_request(self):
        async def scenario():
            started = asyncio.Event()
            release = asyncio.Event()
            async def slow_username():
                started.set()
                await release.wait()
                return 'my_test_clock_bot'
            self.service.bot_username_provider = slow_username
            result = await asyncio.wait_for(self.service.configure(self.uid, enabled=True), timeout=0.2)
            self.assertTrue(result['busy'])
            await asyncio.wait_for(started.wait(), timeout=1)
            release.set()
            await asyncio.wait_for(self.service._tasks[self.uid], timeout=2)
            self.assertTrue(self.service.status(self.uid)['applied'])
        asyncio.run(scenario())


if __name__ == '__main__':
    unittest.main()
