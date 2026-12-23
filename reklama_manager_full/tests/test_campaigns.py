from __future__ import annotations
import asyncio
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
from pathlib import Path
from types import SimpleNamespace, ModuleType

from app import db
from app import campaigns


class SubscriberCampaignTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_path = db.DB_PATH
        db.DB_PATH = str(Path(self.tmp.name) / 'campaigns.sqlite3')
        db.init_db()
        db.register_user(7001, 'owner', 'Owner')
        self.now = 1_900_000_000
        self.campaign_id = campaigns.create_campaign_record(
            telegram_id=7001, name='Campaign A', chat_id=-100777,
            chat_title='Example group', chat_username='example_group', chat_type='supergroup',
            invite_link='https://t.me/+approved_link_A', baseline_member_count=42,
            target_count=1, retention_days=3, active_post_enabled=False,
            active_post_text=None, active_interval_hours=24, now=self.now,
        )
        # Existing invite attribution is retained only for legacy records.
        db.execute("INSERT INTO subscriber_campaign_invites(invite_link,campaign_id,created_at) VALUES(?,?,?)",
                   ('https://t.me/+approved_link_A', self.campaign_id, self.now))

    def tearDown(self):
        db.DB_PATH = self.old_path
        self.tmp.cleanup()

    @staticmethod
    def event(old_status, new_status, invite_link='https://t.me/+approved_link_A', user_id=9001):
        user = SimpleNamespace(id=user_id, username='member', first_name='Member', is_bot=False)
        old = SimpleNamespace(status=old_status, user=user, is_member=old_status == 'restricted')
        new = SimpleNamespace(status=new_status, user=user, is_member=new_status == 'restricted')
        invite = SimpleNamespace(invite_link=invite_link) if invite_link else None
        return SimpleNamespace(chat=SimpleNamespace(id=-100777), old_chat_member=old,
                               new_chat_member=new, invite_link=invite)

    def test_public_target_parser_accepts_public_links_and_rejects_private_invites(self):
        self.assertEqual(campaigns.parse_public_telegram_target('@example_group'), '@example_group')
        self.assertEqual(campaigns.parse_public_telegram_target('https://t.me/example_group'), '@example_group')
        self.assertEqual(campaigns.parse_public_telegram_target('t.me/s/example_group/15'), '@example_group')
        for bad in ('https://t.me/+privateHash', 'https://t.me/joinchat/privateHash',
                    'https://t.me/c/12345', 'https://example.com/group', 'https://t.me/ab'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    campaigns.parse_public_telegram_target(bad)

    def test_campaign_settings_validation_and_no_charge(self):
        valid = campaigns.validate_campaign_options(180, True, 'Group announcement', 1)
        self.assertEqual(valid['active_interval_hours'], 1)
        self.assertEqual(valid['active_post_text'], 'Group announcement')
        for kwargs in ((2, False, None, 24), (3, True, '   ', 24), (3, True, 'hi', 0)):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    campaigns.validate_campaign_options(*kwargs)
        self.assertEqual(db.one('SELECT COUNT(*) AS n FROM transactions WHERE telegram_id=7001')['n'], 0)

    def test_active_post_scheduler_sends_only_admin_authored_group_content(self):
        due_now = int(time.time()) - 1
        db.execute("UPDATE subscriber_campaigns SET active_post_enabled=1,active_post_text=?,next_post_at=?,status='active' WHERE id=?",
                   ('The admin-approved update', due_now, self.campaign_id))
        stop = asyncio.Event()
        class FakeBot:
            def __init__(self): self.sent = []
            async def send_message(self, chat_id, text):
                self.sent.append((chat_id, text))
                stop.set()
        fake = FakeBot()
        asyncio.run(campaigns.scheduler(fake, stop))
        self.assertEqual(fake.sent, [(-100777, 'The admin-approved update')])
        row = db.one('SELECT last_post_at,next_post_at FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertGreater(row['last_post_at'], 0)
        self.assertGreater(row['next_post_at'], row['last_post_at'])

    def test_real_organic_join_after_order_start_is_counted_once(self):
        notices = campaigns.record_membership_update(self.event('left', 'member', None), self.now + 5)
        self.assertEqual([n['kind'] for n in notices], ['join', 'target'])
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)
        replay = campaigns.record_membership_update(self.event('left', 'member', None), self.now + 6)
        self.assertEqual(replay, [])
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)

    def test_exact_campaign_invite_join_starts_retention_at_target(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        notices = campaigns.record_membership_update(self.event('left', 'member'), self.now + 10)
        row = db.one('SELECT * FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(row['active_count'], 1)
        self.assertEqual(row['status'], 'retaining')
        self.assertEqual(row['retention_started_at'], self.now + 10)
        self.assertEqual([n['kind'] for n in notices], ['join', 'target'])


    def test_start_gate_join_creates_owner_notification_and_target_notice(self):
        campaigns.set_start_gate_campaign(self.campaign_id)
        campaigns.mark_gate_prompted(self.campaign_id, 9123, self.now + 1)
        joined = campaigns.record_start_gate_join(self.campaign_id, 9123, self.now + 2)
        self.assertEqual(joined['active_count'], 1)
        items = db.list_notifications(7001, limit=10)
        titles = {x['title'] for x in items}
        self.assertIn('Yangi ishtirokchi tasdiqlandi', titles)
        self.assertIn('Kampaniya maqsadiga yetdi', titles)

    def test_zero_retention_campaign_stops_recruiting_permanently_after_target(self):
        # A completed order is terminal: later joins must never change its ledger.
        db.execute('UPDATE subscriber_campaigns SET retention_days=0 WHERE id=?', (self.campaign_id,))
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9001), self.now + 10)
        row = db.one('SELECT status,active_count FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['active_count'], 1)
        second = self.event('left', 'member', user_id=9002)
        campaigns.record_membership_update(second, self.now + 20)
        row = db.one('SELECT status,active_count FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['active_count'], 1)

    def test_voluntary_leave_vacates_slot_and_does_not_auto_rejoin(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member'), self.now + 10)
        notices = campaigns.record_membership_update(self.event('member', 'left'), self.now + 20)
        row = db.one('SELECT * FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        member = db.one('SELECT * FROM subscriber_campaign_members WHERE campaign_id=?', (self.campaign_id,))
        self.assertEqual(row['active_count'], 0)
        self.assertEqual(row['status'], 'retaining')
        self.assertEqual(row['retention_started_at'], self.now + 10)
        self.assertEqual(row['shortage_since'], self.now + 20)
        self.assertEqual(member['is_active'], 0)
        self.assertEqual(notices[0]['kind'], 'leave')

    def test_reconsented_rejoin_is_counted_as_a_new_join_event(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member'), self.now + 10)
        campaigns.record_membership_update(self.event('member', 'left'), self.now + 20)
        campaigns.record_membership_update(self.event('left', 'member'), self.now + 30)
        member = db.one('SELECT * FROM subscriber_campaign_members WHERE campaign_id=?', (self.campaign_id,))
        self.assertEqual(member['is_active'], 1)
        self.assertEqual(member['join_events'], 2)
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)
        campaign = db.one('SELECT retention_started_at,status FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(campaign['retention_started_at'], self.now + 10)
        self.assertEqual(campaign['status'], 'retaining')

    def test_reconciled_old_member_cannot_overfill_after_replacement_filled_vacancy(self):
        # Original member fills the target, leaves, and a replacement fills the
        # vacancy. A delayed getChatMember reconciliation for the original user
        # must not push the active count above target_count.
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9001), self.now + 10)
        campaigns.record_membership_update(self.event('member', 'left', user_id=9001), self.now + 20)
        campaigns.mark_gate_prompted(self.campaign_id, 9002, self.now + 21)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9002), self.now + 30)
        notices = campaigns.mark_member_reconciled(self.campaign_id, 9001, True, self.now + 40)
        self.assertEqual(notices, [])
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)
        old = db.one('SELECT is_active FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=9001', (self.campaign_id,))
        self.assertEqual(old['is_active'], 1)
        old_full = db.one('SELECT counts_toward_target,join_events FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=9001', (self.campaign_id,))
        self.assertEqual(old_full['counts_toward_target'], 0)
        self.assertEqual(old_full['join_events'], 1)
        campaign = db.one('SELECT retention_started_at,status FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(campaign['retention_started_at'], self.now + 10)
        self.assertEqual(campaign['status'], 'retaining')

    def test_expired_retention_contract_frees_global_slot_immediately(self):
        db.execute("UPDATE subscriber_campaigns SET status='retaining',retention_started_at=?,retention_days=3 WHERE id=?",
                   (self.now - 3*86400, self.campaign_id))
        self.assertEqual(campaigns.active_campaign_count(self.now), 0)
        row = db.one('SELECT status,retention_completed_at FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(row['status'], 'completed')
        self.assertGreater(row['retention_completed_at'], 0)

    def test_proactive_campaign_recruitment_prompts_only_free_users_and_honors_cooldown(self):
        db.register_user(9020, 'candidate20', 'Candidate 20')
        class FakeBot:
            def __init__(self): self.sent=[]
            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status='left', is_member=False)
            async def send_message(self, chat_id, text, **kwargs):
                self.sent.append((int(chat_id), str(text), kwargs))
        fake=FakeBot()
        sent=asyncio.run(campaigns._prompt_waiting_users(fake, self.now+10, limit=5))
        self.assertEqual(sent, 1)
        self.assertEqual(len(fake.sent), 1)
        self.assertIn('majburiy', fake.sent[0][1])
        self.assertTrue(campaigns.has_pending_gate(self.campaign_id, 9020))
        again=asyncio.run(campaigns._prompt_waiting_users(fake, self.now+3600, limit=5))
        self.assertEqual(again, 0)
        self.assertEqual(len(fake.sent), 1)

    def test_old_gate_prompt_message_is_closed_as_soon_as_target_is_full(self):
        db.register_user(9030, 'prompt30', 'Prompt 30')

        class FakeBot:
            def __init__(self):
                self.sent=[]
                self.edited=[]
                self.next_message_id=700
            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status='left', is_member=False)
            async def send_message(self, chat_id, text, **kwargs):
                self.next_message_id += 1
                msg=SimpleNamespace(message_id=self.next_message_id)
                self.sent.append((int(chat_id), str(text), msg.message_id))
                return msg
            async def edit_message_text(self, chat_id, message_id, text, **kwargs):
                self.edited.append((int(chat_id), int(message_id), str(text)))
                return True
            async def edit_message_reply_markup(self, **kwargs):
                self.edited.append((int(kwargs['chat_id']), int(kwargs['message_id']), 'markup removed'))
                return True

        fake=FakeBot()
        sent=asyncio.run(campaigns._prompt_waiting_users(fake, self.now+1, limit=5))
        self.assertEqual(sent, 1)
        history=db.one('SELECT * FROM subscriber_gate_prompt_history WHERE campaign_id=? AND telegram_user_id=?',
                       (self.campaign_id,9030))
        self.assertIsNotNone(history)
        self.assertEqual(history['status'], 'active')

        # The same persistence helper is used by /start and middleware prompts.
        self.assertTrue(campaigns.record_gate_prompt_message(self.campaign_id, 9031, 999, self.now+1))
        interactive=db.one('SELECT status,message_id FROM subscriber_gate_prompt_history WHERE campaign_id=? AND telegram_user_id=?',
                           (self.campaign_id,9031))
        self.assertEqual((interactive['status'], interactive['message_id']), ('active',999))

        notices=campaigns.record_membership_update(self.event('left','member',user_id=9001),self.now+2)
        asyncio.run(campaigns._deliver_member_notices(fake, notices))
        closed=db.one('SELECT status,closed_at FROM subscriber_gate_prompt_history WHERE id=?',(history['id'],))
        self.assertEqual(closed['status'],'closed')
        self.assertGreater(closed['closed_at'],0)
        self.assertTrue(any(mid==history['message_id'] and 'yakunlandi' in text.lower()
                            for _uid,mid,text in fake.edited))
        sent_after=asyncio.run(campaigns._prompt_waiting_users(fake,self.now+3,limit=5))
        self.assertEqual(sent_after,0)

    def test_prompt_created_during_last_slot_race_is_closed_before_scheduler_returns(self):
        db.register_user(9031, 'prompt31', 'Prompt 31')
        test_now = self.now

        class FakeBot:
            def __init__(self): self.sent=[]; self.edited=[]; self.did_fill=False
            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status='left',is_member=False)
            async def send_message(self, chat_id, text, **kwargs):
                if int(chat_id)==9031 and not self.did_fill:
                    self.did_fill=True
                    campaigns.record_membership_update(
                        SubscriberCampaignTests.event('left','member',user_id=9002), test_now+2)
                msg=SimpleNamespace(message_id=812)
                self.sent.append((int(chat_id),str(text),812))
                return msg
            async def edit_message_text(self, chat_id, message_id, text, **kwargs):
                self.edited.append((int(chat_id),int(message_id),str(text)))
                return True
            async def edit_message_reply_markup(self, **kwargs): return True

        fake=FakeBot()
        sent=asyncio.run(campaigns._prompt_waiting_users(fake,self.now+1,limit=5))
        self.assertEqual(sent,1)
        history=db.one('SELECT status FROM subscriber_gate_prompt_history WHERE campaign_id=? AND telegram_user_id=?',
                       (self.campaign_id,9031))
        self.assertEqual(history['status'],'closed')
        self.assertTrue(fake.edited)
        self.assertEqual(campaigns._active_count(self.campaign_id),1)

    def test_proactive_recruitment_does_not_prompt_premium_but_allows_fourth_membership(self):
        db.register_user(9021, 'premium21', 'Premium 21')
        db.execute('UPDATE users SET premium_until=? WHERE telegram_id=?', (self.now+86400, 9021))
        db.register_user(9022, 'member22', 'Member 22')
        for n in range(3):
            cid=campaigns.create_campaign_record(telegram_id=7001,name=f'Member {n}',chat_id=-100920-n,
                chat_title=f'Member {n}',chat_username=f'member_group_{n}',chat_type='supergroup',invite_link='',
                baseline_member_count=0,target_count=100,retention_days=90,active_post_enabled=False,
                active_post_text=None,active_interval_hours=24,now=self.now)
            db.execute('INSERT INTO subscriber_campaign_members(campaign_id,telegram_user_id,first_joined_at,last_joined_at,is_active,join_events,updated_at,last_checked_at,counts_toward_target) VALUES(?,?,?,?,1,1,?,?,1)',
                       (cid,9022,self.now,self.now,self.now,self.now))
        class FakeBot:
            def __init__(self): self.checked=[]; self.sent=[]
            async def get_chat_member(self, chat_id, user_id):
                self.checked.append(int(user_id)); return SimpleNamespace(status='left',is_member=False)
            async def send_message(self, chat_id, text, **kwargs): self.sent.append(int(chat_id))
        fake=FakeBot()
        asyncio.run(campaigns._prompt_waiting_users(fake,self.now+20,limit=5))
        self.assertNotIn(9021,fake.checked)
        self.assertIn(9022,fake.checked)
        self.assertEqual(fake.sent,[9022])

    def test_proactive_recruitment_records_existing_member_without_counting_them(self):
        db.register_user(9023, 'already23', 'Already 23')
        class FakeBot:
            def __init__(self): self.sent=[]
            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status='member',is_member=True)
            async def send_message(self, chat_id, text, **kwargs): self.sent.append(chat_id)
        fake=FakeBot()
        asyncio.run(campaigns._prompt_waiting_users(fake,self.now+30,limit=5))
        row=db.one('SELECT is_active,counts_toward_target FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',(self.campaign_id,9023))
        self.assertEqual((int(row['is_active']),int(row['counts_toward_target'])),(1,0))
        self.assertEqual(campaigns._active_count(self.campaign_id),0)
        self.assertEqual(fake.sent,[])

    def test_prior_subscriber_can_join_a_new_order_after_previous_target_filled(self):
        db.register_user(9001, 'subscriber1', 'Subscriber 1')
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9001), self.now + 10)
        old = db.one('SELECT status,retention_started_at FROM subscriber_campaigns WHERE id=?',(self.campaign_id,))
        self.assertEqual(old['status'],'retaining')
        self.assertGreater(int(old['retention_started_at']),0)
        db.register_user(7002, 'owner2', 'Owner 2')
        new_id = campaigns.create_campaign_record(
            telegram_id=7002,name='Next order',chat_id=-100929,chat_title='Next Group',
            chat_username='next_group_929',chat_type='supergroup',invite_link='',
            baseline_member_count=0,target_count=2,retention_days=0,active_post_enabled=False,
            active_post_text=None,active_interval_hours=24,now=self.now+11)
        selected = campaigns.get_campaign_for_user(9001,self.now+12)
        self.assertEqual(int(selected['id']),self.campaign_id)  # already-active members pass their existing campaign gate

    def test_gate_prompt_has_no_72_hour_expiry_and_is_single_flight(self):
        self.assertTrue(campaigns.mark_gate_prompted(self.campaign_id, 9024, self.now))
        self.assertFalse(campaigns.mark_gate_prompted(self.campaign_id, 9024, self.now+86400))
        self.assertTrue(campaigns.has_pending_gate(self.campaign_id, 9024, self.now+30*86400))

    def test_owner_leave_notice_is_sent_even_if_member_dm_is_blocked(self):
        class FakeBot:
            def __init__(self): self.sent=[]
            async def send_message(self, chat_id, text, **kwargs):
                if int(chat_id)==9001:
                    raise RuntimeError('blocked by user')
                self.sent.append((int(chat_id), str(text)))
        fake=FakeBot()
        notice={'kind':'leave','campaign_id':self.campaign_id,'member_user_id':9001,'telegram_id':7001,
                'counted_leave':True,'active_count':0,'target_count':1,'group_link':None,'retention_remaining_seconds':1000}
        asyncio.run(campaigns._deliver_member_notices(fake,[notice]))
        self.assertEqual(len(fake.sent),1)
        self.assertEqual(fake.sent[0][0],7001)
        self.assertIn('qayta to‘ldiriladi',fake.sent[0][1].lower())

    def test_member_names_are_not_stored_for_aggregate_statistics(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member'), self.now + 10)
        member = db.one('SELECT username,first_name,telegram_user_id FROM subscriber_campaign_members WHERE campaign_id=?', (self.campaign_id,))
        self.assertIsNone(member['username'])
        self.assertIsNone(member['first_name'])
        self.assertEqual(member['telegram_user_id'], 9001)

    def test_actual_join_counts_even_when_invite_link_is_not_ours(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        event = self.event('left', 'member', 'https://t.me/+someone_else')
        campaigns.record_membership_update(event, self.now + 10)
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)

    def test_active_post_claim_is_leased_to_prevent_duplicate_send(self):
        db.execute('UPDATE subscriber_campaigns SET active_post_enabled=1,active_post_text=?,next_post_at=?,status=\'active\' WHERE id=?',
                   ('Useful update', self.now, self.campaign_id))
        claimed = campaigns.claim_due_posts(self.now)
        second = campaigns.claim_due_posts(self.now)
        self.assertEqual(len(claimed), 1)
        self.assertEqual(second, [])
        campaigns.mark_post_success(self.campaign_id, self.now + 1)
        row = db.one('SELECT * FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(row['last_post_at'], self.now + 1)
        self.assertEqual(row['next_post_at'], self.now + 1 + 24 * 3600)

    def test_retention_expires_on_fixed_deadline_even_if_replacement_is_missing(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member'), self.now + 10)
        campaigns.record_membership_update(self.event('member', 'left'), self.now + 20)
        before = db.one('SELECT retention_started_at FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))['retention_started_at']
        result = campaigns.refresh_campaign_state(self.campaign_id, self.now + 3 * 86400 + 11)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['retention_started_at'], before)
        self.assertEqual(result['active_count'], 0)
        self.assertGreater(result['retention_completed_at'], 0)
        late = campaigns.record_membership_update(self.event('left', 'member', user_id=9002), self.now + 3 * 86400 + 12)
        self.assertEqual(late, [])
        self.assertEqual(campaigns._active_count(self.campaign_id), 0)


    def test_legacy_global_gate_setting_is_only_for_backwards_compatibility(self):
        self.assertEqual(campaigns.get_start_gate_campaign()['id'], self.campaign_id)
        self.assertEqual(db.setting(campaigns.START_GATE_SETTING), self.campaign_id)
        # Actual user selection is individual and does not depend on that setting.
        db.register_user(9008, 'member8', 'Member 8')
        self.assertEqual(campaigns.get_campaign_for_user(9008, self.now + 5)['id'], self.campaign_id)

    def test_gate_does_not_count_existing_member_without_prompt(self):
        result = campaigns.record_start_gate_join(self.campaign_id, 9901, self.now + 1)
        self.assertIsNone(result)
        self.assertEqual(campaigns._active_count(self.campaign_id), 0)

    def test_gate_counts_only_after_prompt_and_membership_verification(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9902, self.now)
        self.assertTrue(campaigns.has_pending_gate(self.campaign_id, 9902))
        result = campaigns.record_start_gate_join(self.campaign_id, 9902, self.now + 5)
        self.assertIsNotNone(result)
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)
        self.assertFalse(campaigns.has_pending_gate(self.campaign_id, 9902))


    def test_membership_statuses_are_classified_correctly_for_start_gate(self):
        for status in ('member', 'administrator', 'creator'):
            self.assertTrue(campaigns.member_is_present(SimpleNamespace(status=status)))
        self.assertFalse(campaigns.member_is_present(SimpleNamespace(status='left')))
        self.assertFalse(campaigns.member_is_present(SimpleNamespace(status='kicked')))
        self.assertTrue(campaigns.member_is_present(SimpleNamespace(status='restricted', is_member=True)))
        self.assertFalse(campaigns.member_is_present(SimpleNamespace(status='restricted', is_member=False)))

    def test_start_gate_only_selects_one_active_or_retaining_campaign(self):
        campaigns.set_start_gate_campaign(self.campaign_id)
        selected = campaigns.get_start_gate_campaign()
        self.assertEqual(int(selected['id']), self.campaign_id)
        db.execute("UPDATE subscriber_campaigns SET status='paused' WHERE id=?", (self.campaign_id,))
        self.assertIsNone(campaigns.get_start_gate_campaign())

    def test_explicitly_disabled_gate_does_not_adopt_old_campaign(self):
        campaigns.set_start_gate_campaign(None)
        self.assertIsNone(campaigns.get_start_gate_campaign())

    def test_user_is_never_prompted_for_more_than_three_simultaneous_campaigns(self):
        db.register_user(9010, 'free10', 'Free 10')
        member_campaign_ids=[]
        for n in range(3):
            cid = campaigns.create_campaign_record(
                telegram_id=7001, name=f'Other {n}', chat_id=-100880-n,
                chat_title=f'Other {n}', chat_username=f'other_group_{n}', chat_type='supergroup',
                invite_link='', baseline_member_count=0, target_count=100, retention_days=90,
                active_post_enabled=False, active_post_text=None, active_interval_hours=24, now=self.now)
            member_campaign_ids.append(cid)
            db.execute("INSERT INTO subscriber_campaign_members(campaign_id,telegram_user_id,first_joined_at,last_joined_at,is_active,join_events,updated_at,last_checked_at) VALUES(?,?,?, ?,1,1,?,?)",
                       (cid, 9010, self.now, self.now, self.now, self.now))
        # Three existing memberships remain valid for the mandatory gate, but
        # the user cannot be assigned a fourth campaign.
        self.assertEqual(campaigns.user_membership_count(9010), 3)
        selected=campaigns.get_campaign_for_user(9010, self.now + 10)
        self.assertIn(int(selected['id']), member_campaign_ids)

    def test_premium_user_is_never_prompted_for_a_campaign(self):
        db.register_user(9011, 'pro11', 'Premium 11')
        db.execute("UPDATE users SET premium_until=?,plan='premium' WHERE telegram_id=?", (self.now + 30*86400, 9011))
        self.assertIsNone(campaigns.get_campaign_for_user(9011, self.now + 10))

    def test_leaver_is_not_exempt_and_must_join_a_current_mandatory_group(self):
        db.register_user(9012, 'left12', 'Left 12')
        campaigns.mark_gate_prompted(self.campaign_id, 9012, self.now + 1)
        join = self.event('left', 'member', user_id=9012)
        campaigns.record_membership_update(join, self.now + 10)
        leave = self.event('member', 'left', user_id=9012)
        notices = campaigns.record_membership_update(leave, self.now + 20)
        self.assertEqual(notices[0]['kind'], 'leave')
        state = db.one('SELECT gate_exempt FROM subscriber_gate_user_state WHERE telegram_user_id=?', (9012,))
        self.assertEqual(int(state['gate_exempt']), 0)
        selected = campaigns.get_campaign_for_user(9012, self.now + 30)
        self.assertIsNotNone(selected)  # the fixed retention window exposes the vacant slot again.
        self.assertEqual(int(selected['id']), self.campaign_id)

    def _connect_account(self, uid: int):
        db.execute(
            'INSERT OR REPLACE INTO accounts(telegram_id,tg_user_id,tg_username,phone_last4,session_cipher,session_nonce,dek_master_cipher,dek_master_nonce,dek_pin_cipher,dek_pin_nonce,pin_salt,connected_at) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (uid, uid, f'user{uid}', '1234', b'x', b'n', b'x', b'n', b'x', b'n', b's', self.now),
        )

    def test_retention_rejoin_is_immediate_despite_new_join_cooldown_but_respects_error_retry(self):
        uid = 9017
        db.register_user(uid, 'rejoin17', 'Rejoin 17')
        self._connect_account(uid)
        campaigns.mark_gate_prompted(self.campaign_id, uid, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=uid), self.now + 2)
        campaigns.record_membership_update(self.event('member', 'left', user_id=uid), self.now + 3)
        db.update_auto_sub_settings(uid, cooldown_until=self.now + 90)
        db.execute('UPDATE subscriber_campaign_members SET auto_rejoin_retry_after=? WHERE campaign_id=? AND telegram_user_id=?',
                   (self.now + 600, self.campaign_id, uid))
        with patch.object(campaigns, '_join_campaign_via_userbot', new=AsyncMock(return_value=True)) as join:
            first = asyncio.run(campaigns.process_auto_subscribe_queue(SimpleNamespace(), self.now + 20, limit=1))
            self.assertEqual(first, 0)
            join.assert_not_awaited()
            db.execute('UPDATE subscriber_campaign_members SET auto_rejoin_retry_after=0 WHERE campaign_id=? AND telegram_user_id=?',
                       (self.campaign_id, uid))
            second = asyncio.run(campaigns.process_auto_subscribe_queue(SimpleNamespace(), self.now + 20, limit=1))
            self.assertEqual(second, 1)
            join.assert_awaited_once()
            self.assertTrue(join.await_args.kwargs['is_rejoin'])

    def test_free_user_without_membership_is_blocked_by_mandatory_group_gate(self):
        db.register_user(9013, 'gate13', 'Gate 13')
        class FakeBot:
            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status='left', is_member=False)
        # An unconnected account is not an exemption. Auto-obuna stays ON by
        # default, but without a userbot session the user must join manually.
        self.assertTrue(db.get_auto_sub_settings(9013)['auto_subscribe'])
        unconnected = asyncio.run(campaigns.ensure_mandatory_group_access(FakeBot(), 9013, self.now + 1))
        self.assertFalse(unconnected['allowed'])
        self.assertEqual(unconnected['reason'], 'mandatory_group_required')

        self._connect_account(9013)
        auto_res = asyncio.run(campaigns.ensure_mandatory_group_access(FakeBot(), 9013, self.now + 1))
        self.assertFalse(auto_res['allowed'])
        self.assertEqual(auto_res['reason'], 'mandatory_group_required')

        # Auto-subscription does not bypass the gate; only confirmed membership unlocks access.
        db.update_auto_sub_settings(9013, auto_subscribe=False)
        result = asyncio.run(campaigns.ensure_mandatory_group_access(FakeBot(), 9013, self.now + 1))
        self.assertFalse(result['allowed'])
        self.assertEqual(result['reason'], 'mandatory_group_required')
        self.assertEqual(int(result['campaign']['id']), self.campaign_id)
        self.assertTrue(campaigns.has_pending_gate(self.campaign_id, 9013))

    def test_auto_subscribe_is_on_by_default_and_explicit_off_is_preserved(self):
        db.register_user(9015, 'consent15', 'Consent 15')
        default = db.get_auto_sub_settings(9015)
        self.assertTrue(default['auto_subscribe'])
        self.assertTrue(default['auto_subscribe_consent'])
        disabled = db.update_auto_sub_settings(9015, auto_subscribe=False)
        self.assertFalse(disabled['auto_subscribe'])
        self.assertTrue(disabled['auto_subscribe_consent'])
        db.init_db()  # repeated migration must not turn a deliberate OFF back ON
        self.assertFalse(db.get_auto_sub_settings(9015)['auto_subscribe'])
        db.register_user(9016, 'legacy16', 'Legacy 16')
        db.execute('UPDATE users SET auto_subscribe=0,auto_subscribe_consent=0 WHERE telegram_id=9016')
        db.init_db()  # old default-OFF rows migrate to the new standard ON
        self.assertTrue(db.get_auto_sub_settings(9016)['auto_subscribe'])

    def test_verified_mandatory_group_member_is_allowed_and_recorded(self):
        db.register_user(9014, 'gate14', 'Gate 14')
        self._connect_account(9014)
        db.update_auto_sub_settings(9014, auto_subscribe=False)
        class FakeBot:
            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status='member', is_member=True)
        result = asyncio.run(campaigns.ensure_mandatory_group_access(FakeBot(), 9014, self.now + 2))
        self.assertTrue(result['allowed'])
        row = db.one('SELECT is_active,counts_toward_target FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?', (self.campaign_id, 9014))
        self.assertEqual(int(row['is_active']), 1)
        self.assertEqual(int(row['counts_toward_target']), 0)
        self.assertEqual(campaigns._active_count(self.campaign_id), 0)

    def test_premium_user_bypasses_mandatory_group_gate(self):
        db.register_user(9015, 'pro15', 'Premium 15')
        db.execute("UPDATE users SET premium_until=?,plan='premium' WHERE telegram_id=?", (self.now+86400,9015))
        class FakeBot:
            async def get_chat_member(self, chat_id, user_id):
                raise AssertionError('Premium bypass must not query Telegram membership')
        result = asyncio.run(campaigns.ensure_mandatory_group_access(FakeBot(), 9015, self.now+3))
        self.assertTrue(result['allowed'])
        self.assertEqual(result['reason'], 'premium')

    def test_full_retaining_campaign_reopens_gate_only_after_counted_leave(self):
        # Fill the one paid slot. A full order must stop prompting and must not
        # attach later /start users as gate-only campaign members.
        campaigns.mark_gate_prompted(self.campaign_id, 9910, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9910), self.now + 10)
        full = db.one('SELECT status,active_count,retention_started_at FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(full['status'], 'retaining')
        self.assertEqual(full['active_count'], 1)
        self.assertEqual(full['retention_started_at'], self.now + 10)

        db.register_user(9911, 'late11', 'Late 11')
        self.assertIsNone(campaigns.get_campaign_for_user(9911, self.now + 20))
        self.assertFalse(campaigns.mark_gate_prompted(self.campaign_id, 9911, self.now + 20))
        # A person may still join the public Telegram group organically or
        # from an old message. Record that as gate-only, but never add them to
        # the paid result or notify/recruit on behalf of the full order.
        campaigns.record_membership_update(self.event('left', 'member', user_id=9911), self.now + 30)
        overflow = db.one('SELECT is_active,counts_toward_target,join_events FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?', (self.campaign_id, 9911))
        self.assertEqual((int(overflow['is_active']), int(overflow['counts_toward_target']), int(overflow['join_events'])), (1,0,0))
        full_stats = campaigns.campaign_stats(self.campaign_id, 7001)
        self.assertEqual(full_stats['active_members'], 1)
        self.assertEqual(full_stats['unique_joined'], 1)
        self.assertEqual(full_stats['join_events'], 1)

        class FakeBot:
            def __init__(self): self.sent=[]
            async def get_chat_member(self, chat_id, user_id):
                raise AssertionError('A full campaign must not inspect or prompt new candidates.')
            async def send_message(self, chat_id, text, **kwargs):
                self.sent.append((chat_id,text))
        fake=FakeBot()
        self.assertEqual(asyncio.run(campaigns._prompt_waiting_users(fake, self.now + 40, limit=5)), 0)
        self.assertEqual(fake.sent, [])

        # A counted member leaves: the same fixed retention deadline remains,
        # and only then can a fresh user reserve the newly vacant place.
        campaigns.record_membership_update(self.event('member', 'left', user_id=9910), self.now + 50)
        vacancy = db.one('SELECT status,active_count,retention_started_at FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(vacancy['status'], 'retaining')
        self.assertEqual(vacancy['active_count'], 0)
        self.assertEqual(vacancy['retention_started_at'], self.now + 10)
        db.register_user(9912, 'replacement12', 'Replacement 12')
        selected=campaigns.get_campaign_for_user(9912, self.now + 60)
        self.assertIsNotNone(selected)
        self.assertEqual(int(selected['id']), self.campaign_id)
        self.assertTrue(campaigns.mark_gate_prompted(self.campaign_id, 9912, self.now + 60))

    def test_stale_gate_request_does_not_send_prompt_after_last_slot_is_taken(self):
        db.register_user(9921, 'race_user', 'Race User')
        self._connect_account(9921)
        db.update_auto_sub_settings(9921, auto_subscribe=False)
        class RacingBot:
            calls=0
            async def get_chat_member(inner, chat_id, user_id):
                inner.calls += 1
                # Another user's real join arrives after the campaign was
                # selected but before this user's membership check completes.
                if inner.calls == 1:
                    campaigns.record_membership_update(self.event('left','member',user_id=9920), self.now+5)
                return SimpleNamespace(status='left', is_member=False)
        result=asyncio.run(campaigns.ensure_mandatory_group_access(RacingBot(), 9921, self.now+10))
        self.assertTrue(result['allowed'])
        self.assertIn(result['reason'], {'no_active_mandatory_group', 'campaigns_fulfilled'})
        self.assertIsNone(result['campaign'])
        self.assertFalse(campaigns.has_pending_gate(self.campaign_id, 9921, self.now+10))

    def test_pending_reservation_never_sends_more_prompts_than_open_slots(self):
        db.register_user(9931, 'candidate31', 'Candidate 31')
        db.register_user(9932, 'candidate32', 'Candidate 32')
        class FakeBot:
            def __init__(self): self.sent=[]
            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status='left', is_member=False)
            async def send_message(self, chat_id, text, **kwargs):
                self.sent.append(chat_id)
        fake=FakeBot()
        sent=asyncio.run(campaigns._prompt_waiting_users(fake, self.now+10, limit=5))
        self.assertEqual(sent, 1)
        self.assertEqual(len(fake.sent), 1)
        self.assertEqual(db.one('SELECT COUNT(*) AS n FROM subscriber_gate_pending WHERE campaign_id=? AND prompted_at>?', (self.campaign_id, self.now-campaigns.RECRUITMENT_REMINDER_SECONDS))['n'], 1)
        again=asyncio.run(campaigns._prompt_waiting_users(fake, self.now+20, limit=5))
        self.assertEqual(again, 0)
        self.assertEqual(len(fake.sent), 1)

    def test_paused_campaign_leave_is_counted_without_resuming_recruitment_or_clock(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9912, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9912), self.now + 10)
        db.execute("UPDATE subscriber_campaigns SET status='paused' WHERE id=?", (self.campaign_id,))
        notices = campaigns.record_membership_update(self.event('member', 'left', user_id=9912), self.now + 20)
        row = db.one('SELECT status,active_count,retention_started_at,shortage_since FROM subscriber_campaigns WHERE id=?', (self.campaign_id,))
        self.assertEqual(row['status'], 'paused')
        self.assertEqual(row['active_count'], 0)
        self.assertEqual(row['retention_started_at'], self.now + 10)
        self.assertEqual(row['shortage_since'], self.now + 20)
        self.assertEqual(notices[0]['campaign_status'], 'paused')
        self.assertIsNone(notices[0]['group_link'])

    def test_campaign_list_finalizes_expired_orders_before_returning_them(self):
        db.execute("UPDATE subscriber_campaigns SET status='retaining',retention_days=3,retention_started_at=? WHERE id=?",
                   (self.now - 3*86400 - 2, self.campaign_id))
        items = campaigns.campaign_list(7001, self.now)
        self.assertEqual(items[0]['status'], 'completed')
        self.assertFalse(items[0]['recruitment_open'])

    def test_recruitment_member_checks_are_bounded_per_scheduler_tick(self):
        for uid in range(9920, 9950):
            db.register_user(uid, f'candidate{uid}', f'Candidate {uid}')
        class FakeBot:
            def __init__(self): self.checked=[]
            async def get_chat_member(self, chat_id, user_id):
                self.checked.append(int(user_id))
                return SimpleNamespace(status='member', is_member=True)
            async def send_message(self, chat_id, text, **kwargs):
                raise AssertionError('Existing members should not be sent an invite.')
        fake = FakeBot()
        sent = asyncio.run(campaigns._prompt_waiting_users(fake, self.now + 40, limit=5))
        self.assertEqual(sent, 0)
        self.assertEqual(len(fake.checked), 20)

    def test_90_day_retention_quote_includes_refill_cost(self):
        quote = campaigns.campaign_quote(90, 90, self.now)
        self.assertEqual(quote['price'], 180)
        self.assertEqual(quote['retention_multiplier'], 2)
        self.assertFalse(quote['queue_required'])

    def test_order_after_one_hundred_global_active_orders_starts_immediately_without_overflow_price(self):
        db.execute('UPDATE users SET balance=1000000 WHERE telegram_id=7001')
        for n in range(99):
            campaigns.create_campaign_record(
                telegram_id=7001, name=f'Capacity {n}', chat_id=-100990-n,
                chat_title=f'Capacity {n}', chat_username=f'capacity_{n:02d}', chat_type='supergroup',
                invite_link='', baseline_member_count=0, target_count=1000, retention_days=90,
                active_post_enabled=False, active_post_text=None, active_interval_hours=24, now=self.now)
        quote = campaigns.campaign_quote(90, 90, self.now)
        self.assertFalse(quote['queue_required'])
        self.assertEqual(quote['active_campaigns'], 100)
        self.assertEqual(quote['price'], 180)
        campaign_id, paid = campaigns.create_paid_campaign(
            telegram_id=7001, name='Queued order', chat_id=-101999,
            chat_title='Queued Group', chat_username='queued_group', chat_type='supergroup',
            baseline_member_count=5, target_count=90, retention_days=90,
            active_post_enabled=False, active_post_text=None, active_interval_hours=24,
            now=self.now, expected_price=180)
        row = db.one('SELECT status,price_paid FROM subscriber_campaigns WHERE id=?', (campaign_id,))
        self.assertEqual(row['status'], 'active')
        self.assertEqual(row['price_paid'], 180)
        self.assertEqual(paid['overflow_multiplier'], 1)
        active = db.one("SELECT COUNT(*) AS n FROM subscriber_campaigns WHERE status IN ('active','retaining')")['n']
        self.assertEqual(active, 101)

    def test_pre_existing_gate_member_is_not_promoted_into_paid_target_after_vacancy(self):
        # A user already in the group before this order is gate-only, not a paid
        # acquisition. Their periodic membership check must never fill a later vacancy.
        campaigns.record_existing_member_access(self.campaign_id, 9025, self.now + 1)
        row = db.one('SELECT is_active,counts_toward_target,target_eligible FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                     (self.campaign_id, 9025))
        self.assertEqual(tuple(int(row[k]) for k in ('is_active','counts_toward_target','target_eligible')), (1,0,0))
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 2)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9001), self.now + 3)
        campaigns.record_membership_update(self.event('member', 'left', user_id=9001), self.now + 4)
        campaigns.mark_member_reconciled(self.campaign_id, 9025, True, self.now + 5)
        self.assertEqual(campaigns._active_count(self.campaign_id), 0)
        row = db.one('SELECT is_active,counts_toward_target,target_eligible FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                     (self.campaign_id, 9025))
        self.assertEqual(tuple(int(row[k]) for k in ('is_active','counts_toward_target','target_eligible')), (1,0,0))

    def test_post_order_gate_only_member_is_promoted_immediately_when_verified_in_open_vacancy(self):
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9001), self.now + 2)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9002), self.now + 3)
        campaigns.record_membership_update(self.event('member', 'left', user_id=9001), self.now + 4)
        before = db.one('SELECT counts_toward_target,target_eligible FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                        (self.campaign_id, 9002))
        self.assertEqual((int(before['counts_toward_target']), int(before['target_eligible'])), (0, 1))
        refreshed = campaigns.record_existing_member_access(self.campaign_id, 9002, self.now + 5)
        after = db.one('SELECT is_active,counts_toward_target,join_events,target_eligible FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                       (self.campaign_id, 9002))
        self.assertEqual(tuple(int(after[k]) for k in ('is_active','counts_toward_target','join_events','target_eligible')), (1,1,1,1))
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)
        self.assertEqual(refreshed['status'], 'retaining')

    def test_post_order_gate_only_member_can_fill_vacancy_and_historical_joiner_count_is_preserved(self):
        # A member who voluntarily joins after the order started may first be
        # gate-only while the target is full, then become the replacement when a
        # counted member leaves. Historical join totals remain cumulative.
        campaigns.mark_gate_prompted(self.campaign_id, 9001, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9001), self.now + 2)
        campaigns.record_membership_update(self.event('left', 'member', user_id=9002), self.now + 3)
        row = db.one('SELECT is_active,counts_toward_target,target_eligible FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                     (self.campaign_id, 9002))
        self.assertEqual(tuple(int(row[k]) for k in ('is_active','counts_toward_target','target_eligible')), (1,0,1))
        campaigns.record_membership_update(self.event('member', 'left', user_id=9001), self.now + 4)
        notices = campaigns.mark_member_reconciled(self.campaign_id, 9002, True, self.now + 5)
        self.assertEqual([n['kind'] for n in notices], ['join', 'target'])
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)
        stats = campaigns.campaign_stats(self.campaign_id, 7001)
        self.assertEqual(stats['active_members'], 1)
        self.assertEqual(stats['unique_joined'], 2)
        self.assertEqual(stats['join_events'], 2)
        self.assertEqual(stats['left_members'], 1)

    def _prepare_auto_rejoin_user(self, uid: int = 9333):
        db.register_user(uid, f'rejoin{uid}', f'Rejoin {uid}')
        self._connect_account(uid)
        db.update_auto_sub_settings(uid, auto_archive=False, auto_mute=False)
        campaigns.mark_gate_prompted(self.campaign_id, uid, self.now + 1)
        campaigns.record_membership_update(self.event('left', 'member', user_id=uid), self.now + 2)
        campaigns.record_membership_update(self.event('member', 'left', user_id=uid), self.now + 3)
        return uid, campaigns.refresh_campaign_state(self.campaign_id, self.now + 4)

    def _install_fake_join_modules(self):
        import sys
        from types import ModuleType
        class JoinChannelRequest:
            def __init__(self, channel):
                self.channel = channel
        telethon = ModuleType('telethon')
        tl = ModuleType('telethon.tl')
        functions = ModuleType('telethon.tl.functions')
        channels = ModuleType('telethon.tl.functions.channels')
        channels.JoinChannelRequest = JoinChannelRequest
        fake_modules = {
            'telethon': telethon,
            'telethon.tl': tl,
            'telethon.tl.functions': functions,
            'telethon.tl.functions.channels': channels,
        }
        return fake_modules, JoinChannelRequest

    def test_auto_rejoin_executes_and_requires_exact_account_and_dual_membership_confirmation(self):
        from types import SimpleNamespace, ModuleType
        uid, campaign = self._prepare_auto_rejoin_user()
        fake_modules, JoinChannelRequest = self._install_fake_join_modules()
        entity = object()

        class FakeClient:
            def __init__(self):
                self.requests = []
                self.membership_checks = 0
            async def get_me(self):
                return SimpleNamespace(id=uid)
            async def get_entity(self, target):
                self.target = target
                return entity
            async def get_peer_id(self, value):
                self.assert_entity = value
                return -100777
            async def get_permissions(self, value, user):
                self.membership_checks += 1
                return None if self.membership_checks == 1 else SimpleNamespace(is_admin=False)
            async def __call__(self, request):
                self.requests.append(request)
                return True

        class FakeBot:
            def __init__(self):
                self.checks = []
                self.sent = []
            async def get_chat_member(self, chat_id, user_id):
                self.checks.append((chat_id, user_id))
                return SimpleNamespace(status='left' if len(self.checks) == 1 else 'member', is_member=False)
            async def send_message(self, chat_id, text, **kwargs):
                self.sent.append((chat_id, text, kwargs))

        client = FakeClient()
        fake_bot = FakeBot()
        security_module = ModuleType('app.security')
        security_module.client_pool = SimpleNamespace(get=AsyncMock(return_value=client))
        with patch.dict('sys.modules', {**fake_modules, 'app.security': security_module}):
            get_client = security_module.client_pool.get
            result = asyncio.run(campaigns._join_campaign_via_userbot(fake_bot, uid, campaign, self.now + 5, is_rejoin=True))

        self.assertTrue(result)
        get_client.assert_awaited_once_with(uid)
        self.assertEqual(client.target, 'example_group')
        self.assertIs(client.assert_entity, entity)
        self.assertEqual(len(client.requests), 1)
        self.assertIsInstance(client.requests[0], JoinChannelRequest)
        self.assertIs(client.requests[0].channel, entity)
        self.assertEqual(fake_bot.checks, [(-100777, uid), (-100777, uid)])
        self.assertTrue(any('qayta qo‘shildingiz' in text.lower() for _, text, _ in fake_bot.sent))
        member = db.one('SELECT is_active,counts_toward_target,auto_rejoin_last_error FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                        (self.campaign_id, uid))
        self.assertEqual(int(member['is_active']), 1)
        self.assertEqual(int(member['counts_toward_target']), 1)
        self.assertEqual(member['auto_rejoin_last_error'], '')
        self.assertEqual(campaigns._active_count(self.campaign_id), 1)

    def test_bot_api_false_positive_cannot_claim_rejoin_without_userbot_membership(self):
        from types import SimpleNamespace, ModuleType
        uid, campaign = self._prepare_auto_rejoin_user(9336)
        fake_modules, JoinChannelRequest = self._install_fake_join_modules()
        entity = object()

        class FakeClient:
            def __init__(self): self.requests = []
            async def get_me(self): return SimpleNamespace(id=uid)
            async def get_entity(self, target): return entity
            async def get_peer_id(self, value): return -100777
            async def get_permissions(self, value, user): return None
            async def __call__(self, request): self.requests.append(request); return True

        class FakeBot:
            def __init__(self): self.sent = []
            async def get_chat_member(self, chat_id, user_id):
                # Deliberately claims the user is present even though their
                # linked Telethon account says it is not.
                return SimpleNamespace(status='member', is_member=False)
            async def send_message(self, chat_id, text, **kwargs): self.sent.append(text)

        client = FakeClient()
        fake_bot = FakeBot()
        security_module = ModuleType('app.security')
        security_module.client_pool = SimpleNamespace(get=AsyncMock(return_value=client))
        with patch.dict('sys.modules', {**fake_modules, 'app.security': security_module}):
            result = asyncio.run(campaigns._join_campaign_via_userbot(fake_bot, uid, campaign, self.now + 5, is_rejoin=True))

        self.assertFalse(result)
        self.assertEqual(client.requests, [])
        self.assertEqual(fake_bot.sent, [])
        member = db.one('SELECT is_active,auto_rejoin_last_error FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                        (self.campaign_id, uid))
        self.assertEqual(int(member['is_active']), 0)
        self.assertTrue(str(member['auto_rejoin_last_error']).startswith('MembershipMismatch:'))

    def test_resolved_username_must_match_campaign_chat_id(self):
        from types import SimpleNamespace, ModuleType
        uid, campaign = self._prepare_auto_rejoin_user(9339)
        fake_modules, _ = self._install_fake_join_modules()
        class FakeClient:
            def __init__(self): self.requests = []
            async def get_me(self): return SimpleNamespace(id=uid)
            async def get_entity(self, target): return object()
            async def get_peer_id(self, value): return -100999  # different chat
            async def get_permissions(self, value, user): return None
            async def __call__(self, request): self.requests.append(request)
        class FakeBot:
            def __init__(self): self.sent = []
            async def get_chat_member(self, chat_id, user_id): return SimpleNamespace(status='left', is_member=False)
            async def send_message(self, chat_id, text, **kwargs): self.sent.append(text)
        client = FakeClient(); fake_bot = FakeBot()
        security_module = ModuleType('app.security')
        security_module.client_pool = SimpleNamespace(get=AsyncMock(return_value=client))
        with patch.dict('sys.modules', {**fake_modules, 'app.security': security_module}):
            result = asyncio.run(campaigns._join_campaign_via_userbot(fake_bot, uid, campaign, self.now + 5, is_rejoin=True))
        self.assertFalse(result)
        self.assertEqual(client.requests, [])
        self.assertEqual(fake_bot.sent, [])
        member = db.one('SELECT is_active,auto_rejoin_last_error FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                        (self.campaign_id, uid))
        self.assertEqual(int(member['is_active']), 0)
        self.assertTrue(str(member['auto_rejoin_last_error']).startswith('TargetIdentityMismatch:'))

    def test_wrong_connected_telegram_identity_never_receives_success_or_join_request(self):
        from types import SimpleNamespace, ModuleType
        uid, campaign = self._prepare_auto_rejoin_user(9337)
        db.execute('UPDATE accounts SET tg_user_id=? WHERE telegram_id=?', (uid + 500, uid))
        fake_modules, _ = self._install_fake_join_modules()
        class FakeClient:
            def __init__(self): self.requests = []
            async def get_me(self): return SimpleNamespace(id=uid + 500)
            async def get_entity(self, target): return object()
            async def get_peer_id(self, value): return -100777
            async def get_permissions(self, value, user): return None
            async def __call__(self, request): self.requests.append(request)
        class FakeBot:
            def __init__(self): self.sent = []
            async def get_chat_member(self, chat_id, user_id): return SimpleNamespace(status='left', is_member=False)
            async def send_message(self, chat_id, text, **kwargs): self.sent.append(text)
        client = FakeClient(); fake_bot = FakeBot()
        security_module = ModuleType('app.security')
        security_module.client_pool = SimpleNamespace(get=AsyncMock(return_value=client))
        with patch.dict('sys.modules', {**fake_modules, 'app.security': security_module}):
            result = asyncio.run(campaigns._join_campaign_via_userbot(fake_bot, uid, campaign, self.now + 5, is_rejoin=True))
        self.assertFalse(result)
        self.assertEqual(client.requests, [])
        self.assertEqual(fake_bot.sent, [])
        member = db.one('SELECT is_active,auto_rejoin_last_error FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                        (self.campaign_id, uid))
        self.assertEqual(int(member['is_active']), 0)
        self.assertTrue(str(member['auto_rejoin_last_error']).startswith('AccountIdentityMismatch:'))

    def test_join_request_success_is_not_enough_without_post_join_userbot_confirmation(self):
        from types import SimpleNamespace, ModuleType
        uid, campaign = self._prepare_auto_rejoin_user(9338)
        fake_modules, _ = self._install_fake_join_modules()
        entity = object()
        class FakeClient:
            def __init__(self): self.requests = []; self.checks = 0
            async def get_me(self): return SimpleNamespace(id=uid)
            async def get_entity(self, target): return entity
            async def get_peer_id(self, value): return -100777
            async def get_permissions(self, value, user): self.checks += 1; return None
            async def __call__(self, request): self.requests.append(request); return True
        class FakeBot:
            def __init__(self): self.sent = []; self.checks = 0
            async def get_chat_member(self, chat_id, user_id):
                self.checks += 1
                return SimpleNamespace(status='left' if self.checks == 1 else 'member', is_member=False)
            async def send_message(self, chat_id, text, **kwargs): self.sent.append(text)
        client = FakeClient(); fake_bot = FakeBot()
        security_module = ModuleType('app.security')
        security_module.client_pool = SimpleNamespace(get=AsyncMock(return_value=client))
        with patch.dict('sys.modules', {**fake_modules, 'app.security': security_module}):
            result = asyncio.run(campaigns._join_campaign_via_userbot(fake_bot, uid, campaign, self.now + 5, is_rejoin=True))
        self.assertFalse(result)
        self.assertEqual(len(client.requests), 1)
        self.assertEqual(fake_bot.sent, [])
        member = db.one('SELECT is_active,auto_rejoin_last_error FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                        (self.campaign_id, uid))
        self.assertEqual(int(member['is_active']), 0)
        self.assertTrue(str(member['auto_rejoin_last_error']).startswith('NotConfirmed:'))

    def test_auto_rejoin_off_does_not_call_telethon_or_send_an_invitation_as_automation(self):
        uid, campaign = self._prepare_auto_rejoin_user(9334)
        db.update_auto_sub_settings(uid, auto_subscribe=False)
        fake_bot = SimpleNamespace(get_chat_member=AsyncMock())
        security_module = ModuleType('app.security')
        security_module.client_pool = SimpleNamespace(get=AsyncMock())
        with patch.dict('sys.modules', {'app.security': security_module}):
            get_client = security_module.client_pool.get
            result = asyncio.run(campaigns._join_campaign_via_userbot(fake_bot, uid, campaign, self.now + 5, is_rejoin=True))
        self.assertFalse(result)
        get_client.assert_not_awaited()
        fake_bot.get_chat_member.assert_not_awaited()
        member = db.one('SELECT is_active FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                        (self.campaign_id, uid))
        self.assertEqual(int(member['is_active']), 0)

    def test_transient_telegram_join_failure_keeps_auto_on_and_records_retry(self):
        import sys
        from types import ModuleType
        uid, campaign = self._prepare_auto_rejoin_user(9335)
        entity = object()
        class JoinChannelRequest:
            def __init__(self, channel): self.channel = channel
        class FloodWaitError(Exception):
            def __init__(self):
                super().__init__('wait')
                self.seconds = 30
        telethon = ModuleType('telethon'); tl = ModuleType('telethon.tl')
        functions = ModuleType('telethon.tl.functions'); channels = ModuleType('telethon.tl.functions.channels')
        channels.JoinChannelRequest = JoinChannelRequest
        fake_modules = {'telethon':telethon,'telethon.tl':tl,'telethon.tl.functions':functions,'telethon.tl.functions.channels':channels}
        class FakeClient:
            async def get_me(self): return SimpleNamespace(id=uid)
            async def get_entity(self, target): return entity
            async def get_peer_id(self, value): return -100777
            async def get_permissions(self, value, user): return None
            async def __call__(self, request): raise FloodWaitError()
        class FakeBot:
            async def get_chat_member(self, chat_id, user_id): return SimpleNamespace(status='left', is_member=False)
            async def send_message(self, *args, **kwargs): return None
        security_module = ModuleType('app.security')
        security_module.client_pool = SimpleNamespace(get=AsyncMock(return_value=FakeClient()))
        with patch.dict('sys.modules', {**fake_modules, 'app.security': security_module}):
            result = asyncio.run(campaigns._join_campaign_via_userbot(FakeBot(), uid, campaign, self.now + 5, is_rejoin=True))
        self.assertFalse(result)
        settings = db.get_auto_sub_settings(uid)
        self.assertTrue(settings['auto_subscribe'])
        member = db.one('SELECT is_active,auto_rejoin_retry_after,auto_rejoin_last_error FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                        (self.campaign_id, uid))
        self.assertEqual(int(member['is_active']), 0)
        self.assertGreater(int(member['auto_rejoin_retry_after']), self.now + 5)
        self.assertTrue(str(member['auto_rejoin_last_error']).startswith('FloodWaitError:'))


if __name__ == '__main__':
    unittest.main()
