from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ReleaseVersionTests(unittest.TestCase):
    def test_release_version_is_consistent(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        main = (ROOT / "app/main.py").read_text(encoding="utf-8")
        html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
        self.assertEqual(version, "26.0.0")
        self.assertIn("version='26.0.0'", main)
        self.assertIn("V26.0 · VIDEO-BASED", html)

if __name__ == "__main__":
    unittest.main()
