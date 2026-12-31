import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from dna import read_kit, scan, triangulate

HEADER = 'kit1,kit2,build,chrom,start,end\n'
PAIRS = 'B,A,37,1,1,70\nC,A,37,1,20,90\nB,C,37,1,30,80\n'


def kit(*calls):
    return {(1, i*10): ('m'+str(i), call) for i, call in enumerate(calls, 1)}


class DNA(unittest.TestCase):
    def test_ibs(self):
        counts, runs = scan([kit('AA','AC','TT'), kit('AA','CC','AA')], 2, 11, 10)
        self.assertEqual(counts, dict(compared=3, IBS0=1, IBS1=1, IBS2=1))
        self.assertEqual(runs, [dict(chrom=1,start=10,end=20,snps=2)])

    def test_no_bridge(self):
        for middle in [('m2',''), ('different','AA'), ('m2','CC')]:
            a = kit('AA','AA','AA')
            b = dict(a)
            b[1,20] = middle
            self.assertFalse(scan([a,b], 2, 1, 10)[1])
        del b[1,20]
        self.assertFalse(scan([a,b], 2, 1, 10)[1])
        b[2,30] = a[2,30] = ('x','AA')
        del b[1,30]
        self.assertFalse(scan([a,b], 2, 1, 100)[1])

    def test_common_allele_required(self):
        self.assertFalse(scan([kit('AC'),kit('CG'),kit('AG')],1,1,1)[1])
        self.assertTrue(scan([kit('AC'),kit('CG'),kit('CC')],1,1,1)[1])

    def test_triangle(self):
        hits = triangulate(io.StringIO(HEADER+PAIRS*2), '37', 41)
        self.assertEqual(hits,[dict(kits=list('ABC'), chrom=1, start=30,end=70)])
        self.assertFalse(triangulate(io.StringIO(HEADER+PAIRS), '37', 42))

    def test_two_edges_or_disjoint(self):
        for text in [PAIRS.split('B,C')[0], PAIRS.replace('1,30','2,30'),
                     PAIRS.replace('1,30','1,71')]:
            self.assertFalse(triangulate(io.StringIO(HEADER+text), '37', 1))

    def test_invalid_segments(self):
        for text in ['A,A,37,1,1,2', 'A,B,38,1,1,2', 'A,B,37,1,80,70',
                     'A,B,37,23,1,2', 'A,B,37,1,1']:
            with self.assertRaises(ValueError):
                triangulate(io.StringIO(HEADER+PAIRS+text), '37', 1)

    def test_formats_and_build(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'input'
            path.write_text('# build 37\nrsid,chromosome,position,genotype\nx,1,10,CA\ny,2,11,--\nz,X,12,AA')
            calls, qc = read_kit(path,'37')
            self.assertEqual(calls[1,10], ('x','AC'))
            self.assertEqual(qc['excluded'], 1)
            self.assertEqual(qc['uncalled_or_non_snp'], 1)
            with self.assertRaises(ValueError):
                read_kit(path,'38')
            path.write_text('x\t1\t10\tA\tC\n')
            self.assertEqual(read_kit(path,'37')[0][1,10], ('x','AC'))
            path.write_text('x,1,10,AC\ny,1,10,CA')
            with self.assertRaises(ValueError):
                read_kit(path,'37')

    def test_private_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = [Path(temp)/('private-'+c) for c in 'abc']
            for p, call in zip(paths,['AG','AA','AC']):
                p.write_text('hidden_marker,1,10,'+call)
            dest = Path(temp)/'output'
            cmd = [sys.executable, str(Path(__file__).with_name('dna.py')), str(dest),
                   '--build','37','--min-bp','1','--min-snps','1','--raw',*map(str,paths)]
            subprocess.run(cmd, check=True)
            for p in dest.iterdir():
                for word in ('private-a','hidden_marker','"AG"'):
                    self.assertNotIn(word,p.read_text())
                self.assertEqual(p.stat().st_mode & 0o077, 0)
            self.assertEqual(json.loads((dest/'review.json').read_text())[-1]['runs'][0]['snps'],1)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
