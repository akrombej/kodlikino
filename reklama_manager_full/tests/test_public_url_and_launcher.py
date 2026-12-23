from pathlib import Path
import importlib.util
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("public_url", ROOT / "app" / "public_url.py")
public_url = importlib.util.module_from_spec(spec)
spec.loader.exec_module(public_url)
launcher_spec = importlib.util.spec_from_file_location("run_termux", ROOT / "scripts" / "run_termux.py")
launcher_module = importlib.util.module_from_spec(launcher_spec)
launcher_spec.loader.exec_module(launcher_module)


class PublicUrlTests(unittest.TestCase):
    def test_accepts_current_cloudflare_quick_tunnel(self):
        self.assertEqual(
            public_url.normalize_public_app_url("https://quiet-sun-123.trycloudflare.com/"),
            "https://quiet-sun-123.trycloudflare.com",
        )

    def test_rejects_placeholder_or_non_https_or_non_origin(self):
        for value in (
            "", "https://example.com", "https://your-domain.example", "http://site.example.org",
            "https://localhost", "https://127.0.0.1", "https://site.example.org/path",
            "https://site.example.org/?x=1", "not-a-url", "https://bad host.example.org",
        ):
            with self.subTest(value=value):
                self.assertEqual(public_url.normalize_public_app_url(value), "")

    def test_accepts_only_tme_invite_links(self):
        self.assertEqual(public_url.valid_telegram_invite_url("https://t.me/+AbCdEf"), "https://t.me/+AbCdEf")
        self.assertEqual(public_url.valid_telegram_invite_url("https://evil.example/+AbCdEf"), "")

    def test_port_order_has_one_hundred_candidates(self):
        ports = launcher_module.candidate_ports()
        self.assertEqual(len(ports), 100)
        self.assertEqual(ports[:4], [8080, 8090, 8190, 8290])
        self.assertEqual(ports[-1], 17890)

    def test_env_update_preserves_secrets_and_other_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text(
                "BOT_TOKEN=keep-this-secret\nTG_API_ID=12345\nAPP_MASTER_KEY=keep-this-key\n"
                "PORT=8080\nAPP_URL=https://old.trycloudflare.com\nDATABASE_PATH=data/db.sqlite\n",
                encoding="utf-8",
            )
            original = launcher_module.ENV_FILE
            launcher_module.ENV_FILE = path
            try:
                launcher_module.update_env(8190, "https://new.trycloudflare.com")
            finally:
                launcher_module.ENV_FILE = original
            content = path.read_text(encoding="utf-8")
            self.assertIn("BOT_TOKEN=keep-this-secret", content)
            self.assertIn("TG_API_ID=12345", content)
            self.assertIn("APP_MASTER_KEY=keep-this-key", content)
            self.assertIn("DATABASE_PATH=data/db.sqlite", content)
            self.assertIn("PORT=8190", content)
            self.assertIn("APP_URL=https://new.trycloudflare.com", content)
            self.assertEqual(content.count("PORT="), 1)
            self.assertEqual(content.count("APP_URL="), 1)

    def test_termux_launcher_uses_one_port_and_updates_env_before_server(self):
        launcher = (ROOT / "scripts" / "run_termux.py").read_text(encoding="utf-8")
        start = (ROOT / "start.sh").read_text(encoding="utf-8")
        self.assertIn("return [8080, 8090] + [8190 + 100 * i for i in range(98)]", launcher)
        self.assertIn("8190 + 100 * i", launcher)
        self.assertIn('"--url", f"http://127.0.0.1:{selected_port}"', launcher)
        self.assertIn("update_env(selected_port, public_url)", launcher)
        self.assertIn("wait_for_public_health(public_url, timeout=60)", launcher)
        self.assertLess(launcher.index("update_env(selected_port, public_url)"), launcher.index("subprocess.Popen(\n                [sys.executable"))
        self.assertIn("exec python scripts/run_termux.py", start)
        bot = (ROOT / "app" / "bot.py").read_text(encoding="utf-8")
        self.assertIn("APP_URL = normalize_public_app_url(os.getenv('APP_URL', ''))", bot)
        self.assertIn("if 'BUTTON_URL_INVALID' not in str(exc).upper():", bot)
        self.assertIn("if markup is None:", bot)
        self.assertNotIn("https://example.com", bot)


if __name__ == "__main__":
    unittest.main()
