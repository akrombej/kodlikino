"""Mock-browser tests for QR and phone/2FA login-page flows.

These tests exercise real Chromium DOM/event behavior but mock the HTTP API;
they do not authenticate against Telegram or consume credentials.
"""
from __future__ import annotations

import os
import re
import shutil
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML_PATH = ROOT / "app" / "static" / "connect.html"
try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None
CHROMIUM = (os.getenv("CHROMIUM_PATH") or shutil.which("chromium") or
            shutil.which("chromium-browser") or shutil.which("google-chrome"))

QR_SVG = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIxMCIgaGVpZ2h0PSIxMCI+PHBhdGggZD0iTTAgMGgxMHYxMEgweiIvPjwvc3ZnPg=="


def prepare_html(qr_status: str = 'pin_required') -> str:
    html = HTML_PATH.read_text(encoding="utf-8")
    html = re.sub(r'<link[^>]+>', '', html)
    html = re.sub(r'<script[^>]+src=["\'][^"\']+["\'][^>]*></script>', '', html)
    html = html.replace(
        "const qs=new URLSearchParams(location.search),ticket=qs.get('ticket')||location.hash.slice(1),$=id=>document.getElementById(id);",
        "const qs=new URLSearchParams(location.search),ticket='mock-login-ticket',$=id=>document.getElementById(id);",
        1,
    )
    html = html.replace("window.location.origin", "'https://panel.example'")
    mock = f"""
    <script>
      window.__calls=[];
      window.fetch=async (url,opts={{}})=>{{
        const path=new URL(String(url),'https://panel.example').pathname;
        const method=opts.method||'GET';
        window.__calls.push({{path,method,body:opts.body||null}});
        let data={{ok:true}};
        if(path==='/api/login/qr/start'||path==='/api/login/qr/refresh'){{
          data={{ok:true,status:'waiting',qr_image:{QR_SVG!r},expires_at:Math.floor(Date.now()/1000)+30,expires_in:30,message:'QR tayyor'}};
        }} else if(path==='/api/login/qr/status'){{
          data={{ok:true,status:{qr_status!r},message:'QR status'}};
        }} else if(path==='/api/login/start'){{
          data={{ok:true,delivery_label:'Telegram xizmati',resend_after_seconds:0,message:'Kod yuborildi'}};
        }} else if(path==='/api/login/verify-code'){{
          data={{ok:true,two_factor_required:true,pin_required:false,message:'2FA talab qilinadi'}};
        }} else if(path==='/api/login/verify-password'){{
          data={{ok:true,pin_required:true}};
        }} else if(path==='/api/login/finish'){{
          data={{ok:true,telegram_user_id:123456,username:'smoke_user',phone_last4:'4567',return_url:''}};
        }} else if(path==='/api/login/cancel'){{
          data={{ok:true}};
        }}
        return {{ok:true,status:200,json:async()=>data}};
      }};
    </script>
    """
    html = html.replace("<body>", "<body>" + mock, 1)
    return html


@unittest.skipUnless(sync_playwright and CHROMIUM and os.getenv("RUN_BROWSER_SMOKE") == "1",
                     "Set RUN_BROWSER_SMOKE=1 with Playwright/Chromium for optional login browser tests")
