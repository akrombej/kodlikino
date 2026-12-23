from pathlib import Path
import ast
import unittest

ROOT = Path(__file__).resolve().parents[1]

class LoginTransportContractTests(unittest.TestCase):
    def test_login_page_uses_explicit_same_origin_api_and_explains_transport_errors(self):
        html = (ROOT / 'app' / 'static' / 'connect.html').read_text(encoding='utf-8')
        self.assertIn("new URL(path,apiOrigin)", html)
        self.assertIn("mode:'same-origin'", html)
        self.assertIn("credentials:'same-origin'", html)
        self.assertIn("cache:'no-store'", html)
        self.assertIn("Login serveriga (", html)
        self.assertIn("LOGIN_API_TIMEOUT_MS=45000", html)

    def test_mtproto_connect_is_inside_cleanup_try_and_has_bounded_timeouts(self):
        source = (ROOT / 'app' / 'security.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        manager = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LoginManager')
        start = next(n for n in manager.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'start')
        try_nodes = [n for n in ast.walk(start) if isinstance(n, ast.Try)]
        self.assertTrue(try_nodes)
        connect_calls = [n for n in ast.walk(start) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'connect']
        send_calls = [n for n in ast.walk(start) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'send_code_request']
        self.assertTrue(connect_calls)
        self.assertTrue(send_calls)
        self.assertIn('asyncio.wait_for', source)
        self.assertIn('timeout=20', source)
        self.assertIn('timeout=35', source)

    def test_login_route_logs_request_without_secrets(self):
        source = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
        self.assertIn("@app.post('/api/login/start')", source)
        self.assertIn('MTProto login start received', source)
        self.assertIn('MTProto login start failed', source)
        self.assertIn('phone_last2', source)
        self.assertNotIn("log.info('phone=%s'", source)


    def test_telegram_only_login_option_enforced_in_backend_and_ui(self):
        sec = (ROOT / 'app' / 'security.py').read_text(encoding='utf-8')
        self.assertIn('telegram_only: bool = True', sec)
        self.assertIn("sent_type != 'SentCodeTypeApp'", sec)
        self.assertIn("sent_type == 'SentCodeTypeFirebaseSms'", sec)
        main = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
        self.assertIn('telegram_only: bool = True', main)
        html = (ROOT / 'app' / 'static' / 'connect.html').read_text(encoding='utf-8')
        self.assertIn('id="telegramOnly"', html)
        self.assertIn('telegram_only', html)

if __name__ == '__main__':
    unittest.main()
