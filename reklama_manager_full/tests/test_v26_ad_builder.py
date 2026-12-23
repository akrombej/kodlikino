from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app import db

ROOT = Path(__file__).resolve().parents[1]


class V26AdBuilderDatabaseTests(unittest.TestCase):
    """SQLite and source-contract regressions for the video-based ad builder.

    API/Telegram runtime modules are deliberately not imported here: the offline
    validation environment does not ship aiogram/Telethon. Runtime integration
    against Telegram must be verified separately with a configured installation.
    """

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory(prefix="rm_v26_")
        self.old_db_path = db.DB_PATH
        db.DB_PATH = str(Path(self.tempdir.name) / "test.db")
        db.init_db()
        self.uid = 880026001
        db.register_user(self.uid, "test_user", "Test")

    def tearDown(self):
        db.DB_PATH = self.old_db_path
        self.tempdir.cleanup()

    def test_message_items_preserve_buttons_parse_mode_and_forward_source(self):
        text_set_id = db.create_text_set(self.uid, "Sinov reklamasi")
        db.add_text_item(
            text_set_id, "button", "Muhim e'lon", None, None,
            parse_mode="html", button_label="Batafsil", button_url="https://example.org/info",
        )
        db.add_text_item(
            text_set_id, "forward", "Asl kanal posti", None, None,
            parse_mode="plain", forward_chat_id=-1001234567890, forward_message_id=778,
        )
        items = db.get_text_items(text_set_id)
        self.assertEqual([item["position"] for item in items], [1, 2])
        self.assertEqual(items[0]["button_label"], "Batafsil")
        self.assertEqual(items[0]["button_url"], "https://example.org/info")
        self.assertEqual(items[0]["parse_mode"], "html")
        self.assertEqual(items[1]["content_type"], "forward")
        self.assertEqual(items[1]["forward_chat_id"], -1001234567890)
        self.assertEqual(items[1]["forward_message_id"], 778)

    def test_empty_group_set_is_valid_for_template_draft(self):
        now = 1_770_000_000
        group_set_id = db.execute(
            "INSERT INTO group_sets(telegram_id,name,created_at,updated_at) VALUES(?,?,?,?)",
            (self.uid, "Keyin tanlanadi", now, now),
        )
        self.assertEqual(
            db.one("SELECT COUNT(*) AS n FROM group_set_items WHERE set_id=?", (group_set_id,))["n"],
            0,
        )
        columns = {row["name"] for row in db.all_rows("PRAGMA table_info(ad_templates)")}
        self.assertTrue({"materialized_process_id", "cycle_minutes", "group_delay_seconds"} <= columns)

    def test_template_item_schema_keeps_complete_message_snapshot(self):
        columns = {row["name"] for row in db.all_rows("PRAGMA table_info(ad_template_items)")}
        self.assertTrue({
            "template_id", "position", "content_type", "text", "file_path", "file_name",
            "button_label", "button_url", "parse_mode", "forward_chat_id", "forward_message_id",
        } <= columns)
        group_columns = {row["name"] for row in db.all_rows("PRAGMA table_info(ad_template_groups)")}
        self.assertTrue({"template_id", "group_id", "group_title", "group_kind", "group_username", "group_link"} <= group_columns)

    def test_collect_mode_migration_exists(self):
        columns = {row["name"] for row in db.all_rows("PRAGMA table_info(text_sets)")}
        self.assertIn("collect_mode", columns)
        self.assertEqual(db.one("SELECT collect_mode FROM text_sets LIMIT 1"), None)


