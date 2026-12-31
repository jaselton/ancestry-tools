import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from audit import audit, dashboard
from review import prepare, read_tree

ROOT = Path(__file__).resolve().parent
TREE = (ROOT/'example.ged').read_text()


class Workshop(unittest.TestCase):
    def setUp(self):
        self.book = json.loads((ROOT/'workshop.json').read_text())['links']
        self.entry = next(iter(self.book.values()))
        self.item = self.entry['evidence'][0]

    def rows(self):
        return audit(TREE, self.book)

    def link(self):
        return next(r for r in self.rows() if 'relationship' in r)

    def test_review_gates(self):
        for review, access, expected in [('unclear','open',0), ('verified','restricted',0),
                                         ('pending','restricted',0), ('verified','open',1)]:
            self.item.update(review=review, access=access)
            self.assertEqual(self.link()['supporting_origins'], expected)
        del self.item['review']
        self.assertEqual(self.link()['supporting_origins'], 0)

    def test_uncertainty_blocks_copy(self):
        self.entry['evidence'].append(dict(self.item, review='verified', access='open'))
        self.assertEqual(self.link()['supporting_origins'], 0)
        self.item['position'] = 'opposes'
        self.assertEqual(self.link()['priority'], 1)

    def test_invalid_fields(self):
        for bad in [dict(review='approved'),dict(access='public'),dict(literal='')]:
            with self.assertRaises(ValueError):
                audit(TREE, {next(iter(self.book)): dict(evidence=[dict(self.item, **bad)])})
        del self.item['page']
        with self.assertRaises(ValueError):
            self.rows()

    def test_miss_and_retry(self):
        self.entry['attempts'][1]['query'] = '  ALEX   sample '
        self.assertEqual(sum(r['finding']=='Incomplete search' for r in self.rows()),2)
        self.assertTrue(any(r['finding']=='Repeated search scope' for r in self.rows()))
        self.entry['attempts'][0]['coverage'] = 'complete'
        self.assertEqual(sum(r['finding']=='Incomplete search' for r in self.rows()),1)
        self.assertEqual(self.link()['supporting_origins'],0)

    def test_proof_and_privacy(self):
        packets, counts = prepare(self.rows())
        self.assertIn('Possible duplicate identity', packets[0]['issues'])
        self.assertIn('Manual review required', packets[0]['issues'])
        self.assertEqual(counts['manual_reviews'],1)
        self.assertNotIn('Harbor', json.dumps(counts))
        self.assertNotIn('@', json.dumps(counts))

    def test_escape_and_timeline(self):
        self.item['literal'] = '<script>bad()</script>'
        rows = self.rows()
        prepare(rows)
        html = dashboard(rows)
        self.assertNotIn(self.item['literal'],html)
        self.assertIn('data-person="@P@"',html)
        self.assertIn('Proof checklist',html)
        self.assertEqual(self.link()['timeline'][0],(1800,'@P@','Birth'))

    def test_inventory(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'sample.gdz'
            text = TREE + '0 @M@ OBJE\n1 FILE a.jpg\n1 FILE missing.jpg\n'
            with ZipFile(path,'w') as z:
                z.writestr('gedcom.ged',text)
                z.writestr('a.jpg',b'never opened')
            raw, meta = read_tree(path)
            self.assertEqual(raw,text.encode())
            self.assertEqual(meta['missing'],['missing.jpg'])
            self.assertEqual(list(Path(root).iterdir()),[path])

    def test_bad_archives(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'sample.gedzip'
            for bad in ['../a','/abs','D:/media','two.ged','GEDCOM.GED','a\\b']:
                with ZipFile(path,'w') as z:
                    z.writestr('gedcom.ged',TREE)
                    z.writestr(bad,'bad')
                with self.assertRaises(ValueError):
                    read_tree(path)
