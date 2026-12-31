import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from timemachine import story, render

ROOT = Path(__file__).resolve().parent
TREE = (ROOT/'voyage.ged').read_bytes()
CONFIG = json.loads((ROOT/'voyage.json').read_text())
SINGLE = b"""0 @X@ INDI
1 NAME Hidden /Name/
1 BIRT
2 DATE 1 JAN 1801
2 PLAC Private
3 MAP
4 LATI S30.2
4 LONG W71.1
1 DEAT
2 DATE 1870
"""


class Timeline(unittest.TestCase):
    def test_fiction(self):
        result = story(TREE, CONFIG, True)
        self.assertTrue(result['fictional'])
        self.assertEqual([e['year'] for e in result['events']], [1500,1599,1698,1797,1839,1896,2000])
        self.assertEqual(result['events'][0]['depth'],15)
        self.assertEqual(result['events'][3]['group'],result['events'][4]['group'])

    def test_aliases(self):
        data = story(SINGLE, {'root':'@X@'})
        self.assertEqual(data['events'][0]['xy'],[-30,-71])
        page = render(data)
        for value in ('Hidden Name','Private</script>', 'S30.2','@X@','"place": "Private"'):
            self.assertNotIn(value,page)

    def test_living_and_undated(self):
        for change in [b'ABT 1870',b'2999',b'']:
            with self.assertRaises(ValueError):
                story(SINGLE.replace(b'1870',change),{'root':'@X@'},True)

    def test_unrelated_and_cycles(self):
        combined = TREE + SINGLE + b'0 @F0@ FAM\n1 CHIL @I0@\n1 HUSB @I15@\n'
        self.assertEqual(story(combined,CONFIG),story(TREE,CONFIG))

    def test_skip_uncertain_and_unknown(self):
        for change in [TREE.replace(b'1500',b'ABT 1500'),TREE.replace(b'Linden Sound',b'Unknown')]:
            self.assertEqual(len(story(change,CONFIG)['events']),6)

    def test_bad_coordinates(self):
        for value in ([91,10],[33,float('nan')],[False,10]):
            with self.assertRaises(ValueError):
                story(SINGLE,{'root':'@X@','places':{'Private':value}})

    def test_inline_data_escaped(self):
        data = story(SINGLE.replace(b'Hidden',b'</script><script>bad()'),{'root':'@X@'},True)
        self.assertNotIn('</script><script>bad()',render(data))

    def test_cli_and_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)/'map'
            source = Path(tmp)/'sample.gdz'
            with ZipFile(source,'w') as z:
                z.writestr('gedcom.ged',TREE)
            cmd=[sys.executable, str(ROOT/'timemachine.py'), str(source), str(ROOT/'voyage.json'), str(dest)]
            subprocess.run(cmd,check=True,capture_output=True)
            self.assertNotIn('June Vale',(dest/'index.html').read_text())
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            report=Path(tmp)/'report'
            subprocess.run([sys.executable,str(ROOT/'audit.py'),str(source),str(report),'--timeline',
                            str(ROOT/'voyage.json')],check=True,capture_output=True)
            self.assertEqual((dest/'index.html').read_bytes(),(report/'timeline.html').read_bytes())
            self.assertIn('timeline.html',(report/'index.html').read_text())
