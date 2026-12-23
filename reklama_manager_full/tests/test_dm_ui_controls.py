from pathlib import Path
import re
import unittest
from html.parser import HTMLParser

ROOT=Path(__file__).resolve().parents[1]
HTML=(ROOT/'app/static/index.html').read_text(encoding='utf-8')

class _InitialMarkupIds(HTMLParser):
    def __init__(self):
        super().__init__(); self.ids=[]
    def handle_starttag(self, tag, attrs):
        value=dict(attrs).get('id')
        if value: self.ids.append(value)


class UserbotDMUiContracts(unittest.TestCase):
    def test_personal_switch_describes_userbot(self):
        self.assertIn('userbot avtomatik javob beradi',HTML)
        self.assertIn('dmPersonalToggle',HTML)
        self.assertIn('mtproto_account',HTML)
        self.assertNotIn('Telegram Chat Automation',HTML)
        self.assertNotIn('reply_permission_missing',HTML)

    def test_mtproto_buttons_have_unique_ids(self):
        parser=_InitialMarkupIds();parser.feed(HTML)
        ids=parser.ids
        self.assertEqual(len(ids),len(set(ids)), f'duplicate initial DOM ids: {[x for x in set(ids) if ids.count(x)>1]}')
        self.assertIn('dmConnectMtproto',ids)
        self.assertIn('dmOpenAccountSettings',ids)

    def test_personal_limit_controls_still_include_1_3_5_and_max(self):
        for value in ('1','3','5','0'):
            self.assertIn(f'data-dm-limit="{value}"',HTML)
        self.assertIn("personal_daily_limit:0,personal_reply_mode:'every_message'", HTML)
        self.assertIn("value===0?{personal_daily_limit:0,personal_reply_mode:'every_message'}", HTML)

    def test_visible_v26_video_build_marker_is_present(self):
        self.assertIn('V26.0 · VIDEO-BASED', HTML)

    def test_schedule_and_greeting_controls_are_present(self):
        for control in ('dmScheduleEnabled','dmScheduleMode','dmWorkStart','dmWorkEnd','dmScheduleTimezone','dmWorkReplyBtn','dmOffReplyBtn','dmGreetingsEnabled','dmGreetingReplyBtn','dmGreetingReplyPreview'):
            self.assertIn(f'id=\"{control}\"', HTML)
        self.assertIn('200 ta tayyor salomlashuv kalit so‘zi', HTML)
        self.assertIn('personal_schedule_enabled', HTML)
        self.assertIn('personal_greetings_enabled', HTML)
        self.assertIn('personal_greeting_reply', HTML)
        self.assertIn('dmReplyMode', HTML)
        self.assertIn('personal_reply_mode', HTML)
        self.assertIn('dmPersonalTextBehavior', HTML)
        self.assertIn('jadval matni bo‘sh bo‘lsa, Standart javob zaxira bo‘ladi', HTML)
        self.assertIn('24 soat jimlikdan keyin', HTML)
        self.assertIn('JAVOB TANLANDI', HTML)
        self.assertNotIn('Javob yuborilmaydi', HTML)

    def test_campaign_has_a_dedicated_standalone_view_not_generic_modal(self):
        self.assertIn('id=\"v-subscriber-campaigns\"', HTML)
        self.assertIn('id=\"subscriberCampaignContent\"', HTML)
        self.assertIn("$('profileAdBtn').onclick=()=>go('subscriber-campaigns')", HTML)
        self.assertNotIn("modal('Obunachi ko‘paytirish'", HTML)

    def test_all_messages_duplicate_rule_is_removed_from_form(self):
        self.assertNotIn('<option value="all">', HTML)
        self.assertIn('Umumiy javob uchun Standart javob maydonidan foydalaning', (ROOT/'app/dm.py').read_text(encoding='utf-8'))

    def test_premium_and_campaign_text_have_separate_mobile_blocks(self):
        self.assertIn('premium-feature-title', HTML)
        self.assertIn('premium-feature-copy', HTML)
        self.assertIn('campaign-quote-price', HTML)
        self.assertIn('.premium-feature-title{display:block', HTML)
        self.assertIn('.campaign-quote{display:grid', HTML)

    def test_mandatory_gate_offers_auto_sub_settings_not_campaign_bypass(self):
        self.assertIn('id="mandatoryAutoSubButton"', HTML)
        self.assertNotIn('mandatoryCampaignsButton', HTML)
        self.assertIn("goProfilePage('autosub')", HTML)
        self.assertIn('Free tarifda faol guruh a’zoligi tasdiqlanmaguncha asosiy bo‘limlar yopiq', HTML)
        self.assertIn('mandatoryGateDetails.auto_subscribe', HTML)
        self.assertIn('mandatoryGateDetails.account_connected', HTML)

    def test_settings_switch_checks_connected_mtproto_account(self):
        self.assertIn('dmDashboard?.mtproto_account?.connected',HTML)
        self.assertIn("goProfilePage('account')",HTML)
