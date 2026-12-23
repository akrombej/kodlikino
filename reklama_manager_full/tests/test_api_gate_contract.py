from __future__ import annotations
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'app/main.py').read_text(encoding='utf-8')
TREE = ast.parse(SOURCE)
CURRENT_USER = next(
    node for node in TREE.body
    if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) and node.name == 'current_user'
)
CURRENT_USER_SOURCE = ast.get_source_segment(SOURCE, CURRENT_USER) or ''


class MandatoryGateApiContractTests(unittest.TestCase):
    def test_campaign_management_endpoints_are_not_gate_setup_exemptions(self):
        self.assertNotIn("path.startswith('/api/subscriber-campaigns/')", CURRENT_USER_SOURCE)
        self.assertNotIn("'/api/subscriber-campaigns'", CURRENT_USER_SOURCE)
        self.assertIn('is_gate_setup_path = path in gate_management_paths', CURRENT_USER_SOURCE)
        self.assertIn('if not (is_admin or is_premium or is_gate_setup_path):', CURRENT_USER_SOURCE)
        self.assertIn("'auto_subscribe': bool(auto_sub_settings.get('auto_subscribe'))", CURRENT_USER_SOURCE)
        self.assertIn("'account_connected': account_connected", CURRENT_USER_SOURCE)

    def test_only_gate_setup_and_identity_paths_remain_exempt(self):
        for required in (
            "'/api/me'", "'/api/auto-subscribe'", "'/api/mandatory-gate/check'", "'/api/connect-ticket'",
        ):
            self.assertIn(required, CURRENT_USER_SOURCE)
        self.assertNotIn("'/api/subscriber-campaigns'", CURRENT_USER_SOURCE)

    def test_enabling_auto_subscribe_runs_restore_queue_immediately(self):
        route = next(
            node for node in TREE.body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == 'auto_subscribe_put'
        )
        route_source = ast.get_source_segment(SOURCE, route) or ''
        self.assertIn('if data.auto_subscribe is True:', route_source)
        self.assertIn('await campaign_service.process_auto_subscribe_queue', route_source)


if __name__ == '__main__':
    unittest.main()
