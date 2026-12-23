from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
BOT = (ROOT / 'app' / 'bot.py').read_text(encoding='utf-8')
MAIN = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
CAMPAIGNS = (ROOT / 'app' / 'campaigns.py').read_text(encoding='utf-8')


class BotPromptAndAccountConnectContracts(unittest.TestCase):
    def test_every_manual_gate_prompt_is_reserved_and_persisted(self):
        start = BOT.index('async def _send_subscription_gate(')
        end = BOT.index('\n@router.chat_member()', start)
        helper = BOT[start:end]
        for token in (
            'refresh_campaign_state', 'mark_gate_prompted', 'has_pending_gate',
            'record_gate_prompt_message', '_close_campaign_prompts',
        ):
            self.assertIn(token, helper)
        self.assertIn('sent = await _send_subscription_gate(message, campaign)', BOT)
        self.assertIn('sent = await _send_subscription_gate(event, campaign)', BOT)

    def test_gate_prompt_discloses_auto_on_and_real_manual_opt_out_controls(self):
        self.assertIn('def campaign_gate_text(campaign: dict, telegram_user_id: int)', BOT)
        self.assertIn('Auto-obuna holati: YOQILGAN.', BOT)
        self.assertIn('Auto-obuna holati: O‘CHIRILGAN.', BOT)
        self.assertIn('bot guruhga avtomatik qo‘shilishga urinadi', BOT)
        self.assertIn('bot avtomatik qayta qo‘shilishga urinadi', BOT)
        self.assertIn('akkauntingiz ulanmagan', BOT)
        self.assertIn('bot kutib qayta urinadi', BOT)
        self.assertIn('def campaign_gate_markup(campaign: dict, telegram_user_id: int)', BOT)
        self.assertIn('callback_data=f"gatecheck:{int(campaign[\'id\'])}"', BOT)
        self.assertIn("callback_data=toggle_action", BOT)
        self.assertIn('campaign_gate_text(fresh, uid)', BOT)
        self.assertIn('campaign_gate_markup(fresh, uid)', BOT)
        self.assertIn('subscriber_gate_prompt_history WHERE telegram_user_id=? AND message_id=?', BOT)

    def test_new_user_auto_subscribe_defaults_on_in_schema_and_migration(self):
        db_source = (ROOT / 'app' / 'db.py').read_text(encoding='utf-8')
        self.assertIn('auto_subscribe INTEGER NOT NULL DEFAULT 1', db_source)
        self.assertIn("'auto_subscribe': 'INTEGER NOT NULL DEFAULT 1'", db_source)
        self.assertIn('auto_subscribe_consent INTEGER NOT NULL DEFAULT 1', db_source)

    def test_prompt_history_is_additive_and_unique_per_telegram_message(self):
        self.assertIn('CREATE TABLE IF NOT EXISTS subscriber_gate_prompt_history',
                      (ROOT / 'app' / 'db.py').read_text(encoding='utf-8'))
        self.assertIn('record_gate_prompt_message', CAMPAIGNS)
        self.assertIn("WHERE campaign_id=? AND status='active'", CAMPAIGNS)

    def test_connect_ticket_exposes_missing_telegram_api_credentials(self):
        self.assertIn('API_ID as TG_API_ID, API_HASH as TG_API_HASH', MAIN)
        self.assertIn('if not TG_API_ID or not TG_API_HASH:', MAIN)
        self.assertIn('TG_API_ID va TG_API_HASH', MAIN)
        self.assertIn("'/api/connect-ticket'", MAIN)

    def test_session_key_supports_existing_hex_and_base64_formats(self):
        security = (ROOT / 'app' / 'security.py').read_text(encoding='utf-8')
        self.assertIn('decode_master_key', security)
        self.assertIn("os.getenv('APP_MASTER_KEY', '')", security)


if __name__ == '__main__':
    unittest.main()
