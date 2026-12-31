import json
from pathlib import Path
import unittest

from audit import audit, dashboard

ROOT = Path(__file__).resolve().parent
DATA = (ROOT / 'example.ged').read_text()
KEY = '@F@/@C@/@P@'


class Correlation(unittest.TestCase):
    def setUp(self):
        self.book = json.loads((ROOT / 'example.json').read_text())['links']
        self.items = self.book[KEY]['dna']

    def test_triangle_and_inclusive_bounds(self):
        rows = audit(DATA, self.book)
        pairs = [r for r in rows if 'comparison' in r]
        self.assertEqual([r['priority'] for r in pairs], [1, 2, 2])
        self.assertEqual([r['common_matches'] for r in pairs], [['C'], ['B'], ['A']])
        self.assertEqual(next(r for r in rows if 'relationship' in r)['priority'], 1)

    def test_no_support_or_false_triangle(self):
        self.items[0].update(cm=0, range_cm=[0, 30])
        rows = audit(DATA, self.book)
        self.assertEqual(next(r for r in rows if 'relationship' in r)['supporting_origins'], 0)
        self.assertFalse(any(r['common_matches'] for r in rows
                             if 'comparison' in r and r['comparison']['cm']))

    def test_invalid_measurements(self):
        for patch in [dict(cm=-1), dict(cm=True), dict(cm=float('nan')),
                      dict(range_cm=[80, 10]), dict(reference=''), dict(kits=['A','a']),
                      dict(kits=['c','A']), dict(sequence='AC')]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                audit(DATA, {KEY: {'dna': [dict(self.items[0], **patch), *self.items[1:]]}})

    def test_aliases_only_one_pair(self):
        data = DATA.replace('1 NAME ALEX /SAMPLE/', '1 NAME Álex /Sample/\n1 NAME Alex /Sample/')
        matches = [r for r in audit(data) if 'signals' in r]
        self.assertEqual(len(matches), 1)
        self.assertEqual(len(matches[0]['signals']), 3)
        self.assertNotIn('Sample', dashboard(matches))

    def test_no_name_only_or_date_only(self):
        for data in (DATA.replace('1825', '1824', 1).replace('Imaginary Harbor', 'Elsewhere', 1),
                     DATA.replace('ALEX', 'SAM')):
            self.assertFalse(any('signals' in r for r in audit(data)))

    def test_sibling_caution(self):
        data = DATA.replace('1 CHIL @C@', '1 CHIL @C@\n1 CHIL @D@').replace('1825','1830',1)
        row = next(r for r in audit(data) if 'signals' in r)
        self.assertIn('Check for siblings or reused names', row['cautions'])
        self.assertIn('Different reported birth years', row['cautions'])

    def test_repeated_search(self):
        tree = DATA.replace('1 CHIL @C@', '1 CHIL @C@\n1 CHIL @D@')
        book = {KEY: {'searches': ['Index   1825 miss']},
                '@F@/@D@/@P@': {'searches': ['index 1825 MISS']}}
        matches = [r for r in audit(tree, book) if r['id'] == 'Search log']
        self.assertEqual(matches[0]['links'], sorted(book))

    def test_scope(self):
        other = DATA.replace('0 TRLR', '0 @Q@ INDI\n0 @G@ FAM\n1 HUSB @Q@\n1 CHIL @D@\n0 TRLR')
        self.book['@G@/@D@/@Q@'] = {'dna': self.items[1:]}
        self.book[KEY]['dna'] = self.items[:1]
        self.assertFalse(any(r.get('common_matches') for r in audit(other, self.book)))

    def test_escape(self):
        self.items[0]['citation'] = '<img src=x>'
        self.assertNotIn('<img', dashboard(audit(DATA, self.book)))
