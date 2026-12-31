import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave
from zipfile import ZipFile

import media
from review import read_tree

ROOT = Path(__file__).resolve().parent


def synthetic_audio():
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as f:
        f.setnchannels(1)
        f.setsampwidth(1)
        f.setframerate(8000)
        f.writeframes(bytes([128])*800)
    return stream.getvalue()


class Media(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root/'demo.gdz'
        self.dest = self.root/'report'
        tree = (ROOT/'example.ged').read_text().replace('0 TRLR',
            '0 @M@ OBJE\n1 FILE folder/test%20sound.wav\n0 TRLR')
        with ZipFile(self.path, 'w') as z:
            z.writestr('gedcom.ged', tree)
            z.writestr('folder/test sound.wav', synthetic_audio())
            z.writestr('other/test sound.wav', synthetic_audio())
            z.writestr('<script>bad.svg', '<svg/>')
            z.writestr('fake.png', '<html>')
        self.raw, self.info = read_tree(self.path)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT/'audit.py'), str(self.path),
                               str(self.dest), *args], capture_output=True)

    def test_inventory_default(self):
        self.assertEqual(self.cli().returncode, 0)
        self.assertFalse((self.dest/'media').exists())
        self.assertFalse((self.dest/'gallery.html').exists())
        self.assertEqual(self.info['missing'], [])

    def test_extract_and_escape(self):
        original = self.path.read_bytes()
        self.assertEqual(self.cli('--media').returncode, 0)
        items = json.loads((self.dest/'media.json').read_text())
        self.assertEqual(items[0]['records'], ['@M@'])
        self.assertEqual(items[1]['records'], [])
        self.assertNotEqual(items[0]['file'], items[1]['file'])
        self.assertEqual((self.dest/'media'/items[0]['file']).read_bytes(), synthetic_audio())
        self.assertEqual(len(list((self.dest/'media').iterdir())), 2)
        self.assertEqual(items[3]['status'], 'Unrecognized file header')
        gallery = (self.dest/'gallery.html').read_text()
        self.assertNotIn('<script>bad', gallery)
        self.assertIn('<audio controls', gallery)
        self.assertEqual(self.path.read_bytes(),original)
        self.assertNotEqual(self.cli('--media').returncode, 0)

    def test_limits(self):
        with patch.object(media,'MAX_TOTAL',len(synthetic_audio())):
            media.from_zip(self.path,self.root,self.raw,None)
        items=json.loads((self.root/'media.json').read_text())
        self.assertEqual(items[1]['status'],'Extraction limit exceeded')

    def test_ocr_escaped(self):
        with patch.object(media,'run',return_value='<script>test</script>'):
            items=media.collect(self.root,[('page.jpg',[],3,lambda:io.BytesIO(b'\xff\xd8\xff'))],'eng')
        media.gallery(self.root,items,False)
        self.assertEqual(items[0]['pages'][0]['number'],1)
        self.assertNotIn('<script>test', (self.root/'index.html').read_text())
        self.assertEqual(items[0]['status'],'OCR unverified')

    def test_failed_ocr_keeps_original(self):
        with patch.object(media,'run',side_effect=subprocess.TimeoutExpired('test',1)):
            items=media.collect(self.root,[('page.jpg',[],3,lambda:io.BytesIO(b'\xff\xd8\xff'))],'eng')
        self.assertIn('incomplete',items[0]['status'])
        self.assertTrue((self.root/'media'/items[0]['file']).exists())
        self.assertEqual(items[0]['pages'],[])

    def test_language_check(self):
        with patch.object(media,'run',return_value='eng\nosd'), patch.object(media.shutil,'which',return_value='tool'):
            media.validate_tools('eng')
            for bad in ('eng+fra','../eng','--help'):
                with self.assertRaises(ValueError):
                    media.validate_tools(bad)

    def test_page_budget(self):
        with patch.object(media.shutil,'which',return_value='tool'), patch.object(media,'run',return_value='Pages: 300'):
            with self.assertRaises(ValueError):
                list(media.pages(Path('sample.pdf'), 250))

    def test_standalone(self):
        audio=self.root/'sample.wav'
        audio.write_bytes(synthetic_audio())
        subprocess.run([sys.executable,str(ROOT/'media.py'),str(self.dest),str(audio)],check=True)
        self.assertTrue((self.dest/'index.html').exists())
        self.assertNotIn('Lineage review',(self.dest/'index.html').read_text())

    def test_multipage_tiff_preview(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest('Optional Pillow missing')
        path = self.root/'synthetic.tif'
        Image.new('L',(8,8),255).save(path, save_all=True, append_images=[Image.new('L',(8,8),0)])
        items = media.collect(self.root,[(path.name,[],path.stat().st_size,lambda:path.open('rb'))],None)
        self.assertEqual([p['number'] for p in items[0]['pages']], [1,2])
        self.assertTrue(all('text' not in p for p in items[0]['pages']))
        media.gallery(self.root,items,False)
        self.assertIn('Page 2', (self.root/'index.html').read_text())