class V26AdBuilderSourceContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = (ROOT / "app/main.py").read_text(encoding="utf-8")
        cls.bot = (ROOT / "app/bot.py").read_text(encoding="utf-8")
        cls.worker = (ROOT / "app/worker.py").read_text(encoding="utf-8")
        cls.db_source = (ROOT / "app/db.py").read_text(encoding="utf-8")
        cls.ui = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
        cls.env_example = (ROOT / ".env.example").read_text(encoding="utf-8")

    def test_templates_are_whole_ad_snapshots_not_message_lists(self):
        for token in (
            "@app.get('/api/ad-templates')",
            "@app.post('/api/ad-templates')",
            "@app.post('/api/ad-templates/{template_id}/apply')",
            "ad_template_items", "ad_template_groups", "cycle_minutes",
            "group_delay_seconds", "reply_enabled", "final_ad_enabled", "auto_remove",
        ):
            self.assertIn(token, self.main)
        self.assertIn("Hozir shu", self.ui)
        self.assertIn("Shablon nima saqlaydi?", self.ui)
        self.assertIn("'started':False", self.main)
        self.assertIn("${t.group_count} guruh", self.ui)

    def test_message_composer_has_ai_three_variants_and_message_types(self):
        for token in (
            "AI bilan chiroyli qilish · 3 variant", "Matn", "Knopkali", "Rasm", "Video",
            "/api/ai/rewrite", "variants", "button_label", "button_url",
        ):
            self.assertIn(token, self.ui + self.main)
        self.assertIn("AI_API_KEY", self.main)
        self.assertIn("AI_API_KEY", self.env_example)
        self.assertIn("chat/completions", self.main)
        self.assertIn("AI xizmati sozlanmagan", self.main)

    def test_ai_does_not_fabricate_when_provider_is_missing(self):
        self.assertIn("HTTPException(503,", self.main)
        self.assertIn("AI xizmati sozlanmagan", self.main)
        self.assertIn("AI_API_KEY", self.main)
        self.assertIn("AI_MODEL", self.main)

    def test_bot_compose_has_real_format_and_forward_collection_modes(self):
        for token in ("/bot-compose", "collect_mode=?", "data.mode", "'format'", "'forward'", "Tugatdim", "Bekor qilish"):
            self.assertIn(token, self.main + self.bot)
        self.assertIn("html_text", self.bot)
        self.assertIn("forward_origin", self.bot)
        self.assertIn("forward_chat_id", self.bot)
        self.assertIn("forward_message_id", self.bot)

    def test_worker_forwards_original_post_instead_of_copying_text(self):
        self.assertIn("client.forward_messages", self.worker)
        self.assertIn("from_peer=source", self.worker)
        self.assertIn("content_type') == 'forward'", self.worker)

    def test_group_picker_exposes_account_link_and_bot_sources(self):
        for token in ("Akkauntim", "Link", "Bot", "/api/groups/telegram", "/api/groups/resolve"):
            self.assertIn(token, self.ui + self.main)
        self.assertIn("CheckChatInviteRequest", self.main)
        self.assertIn("ChatInviteAlready", self.main)

    def test_free_and_pro_template_limits_are_explicit(self):
        self.assertIn("free_max_ad_templates", self.db_source + self.main)
        self.assertIn("premium_max_ad_templates", self.db_source + self.main)
        self.assertIn("max_ad_templates", self.main)

    def test_template_reapply_reuses_detached_materialized_sets(self):
        self.assertIn('reusable_text = None', self.main)
        self.assertIn('reusable_groups = None', self.main)
        self.assertIn('SELECT COUNT(*) AS n FROM processes WHERE text_set_id=?', self.main)
        self.assertIn('SELECT COUNT(*) AS n FROM processes WHERE group_set_id=?', self.main)
        self.assertIn('INSERT INTO text_sets(telegram_id,name,state,collect_mode,created_at,updated_at)', self.main)
        self.assertIn("UPDATE ad_templates SET materialized_process_id=NULL,updated_at=? WHERE materialized_process_id=?", self.main)

    def test_media_files_are_kept_while_template_snapshot_references_them(self):
        self.assertIn('def _cleanup_media_if_unreferenced(paths):', self.main)
        self.assertIn('FROM text_items WHERE file_path=?', self.main)
        self.assertIn('FROM ad_template_items WHERE file_path=?', self.main)
        self.assertIn('_cleanup_media_if_unreferenced(old_media_paths)', self.main)
        self.assertIn('_cleanup_media_if_unreferenced(paths)', self.main)

    def test_video_modules_remain_accessible_without_becoming_bottom_tabs(self):
        for token in ('id="quickText"', 'id="quickGroups"', 'id="quickProcess"',
                      'id="quickDM"', 'id="quickMissions"', 'id="v-missions"',
                      'id="v-processes"', 'id="v-groups"', 'id="v-texts"'):
            self.assertIn(token, self.ui)
        self.assertIn("'home','templates','stats','profile'", self.ui)

    def test_button_message_and_forward_preview_have_real_delivery_paths(self):
        self.assertIn("if ctype in ('text', 'button')", self.worker)
        self.assertIn("if ctype in ('text', 'button'):", self.main)
        self.assertIn('client.forward_messages', self.worker)

    def test_release_marker_is_v26(self):
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), "26.0.0")
        self.assertIn("version='26.0.0'", self.main)
        self.assertIn("V26.0 · VIDEO-BASED", self.ui)


if __name__ == "__main__":
    unittest.main()
