from __future__ import annotations

import ast
import base64
import re
import unittest
from pathlib import Path

from app.qr import telegram_qr_data_uri

ROOT = Path(__file__).resolve().parents[1]


class TelegramQRLoginContractTests(unittest.TestCase):
    def test_local_qr_svg_contains_no_external_image_dependency(self):
        value = telegram_qr_data_uri('tg://login?token=AAECAwQFBgcICQ')
        self.assertTrue(value.startswith('data:image/svg+xml;base64,'))
        svg = base64.b64decode(value.split(',', 1)[1]).decode('utf-8')
        self.assertIn('<svg', svg)
        self.assertIn('<path', svg)
        self.assertNotRegex(svg, r'href=[\"\']https?://')
        with self.assertRaises(ValueError):
            telegram_qr_data_uri('https://example.com/qr?token=secret')

    def test_qr_flow_uses_telethon_wait_refresh_and_expiry(self):
        source = (ROOT / 'app' / 'security.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LoginManager')
        methods = {n.name: n for n in cls.body if isinstance(n, ast.AsyncFunctionDef)}
        self.assertIn('start_qr', methods)
        self.assertIn('refresh_qr', methods)
        self.assertIn('cancel', methods)
        self.assertIn('cleanup', methods)
        combined = ast.get_source_segment(source, cls) or ''
        for token in ('client.qr_login()', 'qr_login.wait(timeout=remaining)',
                      'qr_login.recreate()', 'SessionPasswordNeededError',
                      'asyncio.create_task', 'previous_task.cancel()', 'qr_expires_at',
                      'pending.qr_expires_at <= int(time.time())', 'async def cancel_qr'):
            self.assertIn(token, combined)

    def test_qr_routes_are_ticket_bound_and_cache_disabled(self):
        source = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
        for token in ("@app.post('/api/login/qr/start')", "@app.post('/api/login/qr/status')",
                      "@app.post('/api/login/qr/refresh')", 'ticket_owner(data.ticket)',
                      "Cache-Control'] = 'no-store, no-cache, max-age=0'"):
            self.assertIn(token, source)
        self.assertNotIn("@app.get('/api/login/qr/status')", source)

    def test_login_ui_has_qr_and_phone_fallback_with_auto_polling(self):
        html = (ROOT / 'app' / 'static' / 'connect.html').read_text(encoding='utf-8')
        for token in ('id="tabQr"', 'id="tabPhone"', 'id="qrImage"',
                      '/api/login/qr/start', '/api/login/qr/status',
                      '/api/login/qr/refresh', "status==='password_required'",
                      "status==='pin_required'", "status==='expired'", 'countrySearch:true'):
            self.assertIn(token, html)
        self.assertIn('intl-tel-input', html)
        self.assertIn('[hidden]{display:none!important}', html)
        self.assertIn("api('/api/login/qr/cancel',{ticket})", html)
        self.assertNotIn('api.qrserver.com', html)

    def test_qrcode_dependency_is_pinned(self):
        reqs = (ROOT / 'requirements.txt').read_text(encoding='utf-8')
        self.assertIn('qrcode==8.2', reqs)


if __name__ == '__main__':
    unittest.main()
