from __future__ import annotations
import asyncio
import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

# Minimal Telethon symbols for offline tests. Runtime still uses the real Telethon
# dependency declared in requirements.txt.
if 'telethon' not in sys.modules:
    telethon = types.ModuleType('telethon')
    telethon.TelegramClient = type('TelegramClient', (), {})
    telethon.events = SimpleNamespace(NewMessage=lambda **kwargs: ('NewMessage', kwargs))
    sessions = types.ModuleType('telethon.sessions')
    sessions.StringSession = type('StringSession', (), {'__init__': lambda self, value='': None})
    errors = types.ModuleType('telethon.errors')
    for name in ('SessionPasswordNeededError','PhoneCodeExpiredError','PhoneCodeInvalidError','PasswordHashInvalidError'):
        setattr(errors, name, type(name, (Exception,), {}))
    sys.modules['telethon'] = telethon
    sys.modules['telethon.sessions'] = sessions
    sys.modules['telethon.errors'] = errors

from app import db
from app import dm


class FakeClient:
    def __init__(self): self.handlers=[]; self.sent=[]; self.connected=True
    def is_connected(self): return self.connected
    def add_event_handler(self, callback, event): self.handlers.append((callback,event))
    def remove_event_handler(self, callback): self.handlers=[x for x in self.handlers if x[0] is not callback]
    async def send_message(self, chat_id, text, reply_to=None):
        item=SimpleNamespace(id=9001, chat_id=chat_id, text=text, reply_to=reply_to)
        self.sent.append(item)
        return item

class FakePool:
    def __init__(self, client): self.client=client
    async def get(self, owner_id): return self.client


class UserbotDMTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old_path=db.DB_PATH
        db.DB_PATH=Path(self.tmp.name)/'userbot.sqlite3'
        db.init_db(); db.register_user(100,'owner','Owner')
        dm.ensure_settings(100)
        # Session bytes are placeholders; this test never decrypts or connects them.
        db.execute('''INSERT INTO accounts(telegram_id,tg_user_id,tg_username,phone_last4,session_cipher,session_nonce,
          dek_master_cipher,dek_master_nonce,dek_pin_cipher,dek_pin_nonce,pin_salt,connected_at)
          VALUES(100,900,'owneruser','1234',x'01',x'01',x'01',x'01',x'01',x'01',x'01',1)''')
        dm.start_trial(100)
        dm.personal_userbot_supervisor._attached.clear()
        dm.personal_userbot_supervisor._stop=asyncio.Event()
        self.client=FakeClient(); self.old_pool=dm.client_pool; dm.client_pool=FakePool(self.client)

    def tearDown(self):
        dm.client_pool=self.old_pool
        dm.personal_userbot_supervisor._attached.clear()
        db.DB_PATH=self.old_path; self.tmp.cleanup()

    def event(self, message_id=1, chat_id=500, sender_id=500, text='Salom', is_private=True, bot=False):
        return SimpleNamespace(message=SimpleNamespace(id=message_id), is_private=is_private,
          chat_id=chat_id, sender_id=sender_id, sender=SimpleNamespace(bot=bot), raw_text=text)

    def enable(self):
        dm.update_settings(100, {'personal_enabled':1})

    def test_personal_dm_uses_mtproto_transport_and_queues_matching_reply(self):
        self.enable()
        result=dm.enqueue_userbot_private_message(100,self.event())
        self.assertTrue(result['queued'])
        row=db.one('SELECT * FROM dm_outbox WHERE telegram_id=100')
        self.assertEqual(row['transport'],'mtproto')
        self.assertEqual(row['account_user_id'],900)
        self.assertEqual(row['chat_id'],500)
        self.assertEqual(row['text'],dm.DEFAULT_DM['personal_text'])
        self.assertEqual(row['status'],'queued')

    def test_duplicate_telethon_update_is_queued_only_once(self):
        self.enable(); ev=self.event()
        self.assertTrue(dm.enqueue_userbot_private_message(100,ev)['queued'])
        self.assertEqual(dm.enqueue_userbot_private_message(100,ev)['reason'],'duplicate')
        self.assertEqual(db.one('SELECT COUNT(*) n FROM dm_outbox')['n'],1)

    def test_keyword_rule_selects_real_userbot_reply(self):
        self.enable()
        rule=dm.create_reply_rule(100,{'title':'Narx','match_type':'contains','match_value':'narx','reply_text':'Narx 100 so‘m','priority':90,'is_enabled':True})
        result=dm.enqueue_userbot_private_message(100,self.event(text='Narxi qancha?'))
        row=db.one('SELECT text,rule_id FROM dm_outbox')
        self.assertTrue(result['queued']); self.assertEqual(row['text'],'Narx 100 so‘m'); self.assertEqual(row['rule_id'],rule['id'])

    def test_unmatched_message_with_custom_keyword_rule_queues_standard_reply(self):
        self.enable()
        dm.create_reply_rule(100, {'title':'Faqat narx','match_type':'contains','match_value':'narx',
                                   'reply_text':'Narx javobi','priority':90,'is_enabled':True})
        result = dm.enqueue_userbot_private_message(100, self.event(message_id=17, text='Salom, manzil qayerda?'))
        row = db.one('SELECT text,rule_id FROM dm_outbox WHERE source_message_id=17')
        self.assertTrue(result['queued'])
        self.assertEqual(result['reason'], 'queued')
        self.assertEqual(row['text'], dm.DEFAULT_DM['personal_text'])
        self.assertIsNone(row['rule_id'])

    def test_media_only_incoming_message_uses_standard_reply(self):
        self.enable()
        event = self.event(message_id=18, text='')
        result = dm.enqueue_userbot_private_message(100, event)
        self.assertTrue(result['queued'])
        row = db.one('SELECT text FROM dm_outbox WHERE source_message_id=18')
        self.assertEqual(row['text'], dm.DEFAULT_DM['personal_text'])

    def test_userbot_listener_attaches_to_connected_personal_client(self):
        self.enable()
        ok=asyncio.run(dm.personal_userbot_supervisor.sync(100))
        self.assertTrue(ok); self.assertTrue(dm.personal_userbot_supervisor.is_attached(100))
        self.assertEqual(len(self.client.handlers),2)

    def test_outbox_worker_sends_from_connected_userbot_account(self):
        self.enable(); self.assertTrue(dm.enqueue_userbot_private_message(100,self.event())['queued'])
        db.execute('UPDATE dm_outbox SET send_at=0')
        stop=asyncio.Event()
        async def send_and_stop(chat,text,reply_to=None):
            item=await FakeClient.send_message(self.client,chat,text,reply_to)
            stop.set(); return item
        self.client.send_message=send_and_stop
        asyncio.run(dm.outbox_worker(None,stop))
        row=db.one('SELECT status,sent_message_id FROM dm_outbox')
        self.assertEqual(row['status'],'sent'); self.assertEqual(row['sent_message_id'],9001)
        self.assertEqual(len(self.client.sent),1)

    def test_manual_message_pauses_only_that_private_chat(self):
        self.enable()
        dm._mark_manual_pause(100,900,500,30)
        result=dm.enqueue_userbot_private_message(100,self.event(message_id=2))
        self.assertEqual(result['reason'],'chat_paused')

    def test_personal_switch_requires_linked_account(self):
        db.execute('DELETE FROM accounts WHERE telegram_id=100')
        with self.assertRaisesRegex(ValueError,'ACCOUNT_REQUIRED'):
            dm.update_settings(100, {'personal_enabled':1})

    def test_new_schema_has_no_business_runtime_tables(self):
        names={x['name'] for x in db.all_rows("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn('dm_connections',names); self.assertNotIn('dm_link_codes',names); self.assertNotIn('dm_account_links',names)
        cols={x['name'] for x in db.all_rows('PRAGMA table_info(dm_outbox)')}
        self.assertTrue({'account_user_id','transport_ref','transport'}<=cols)

    def test_dashboard_exposes_userbot_listener_state_not_business(self):
        data=dm.dashboard(100)
        self.assertIn('mtproto_account',data); self.assertFalse(data['mtproto_account']['connected'] is False)
        self.assertNotIn('connections',data); self.assertNotIn('reply_ready_count',data)

    def test_group_and_bot_messages_are_not_queued_as_private_dm(self):
        self.enable()
        self.assertEqual(dm.enqueue_userbot_private_message(100,self.event(is_private=False))['reason'],'private_only')
        self.assertEqual(dm.enqueue_userbot_private_message(100,self.event(sender_id=900))['reason'],'outgoing_or_bot')
        self.assertEqual(dm.enqueue_userbot_private_message(100,self.event(message_id=3,bot=True))['reason'],'outgoing_or_bot')
        self.assertEqual(db.one('SELECT COUNT(*) n FROM dm_outbox')['n'],0)

    def test_first_only_ignores_followup_messages_in_same_conversation(self):
        self.enable()
        first = dm.enqueue_userbot_private_message(100, self.event(message_id=71, text='Salom'))
        second = dm.enqueue_userbot_private_message(100, self.event(message_id=72, text='Yana bir savol'))
        self.assertTrue(first['queued'])
        self.assertFalse(second['queued'])
        self.assertEqual(second['reason'], 'first_reply_already_handled')
        self.assertEqual(db.one('SELECT COUNT(*) n FROM dm_outbox')['n'], 1)

    def test_every_message_mode_replies_to_each_new_message(self):
        self.enable()
        dm.update_settings(100, {'personal_reply_mode':'every_message'})
        first = dm.enqueue_userbot_private_message(100, self.event(message_id=81, text='Salom'))
        second = dm.enqueue_userbot_private_message(100, self.event(message_id=82, text='Yana savol'))
        self.assertTrue(first['queued']); self.assertTrue(second['queued'])
        self.assertEqual(db.one('SELECT COUNT(*) n FROM dm_outbox')['n'], 2)

    def test_unlimited_per_chat_limit_allows_more_than_five_replies_but_keeps_global_quota(self):
        self.enable()
        saved=dm.update_settings(100, {'personal_reply_mode':'every_message', 'personal_daily_limit':0})
        self.assertEqual(int(saved['personal_daily_limit']),0)
        self.assertEqual(int(dm.dashboard(100)['settings']['personal_daily_limit']),0)
        for message_id in range(1, 8):
            result=dm.enqueue_userbot_private_message(100, self.event(message_id=message_id, text=f'Question {message_id}'))
            self.assertTrue(result['queued'], result)
        self.assertEqual(db.one('SELECT COUNT(*) n FROM dm_outbox')['n'], 7)
        # Trial total quota is still enforced even though the per-chat cap is infinite.
        for message_id in range(8, 102):
            dm.enqueue_userbot_private_message(100, self.event(message_id=message_id, text=f'Question {message_id}'))
        queued=db.one("SELECT COUNT(*) n FROM dm_outbox WHERE status IN ('queued','sending','sent','unknown')")['n']
        self.assertEqual(queued, 100)
        last=db.one("SELECT used FROM dm_quota_usage WHERE telegram_id=100 AND kind='private' ORDER BY day_start DESC LIMIT 1")
        self.assertEqual(int(last['used']), 100)
        blocked=dm.enqueue_userbot_private_message(100, self.event(message_id=102, text='Quota exceeded'))
        self.assertFalse(blocked['queued'])
        self.assertEqual(blocked['reason'], 'personal_plan_daily_quota')

    def test_first_only_rearms_after_24_hours_of_chat_silence(self):
        self.enable()
        self.assertTrue(dm.enqueue_userbot_private_message(100, self.event(message_id=91))['queued'])
        now = dm._now()
        db.execute("UPDATE dm_private_reply_guard SET status='sent',updated_at=? WHERE telegram_id=100", (now-86401,))
        db.execute("UPDATE dm_outbox SET status='sent',created_at=?,sent_at=? WHERE telegram_id=100", (now-86401, now-86401))
        result = dm.enqueue_userbot_private_message(100, self.event(message_id=92, text='Yana salom'))
        self.assertTrue(result['queued'])
        self.assertEqual(db.one('SELECT COUNT(*) n FROM dm_outbox')['n'], 2)

if __name__=='__main__': unittest.main()

class DMScheduleAndGreetingTests(unittest.TestCase):
    def setUp(self):
        UserbotDMTests.setUp(self)

    def tearDown(self):
        UserbotDMTests.tearDown(self)

    def event(self, *args, **kwargs):
        return UserbotDMTests.event(self, *args, **kwargs)

    def enable(self):
        return UserbotDMTests.enable(self)

    def local_ts(self, day, hour, minute=0):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        value = datetime.fromisoformat(f'{day}T{hour:02d}:{minute:02d}:00').replace(tzinfo=ZoneInfo('Asia/Tashkent'))
        return int(value.timestamp())

    def test_200_builtin_greeting_keywords_are_unique(self):
        from app.dm_greetings import GREETING_KEYWORDS
        self.assertEqual(len(GREETING_KEYWORDS), 200)
        self.assertEqual(len(set(GREETING_KEYWORDS)), 200)
        from app.dm_greetings import normalize_greeting_text
        self.assertEqual(len({normalize_greeting_text(x) for x in GREETING_KEYWORDS}), 200)

    def test_greetings_toggle_off_disables_builtin_match(self):
        from app.dm_greetings import match_builtin_greeting
        settings = dm.ensure_settings(100)
        self.assertIsNotNone(match_builtin_greeting('Assalomu alaykum'))
        self.assertEqual(settings['personal_greetings_enabled'], 0)
        self.assertEqual(dm.select_personal_reply(100, 'Assalomu alaykum', settings)[2], 'fallback_default')

    def test_greetings_toggle_on_uses_default_dedicated_greeting_reply(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_greetings_enabled': 1, 'personal_text': 'Salom, xush kelibsiz!'})
        body, rule_id, reason = dm.select_personal_reply(100, 'Assalomu alaykum', settings)
        self.assertEqual(body, dm.DEFAULT_DM['personal_greeting_reply'])
        self.assertIsNone(rule_id)
        self.assertTrue(reason.startswith('builtin_greeting:'))

    def test_greeting_keeps_its_dedicated_reply_when_schedule_is_enabled(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_greetings_enabled':1, 'personal_schedule_enabled':1,
                         'personal_schedule_mode':'weekdays', 'personal_work_start':'09:00',
                         'personal_work_end':'18:00', 'personal_work_reply':'ISH VAQTI',
                         'personal_off_reply':'DAM OLISH', 'personal_greeting_reply':'SALOM JAVOBI'})
        weekday = self.local_ts('2026-11-25', 11)
        weekend = self.local_ts('2026-11-28', 11)
        self.assertEqual(dm.select_personal_reply(100,'Assalomu alaykum',settings,weekday)[0], 'SALOM JAVOBI')
        self.assertEqual(dm.select_personal_reply(100,'Assalomu alaykum',settings,weekend)[0], 'SALOM JAVOBI')
        self.assertEqual(dm.select_personal_reply(100,'Oddiy savol',settings,weekday)[0], 'ISH VAQTI')
        self.assertEqual(dm.select_personal_reply(100,'Oddiy savol',settings,weekend)[0], 'DAM OLISH')

    def test_blank_greeting_template_falls_through_to_enabled_schedule(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_greetings_enabled':1, 'personal_greeting_reply':'',
                         'personal_schedule_enabled':1, 'personal_schedule_mode':'every_day',
                         'personal_work_start':'09:00', 'personal_work_end':'18:00',
                         'personal_work_reply':'ISH JAVOBI', 'personal_off_reply':'DAM JAVOBI'})
        now = self.local_ts('2026-11-25', 11)
        body, _, reason = dm.select_personal_reply(100, 'Assalomu alaykum', settings, now)
        self.assertEqual(body, 'ISH JAVOBI')
        self.assertEqual(reason, 'schedule_work')

    def test_blank_schedule_template_falls_through_to_standard_reply(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_greetings_enabled':0, 'personal_schedule_enabled':1,
                         'personal_schedule_mode':'every_day', 'personal_work_start':'09:00',
                         'personal_work_end':'18:00', 'personal_work_reply':'',
                         'personal_text':'ZAXIRA STANDART JAVOB'})
        now = self.local_ts('2026-11-25', 11)
        body, _, reason = dm.select_personal_reply(100, 'Oddiy savol', settings, now)
        self.assertEqual(body, 'ZAXIRA STANDART JAVOB')
        self.assertEqual(reason, 'fallback_schedule_template_empty')

    def test_greeting_uses_dedicated_reply_when_schedule_is_disabled(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_greetings_enabled':1,'personal_schedule_enabled':0,
                         'personal_greeting_reply':'MAXSUS SALOM JAVOBI','personal_text':'ODDIY STANDART'})
        body, _, reason = dm.select_personal_reply(100,'Assalomu alaykum',settings)
        self.assertEqual(body,'MAXSUS SALOM JAVOBI')
        self.assertTrue(reason.startswith('builtin_greeting:'))

    def test_greeting_disabled_does_not_override_schedule_reply(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_greetings_enabled':0,'personal_schedule_enabled':1,
                         'personal_schedule_mode':'every_day','personal_work_start':'00:00',
                         'personal_work_end':'23:59','personal_work_reply':'Jadval javobi',
                         'personal_off_reply':'Yopiq'})
        body, _, reason = dm.select_personal_reply(100, 'Assalomu alaykum', settings, self.local_ts('2026-11-25', 10))
        self.assertEqual(body, 'Jadval javobi')
        self.assertEqual(reason, 'schedule_work')

    def test_workday_schedule_selects_work_reply(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'weekdays',
                         'personal_work_start': '09:00', 'personal_work_end': '18:00',
                         'personal_work_reply': 'Ish vaqtida', 'personal_off_reply': 'Ish vaqtidan tashqari'})
        now = self.local_ts('2026-11-23', 10)
        self.assertEqual(dm.select_personal_reply(100, 'Savolim bor', settings, now)[0], 'Ish vaqtida')

    def test_workday_schedule_selects_off_reply_on_saturday(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'weekdays',
                         'personal_work_start': '09:00', 'personal_work_end': '18:00',
                         'personal_work_reply': 'Ish vaqtida', 'personal_off_reply': 'Dam olish kuni'})
        now = self.local_ts('2026-11-28', 10)
        self.assertEqual(dm.select_personal_reply(100, 'Savolim bor', settings, now)[0], 'Dam olish kuni')

    def test_every_day_schedule_includes_sunday(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'every_day',
                         'personal_work_start': '09:00', 'personal_work_end': '18:00',
                         'personal_work_reply': 'Ish', 'personal_off_reply': 'Dam'})
        now = self.local_ts('2026-11-29', 12)
        self.assertEqual(dm.select_personal_reply(100, 'Savolim', settings, now)[0], 'Ish')

    def test_weekend_schedule_includes_saturday_and_sunday(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'weekends',
                         'personal_work_start': '09:00', 'personal_work_end': '18:00',
                         'personal_work_reply': 'Dam olish ish javobi', 'personal_off_reply': 'Yopiq'})
        self.assertEqual(dm.select_personal_reply(100, 'Savol', settings, self.local_ts('2026-11-28', 10))[0], 'Dam olish ish javobi')
        self.assertEqual(dm.select_personal_reply(100, 'Savol', settings, self.local_ts('2026-11-23', 10))[0], 'Yopiq')

    def test_schedule_before_opening_selects_off_reply(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'every_day',
                         'personal_work_start': '09:00', 'personal_work_end': '18:00',
                         'personal_work_reply': 'Ish', 'personal_off_reply': 'Hali ochilmadik'})
        self.assertEqual(dm.select_personal_reply(100, 'Salom', settings, self.local_ts('2026-11-25', 8))[0], 'Hali ochilmadik')

    def test_schedule_after_closing_selects_off_reply(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'every_day',
                         'personal_work_start': '09:00', 'personal_work_end': '18:00',
                         'personal_work_reply': 'Ish', 'personal_off_reply': 'Yopildik'})
        self.assertEqual(dm.select_personal_reply(100, 'Salom', settings, self.local_ts('2026-11-25', 18))[0], 'Yopildik')

    def test_overnight_work_shift_is_supported(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'every_day',
                         'personal_work_start': '22:00', 'personal_work_end': '06:00',
                         'personal_work_reply': 'Tungi smena', 'personal_off_reply': 'Dam'})
        self.assertEqual(dm.select_personal_reply(100, 'Savol', settings, self.local_ts('2026-11-25', 2))[0], 'Tungi smena')

    def test_timezone_is_used_for_schedule(self):
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'every_day',
                         'personal_timezone': 'UTC', 'personal_work_start': '09:00', 'personal_work_end': '18:00',
                         'personal_work_reply': 'UTC ish', 'personal_off_reply': 'UTC dam'})
        # 10:00 in Tashkent is 05:00 UTC.
        self.assertEqual(dm.select_personal_reply(100, 'Savol', settings, self.local_ts('2026-11-25', 10))[0], 'UTC dam')

    def test_legacy_all_rule_cannot_override_standard_fallback(self):
        self.enable()
        now = dm._now()
        db.execute("""INSERT INTO dm_reply_rules(telegram_id,title,match_type,match_value,reply_text,priority,is_enabled,created_at,updated_at)
                    VALUES(100,'Eski umumiy','all','*','ESKI ALL JAVOBI',100,1,?,?)""", (now,now))
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled':0,'personal_greetings_enabled':0,'personal_text':'YAGONA STANDART'})
        body, _, reason = dm.select_personal_reply(100,'ixtiyoriy matn',settings)
        self.assertEqual(body,'YAGONA STANDART')
        self.assertEqual(reason,'fallback_default')
        self.assertEqual(dm.list_reply_rules(100), [])
        self.assertEqual(dm.select_reply_rule(100,'ixtiyoriy matn','STANDART')[0], 'STANDART')

    def test_duplicate_all_rule_is_rejected_and_standard_fallback_is_canonical(self):
        self.enable()
        with self.assertRaisesRegex(ValueError, 'Umumiy javob'):
            dm.create_reply_rule(100, {'title':'Catch all','match_type':'all','match_value':'',
                                       'reply_text':'Barcha qoida javobi','priority':100,'is_enabled':True})
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled':0, 'personal_text':'YAGONA STANDART'})
        body, _, reason = dm.select_personal_reply(100, 'Oddiy savol', settings)
        self.assertEqual(body, 'YAGONA STANDART')
        self.assertEqual(reason, 'fallback_default')

    def test_schedule_reply_is_used_in_real_userbot_outbox(self):
        self.enable()
        dm.update_settings(100, {'personal_schedule_enabled':True,'personal_schedule_mode':'every_day',
            'personal_work_start':'09:00','personal_work_end':'18:00','personal_timezone':'Asia/Tashkent',
            'personal_work_reply':'Ish paytidagi javob','personal_off_reply':'Ishdan tashqari javob'})
        result = dm.enqueue_userbot_private_message(100, self.event(text='Oddiy savol'))
        self.assertTrue(result['queued'])
        row = db.one('SELECT text FROM dm_outbox WHERE telegram_id=100')
        # The test runtime wall-clock may be in or out of work hours; both configured responses are valid.
        self.assertIn(row['text'], {'Ish paytidagi javob','Ishdan tashqari javob'})

    def test_greeting_setting_toggle_is_applied_to_actual_queue(self):
        self.enable()
        dm.update_settings(100, {'personal_greetings_enabled':True,'personal_greeting_reply':'Salom, xush kelibsiz!'})
        result = dm.enqueue_userbot_private_message(100, self.event(text='Assalomu alaykum'))
        self.assertTrue(result['queued'])
        row = db.one('SELECT text FROM dm_outbox WHERE telegram_id=100')
        self.assertEqual(row['text'], 'Salom, xush kelibsiz!')

    def test_custom_keyword_rule_has_precedence_over_schedule(self):
        self.enable()
        dm.create_reply_rule(100, {'title':'Narx','match_type':'contains','match_value':'narx',
                                   'reply_text':'Narx bo‘yicha maxsus','priority':90,'is_enabled':True})
        settings = dm.ensure_settings(100)
        settings.update({'personal_schedule_enabled': 1, 'personal_schedule_mode': 'every_day',
                         'personal_work_start': '00:00', 'personal_work_end': '23:59',
                         'personal_work_reply': 'Ish javobi', 'personal_off_reply': 'Dam javobi'})
        body, rule_id, reason = dm.select_personal_reply(100, 'Narx qancha?', settings, self.local_ts('2026-11-25', 10))
        self.assertEqual(body, 'Narx bo‘yicha maxsus')
        self.assertIsNotNone(rule_id)
        self.assertTrue(reason.startswith('custom_rule:'))

    def test_unmatched_custom_keyword_uses_fallback(self):
        self.enable()
        dm.create_reply_rule(100, {'title':'Narx','match_type':'contains','match_value':'narx',
                                   'reply_text':'Narx javobi','priority':90,'is_enabled':True})
        settings = dm.ensure_settings(100)
        body, rule_id, reason = dm.select_personal_reply(100, 'Boshqa savolim bor', settings)
        self.assertEqual(body, settings['personal_text'])
        self.assertIsNone(rule_id)
        self.assertEqual(reason, 'fallback_default')

    def test_schedule_setting_validation_rejects_invalid_timezone(self):
        with self.assertRaisesRegex(ValueError, 'Vaqt mintaqasi noto‘g‘ri'):
            dm.update_settings(100, {'personal_timezone':'Mars/Olympus'})

    def test_schedule_setting_validation_rejects_invalid_time(self):
        with self.assertRaisesRegex(ValueError, 'HH:MM'):
            dm.update_settings(100, {'personal_work_start':'25:00'})

    def test_schedule_mode_validation(self):
        with self.assertRaisesRegex(ValueError, 'Jadval turi'):
            dm.update_settings(100, {'personal_schedule_mode':'friday'})

    def test_schedule_and_greeting_settings_persist(self):
        saved = dm.update_settings(100, {'personal_schedule_enabled':True, 'personal_schedule_mode':'weekends',
            'personal_work_start':'10:30','personal_work_end':'16:45','personal_timezone':'Asia/Tashkent',
            'personal_work_reply':'Ochiqmiz','personal_off_reply':'Yopiqmiz','personal_greetings_enabled':True})
        self.assertEqual(saved['personal_schedule_mode'],'weekends')
        self.assertEqual(saved['personal_work_start'],'10:30')
        self.assertEqual(saved['personal_work_end'],'16:45')
        self.assertEqual(saved['personal_greetings_enabled'],1)

