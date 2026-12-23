from __future__ import annotations
import csv
import unittest
from pathlib import Path
from app.campaigns import auto_subscribe_policy


def policy_oracle(row: dict[str, str]) -> str:
    """Independent decision table for the documented Auto-obuna contract."""
    auto = row['AutoObuna'] == 'True'
    connected = row['AkkauntUlangan'] == 'True'
    campaign = row['KampaniyaHolati']
    slot = row['BoshJoy'] == 'True'
    retention = row['SaqlanishOchiq'] == 'True'
    member = row['TelegramAzolik']
    rejoin = row['QaytaQoshilish'] == 'True'
    error = row['TelegramXatosi']
    premium = row['Premium'] == 'True'
    admin = row['Admin'] == 'True'
    if premium or admin:
        return 'bypass'
    if campaign not in ('active', 'retaining') or not slot or not retention:
        return 'no_gate'
    if member == 'member':
        return 'already_member'
    if member == 'unknown':
        return 'verify_membership'
    if not auto:
        return 'manual_rejoin' if rejoin else 'manual_gate'
    if not connected:
        return 'manual_rejoin' if rejoin else 'manual_gate'
    if error in ('banned', 'private', 'UserBannedInChannelError', 'ChannelPrivateError', 'ChatWriteForbiddenError', 'ChannelInvalidError', 'account_revoked', 'invalid_target'):
        return 'manual_rejoin_blocked' if rejoin else 'manual_gate_blocked'
    if error:
        return 'retry_auto'
    return 'auto_rejoin' if rejoin else 'auto_join'


class AutoSubscribePolicy1000Tests(unittest.TestCase):
    def test_all_one_thousand_cases_execute_production_policy_function_and_independent_oracle(self):
        path = Path(__file__).resolve().parents[1] / 'reports' / 'V19_AUTO_SUB_POLICY_1000_CASES.csv'
        with path.open('r', encoding='utf-8-sig', newline='') as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1000)
        self.assertEqual(len({row['CaseID'] for row in rows}), 1000)
        policy_columns = ('AutoObuna', 'AkkauntUlangan', 'KampaniyaHolati', 'BoshJoy', 'SaqlanishOchiq', 'TelegramAzolik', 'QaytaQoshilish', 'TelegramXatosi', 'Premium', 'Admin')
        self.assertEqual(len({tuple(row[key] for key in policy_columns) for row in rows}), 1000)
        for row in rows:
            with self.subTest(case=row['CaseID']):
                expected = policy_oracle(row)
                self.assertEqual(row['KutilganQaror'], expected)
                actual = auto_subscribe_policy(
                    auto_subscribe=row['AutoObuna'] == 'True',
                    account_connected=row['AkkauntUlangan'] == 'True',
                    campaign_status=row['KampaniyaHolati'],
                    slot_available=row['BoshJoy'] == 'True',
                    retention_open=row['SaqlanishOchiq'] == 'True',
                    membership=row['TelegramAzolik'],
                    is_rejoin=row['QaytaQoshilish'] == 'True',
                    telegram_error=row['TelegramXatosi'] or None,
                    premium=row['Premium'] == 'True',
                    admin=row['Admin'] == 'True',
                )
                self.assertEqual(actual, expected)


if __name__ == '__main__':
    unittest.main()
