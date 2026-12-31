import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from audit import audit, dashboard

ROOT = Path(__file__).resolve().parent
DATA = (ROOT / 'demo.ged').read_text()
KEY = '@F1@/@I2@/@I1@'


class Review(unittest.TestCase):
    def setUp(self):
        self.book = json.loads((ROOT / 'demo.json').read_text())['links']

    def test_dates(self):
        self.assertEqual([r['priority'] for r in audit(DATA)], [1, 1, 1])

    def test_lead_is_not_support(self):
        row = next(r for r in audit(DATA) if 'leads' in r)
        self.assertEqual(row['leads'], ['@S1@ 3'])
        self.assertEqual(row['supporting_origins'], 0)

    def test_copies(self):
        self.assertEqual(next(r['supporting_origins'] for r in audit(DATA, self.book) if 'leads' in r), 1)

    def test_conflict_wins(self):
        item = dict(origin='second', citation='file 2', position='supports')
        self.book[KEY]['evidence'].append(item)
        self.assertTrue(all(r['priority'] == 1 for r in audit(DATA, self.book)))
        self.assertEqual(audit(DATA.replace('1870', '1890'), self.book)[-1]['priority'], 4)
        item['position'] = 'opposes'
        self.assertTrue(all(r['priority'] == 1 for r in audit(DATA, self.book)))

    def test_adoption_and_uncertainty(self):
        for data in (DATA.replace('PEDI birth', 'PEDI adopted'), DATA.replace('DATE 1870', 'DATE ABT 1870')):
            self.assertEqual(len(audit(data)), 2)

    def test_bad_ids(self):
        with self.assertRaises(ValueError):
            audit(DATA, {'unknown': {}})
        with self.assertRaises(ValueError):
            audit(DATA + '0 @I1@ INDI')

    def test_duplicate_keys(self):
        from audit import unique_fields
        with self.assertRaises(ValueError):
            json.loads('{"a":1,"a":2}', object_pairs_hook=unique_fields)

    def test_escape(self):
        self.book[KEY]['argument'] = '<script>alert(1)</script>'
        self.assertNotIn('<script>alert', dashboard(audit(DATA, self.book)))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'review'
            tree = Path(tmp) / 'tree.ged'
            tree.write_text(DATA)
            cmd = [sys.executable, str(ROOT/'audit.py'), str(tree), str(dest), '--ledger', str(ROOT/'demo.json')]
            def run():
                return subprocess.run(cmd, capture_output=True).returncode
            self.assertEqual(run(), 0)
            self.assertEqual(tree.read_text(), DATA)
            self.assertTrue((dest/'index.html').exists())
            self.assertNotEqual(run(), 0)
            tree.write_text(DATA + '\n')
            cmd[3] += '-new'
            self.assertNotEqual(run(), 0)
            self.assertFalse(Path(cmd[3]).exists())
