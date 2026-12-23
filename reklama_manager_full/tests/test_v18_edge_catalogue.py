from __future__ import annotations
import csv
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class V18HistoricalCatalogueTests(unittest.TestCase):
    def test_v18_historical_rules_catalogue_is_preserved_as_reference_only(self):
        path = ROOT / 'reports' / 'V18_AUTO_SUB_RETENTION_1000_EDGE_CASES.csv'
        with path.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 1000)
        self.assertEqual(len({row['CaseID'] for row in rows}), 1000)
        self.assertTrue(all(row['Vaziyat'] and row['Kutilgan natija'] for row in rows))
        self.assertTrue(all(row['Tekshiruv holati'].startswith('Qoidalar matritsasi') for row in rows))  # Historical V18 data, not an executed test suite.


if __name__ == '__main__':
    unittest.main()