class LoginQRBrowserTests(unittest.TestCase):
    def _browser(self):
        pw = sync_playwright().start()
        browser = pw.chromium.launch(headless=True, executable_path=CHROMIUM,
                                     args=["--no-sandbox", "--disable-dev-shm-usage"])
        return pw, browser

    def test_qr_scan_success_advances_to_pin_and_finishes(self):
        pw, browser = self._browser()
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(7000)
            page.set_content(prepare_html(), wait_until="domcontentloaded")
            page.wait_for_function("document.querySelector('#qrImage').hidden===false")
            self.assertTrue(page.locator("#qrImage").get_attribute("src").startswith("data:image/svg+xml;base64,"))
            self.assertTrue(page.locator("#qrLoading").evaluate("el => el.hidden"), "QR loading overlay must disappear after QR image loads")
            page.wait_for_selector("#pinFlow.active")
            self.assertTrue(page.locator("#methodTabs").evaluate("el => el.hidden"), "Login method tabs must be hidden during PIN setup")
            page.locator("#pin").fill("correct-horse-123")
            page.locator("#pin2").fill("correct-horse-123")
            page.locator("#finish").click()
            page.wait_for_selector("#doneFlow.active")
            paths = page.evaluate("window.__calls.map(x=>x.path)")
            self.assertIn("/api/login/qr/start", paths)
            self.assertIn("/api/login/qr/status", paths)
            self.assertIn("/api/login/finish", paths)
            self.assertEqual(errors, [])
            self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"))
        finally:
            browser.close()
            pw.stop()

    def test_phone_fallback_verifies_code_then_2fa_and_pin(self):
        pw, browser = self._browser()
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(7000)
            page.set_content(prepare_html(), wait_until="domcontentloaded")
            page.wait_for_function("document.querySelector('#qrImage').hidden===false")
            page.locator("#tabPhone").click()
            page.wait_for_function("window.__calls.some(x=>x.path==='/api/login/qr/cancel')")
            page.locator("#phone").fill("+998901234567")
            page.locator("#sendCode").click()
            page.wait_for_function("window.__calls.some(x=>x.path==='/api/login/start')")
            page.locator("#code").fill("12345")
            page.locator("#verifyCode").click()
            page.wait_for_selector("#passwordFlow.active")
            page.locator("#password").fill("example-2fa-password")
            page.locator("#verifyPassword").click()
            page.wait_for_selector("#pinFlow.active")
            page.locator("#pin").fill("correct-horse-123")
            page.locator("#pin2").fill("correct-horse-123")
            page.locator("#finish").click()
            page.wait_for_selector("#doneFlow.active")
            paths = page.evaluate("window.__calls.map(x=>x.path)")
            self.assertIn("/api/login/qr/cancel", paths)
            for expected in ("/api/login/qr/start", "/api/login/start", "/api/login/verify-code",
                             "/api/login/verify-password", "/api/login/finish"):
                self.assertIn(expected, paths)
            self.assertEqual(errors, [])
        finally:
            browser.close()
            pw.stop()

    def test_qr_login_with_telegram_2fa_finishes_securely(self):
        pw, browser = self._browser()
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(7000)
            page.set_content(prepare_html(qr_status='password_required'), wait_until="domcontentloaded")
            page.wait_for_selector("#passwordFlow.active")
            self.assertTrue(page.locator("#methodTabs").evaluate("el => el.hidden"))
            page.locator("#password").fill("example-2fa-password")
            page.locator("#verifyPassword").click()
            page.wait_for_selector("#pinFlow.active")
            page.locator("#pin").fill("correct-horse-123")
            page.locator("#pin2").fill("correct-horse-123")
            page.locator("#finish").click()
            page.wait_for_selector("#doneFlow.active")
            paths = page.evaluate("window.__calls.map(x=>x.path)")
            self.assertIn("/api/login/qr/status", paths)
            self.assertIn("/api/login/verify-password", paths)
            self.assertIn("/api/login/finish", paths)
            self.assertEqual(errors, [])
            for width, height in ((320, 720), (360, 800), (390, 844), (430, 900), (768, 1024)):
                page.set_viewport_size({"width": width, "height": height})
                self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"),
                                 f"horizontal overflow at {width}px")
        finally:
            browser.close()
            pw.stop()

    def test_qr_expiry_refresh_replaces_image_and_resumes_polling(self):
        pw, browser = self._browser()
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(7000)
            page.set_content(prepare_html(qr_status='expired'), wait_until="domcontentloaded")
            page.wait_for_function("document.querySelector('#qrImage').hidden===false")
            page.wait_for_function("document.querySelector('#refreshQr').hidden===false")
            page.locator("#refreshQr").click()
            page.wait_for_function("window.__calls.some(x=>x.path==='/api/login/qr/refresh')")
            page.wait_for_function("document.querySelector('#refreshQr').hidden===true")
            self.assertTrue(page.locator("#qrImage").get_attribute("src").startswith("data:image/svg+xml;base64,"))
            self.assertEqual(errors, [])
        finally:
            browser.close()
            pw.stop()


if __name__ == "__main__":
    unittest.main()
