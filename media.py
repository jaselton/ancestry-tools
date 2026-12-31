"""Offline media gallery and optional, unverified OCR for private archives."""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import unquote
from zipfile import ZipFile

MAX_FILE = 128 * 1024**2
MAX_TOTAL = 512 * 1024**2
MAX_PAGES = 250
TYPES = {
    'image': {'jpg', 'jpeg', 'png', 'webp', 'gif', 'tiff', 'tif'},
    'audio': {'wav', 'ogg', 'mp3', 'm4a'},
    'video': {'mov', 'mp4', 'webm'},
    'document': {'pdf'},
}


def kind_of(ext, head):
    signatures = {
        'jpg': (b'\xff\xd8\xff',), 'png': (b'\x89PNG\r\n\x1a\n',),
        'gif': (b'GIF87a', b'GIF89a'), 'tif': (b'II*\0', b'MM\0*'),
        'pdf': (b'%PDF-',), 'ogg': (b'OggS',), 'webm': (b'\x1aE\xdf\xa3',),
        'mp3': (b'ID3', b'\xff\xfb', b'\xff\xf3', b'\xff\xf2'),
    }
    key = {'jpeg': 'jpg', 'tiff': 'tif'}.get(ext, ext)
    ok = key in signatures and head.startswith(signatures[key])
    if ext in ('wav', 'webp'):
        ok = head.startswith(b'RIFF') and head[8:12] == (b'WAVE' if ext == 'wav' else b'WEBP')
    if ext in ('mov', 'mp4', 'm4a'):
        ok = head[4:8] == b'ftyp'
    return next((kind for kind, group in TYPES.items() if ok and ext in group), None)


def references(raw, names):
    result = {}
    owner = ''
    for line in raw.decode('utf-8-sig').splitlines():
        if line.startswith('0 '):
            owner = line.split()[1] if len(line.split()) > 1 else ''
        match = re.fullmatch(r'\d+ FILE (.+)', line)
        if match:
            ref = match[1]
            name = ref if ref in names else unquote(ref)
            result.setdefault(name, set()).add(owner)
    return result


def validate_tools(lang):
    if not re.fullmatch(r'[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*', lang):
        raise ValueError('Invalid OCR language selection')
    if not shutil.which('tesseract'):
        raise ValueError('Install Tesseract for OCR or omit --ocr.')
    installed = run(['tesseract', '--list-langs']).splitlines()
    if not set(lang.split('+')) <= set(installed):
        raise ValueError('Missing language pack. Check tesseract --list-langs.')


def run(cmd):
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          stdin=subprocess.DEVNULL, timeout=90,
                          env={**os.environ, 'LC_ALL': 'C', 'OMP_THREAD_LIMIT': '1'}
                          ).stdout.decode('utf-8', errors='replace')


def pages(source, remaining):
    if source.suffix == '.pdf':
        if not all(shutil.which(x) for x in ('pdfinfo', 'pdftoppm')):
            raise ValueError('PDF OCR requires Poppler.')
        count = re.search(r'(?m)^Pages:\s+(\d+)', run(['pdfinfo', str(source)]))
        if not count:
            raise ValueError('PDF page count unavailable.')
        total = int(count[1])
        if total > remaining:
            raise ValueError('PDF exceeds remaining OCR page budget.')
        for page in range(1, total+1):
            prefix = source.with_name(f'{source.stem}-p{page}')
            run(['pdftoppm', '-f', str(page), '-l', str(page), '-singlefile',
                 '-scale-to', '2600', '-png', str(source), str(prefix)])
            yield prefix.with_suffix('.png')
    elif source.suffix in ('.tif', '.tiff'):
        try:
            from PIL import Image
        except ImportError:
            raise ValueError('TIFF page previews require Pillow.')
        with Image.open(source) as im:
            if im.n_frames > remaining:
                raise ValueError('TIFF exceeds remaining OCR page budget.')
            for index in range(im.n_frames):
                im.seek(index)
                if im.width * im.height > 50000000:
                    raise ValueError('TIFF frame too large.')
                target = source.with_name(f'{source.stem}-p{index+1}.png')
                frame = im.convert('RGB')
                frame.thumbnail((3000, 3000))
                frame.save(target)
                yield target
    else:
        yield source


def collect(dest, inputs, lang):
    folder = dest/'media'
    folder.mkdir(mode=0o700)
    items, used, remaining = [], 0, MAX_PAGES
    for index, (name, owners, size, opener) in enumerate(inputs, 1):
        item = dict(name=name, records=sorted(owners), size=size, pages=[])
        items.append(item)
        ext = Path(name).suffix.lower().lstrip('.')
        if not any(ext in group for group in TYPES.values()):
            item['status'] = 'Unsupported format'
            continue
        if size > MAX_FILE or used + size > MAX_TOTAL:
            item['status'] = 'Extraction limit exceeded'
            continue
        with opener() as src:
            head = src.read(32)
            kind = kind_of(ext, head)
            if not kind:
                item['status'] = 'Unrecognized file header'
                continue
            path = folder/f'asset-{index:05d}.{ext}'
            digest = hashlib.sha256()
            written = 0
            with path.open('xb') as out:
                chunk = head
                while chunk:
                    written += len(chunk)
                    if written > size:
                        raise ValueError('Media size mismatch')
                    out.write(chunk)
                    digest.update(chunk)
                    chunk = src.read(1024**2)
            if written != size:
                raise ValueError('Media size mismatch')
        used += size
        item.update(kind=kind, file=path.name, sha256=digest.hexdigest(), status='Extracted')
        tiff = ext in ('tif','tiff')
        if (not lang and not tiff) or kind not in ('image', 'document'):
            continue
        if lang:
            item['language'] = lang
        if remaining <= 0:
            item['status'] = 'OCR page limit reached'
            continue
        try:
            for n, page in enumerate(pages(path, remaining), 1):
                remaining -= 1
                if not lang:
                    item['pages'].append(dict(number=n, preview=page.name))
                    continue
                text = run(['tesseract', str(page), 'stdout', '-l', lang]).strip()
                txt = folder/f'{path.stem}-p{n}.txt'
                txt.write_text(text + '\n', encoding='utf-8')
                item['pages'].append(dict(number=n, preview=page.name, transcript=txt.name, text=text))
            item['status'] = 'OCR unverified' if lang else 'Preview available'
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            item['status'] = str(error) if type(error) is ValueError else 'Processing incomplete. Check original.'
    (dest/'media.json').write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding='utf-8')
    return items


def from_zip(path, dest, raw, lang):
    with ZipFile(path) as archive:
        trees = [x for x in archive.infolist() if x.filename.lower().endswith(('.ged','.gedcom'))]
        if len(trees) != 1 or trees[0].file_size != len(raw) or archive.read(trees[0]) != raw:
            raise ValueError('Archive tree changed')
        refs = references(raw, set(archive.namelist()))
        inputs = ((x.filename, refs.get(x.filename, set()), x.file_size, lambda x=x: archive.open(x))
                  for x in archive.infolist() if not x.is_dir() and x != trees[0])
        items = collect(dest, inputs, lang)
        gallery(dest, items, True)


def options(parser):
    parser.add_argument('--ocr', action='store_true', help='Extract media and run local OCR')
    parser.add_argument('--lang', default='eng', help='Tesseract languages, e.g. eng+fra')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('files', nargs='+', type=Path)
    options(parser)
    args = parser.parse_args()
    dest = args.output.resolve()
    if Path(__file__).resolve().parent in dest.parents:
        parser.error('Choose a fresh folder outside this checkout.')
    if args.ocr:
        validate_tools(args.lang)
    if not all(p.is_file() for p in args.files):
        parser.error('Expected local files.')
    dest.mkdir(parents=True, mode=0o700, exist_ok=False)
    items = collect(dest, ((p.name, [], p.stat().st_size, lambda p=p: p.open('rb'))
                           for p in args.files), args.lang if args.ocr else None)
    gallery(dest, items, False)


def gallery(dest, items, linked):
    esc = html.escape
    cards = []
    for item in items:
        kind = item.get('kind', 'skipped')
        title = esc(item['name'])
        refs = esc(' · '.join(item['records']) or 'No record reference')
        body = ''
        if 'file' in item:
            url = 'media/' + item['file']
            body = f'<a href="{url}" download>Save original</a>'
            if kind == 'document':
                body += f' · <a href="{url}" target="_blank" rel="noopener noreferrer">View PDF</a>'
            if kind in ('audio','video'):
                body += f'<{kind} controls preload="none" src="{url}"></{kind}>'
            if kind == 'image' and not item['pages']:
                if url.endswith(('.tiff','.tif')):
                    body += '<p>Open the saved original to view this TIFF.</p>'
                else:
                    body += f'<button class="zoom"><img loading="lazy" src="{url}" alt="{title}"></button>'
            for page in item['pages']:
                label = ' · Unverified OCR' if 'text' in page else ''
                body += (f'<section><h3>Page {page["number"]}{label}</h3>'
                         f'<button class="zoom"><img loading="lazy" src="media/{page["preview"]}" alt="Enlarge page {page["number"]}"></button>')
                if 'text' in page:
                    body += (f'<pre>{esc(page["text"]) or "No text detected."}</pre>'
                             f'<a href="media/{page["transcript"]}" download>Save page text</a>')
                body += '</section>'
        cards.append(f'<article data-kind="{kind}"><small>{refs}</small><h2>{title}</h2>'
                     f'<p>{esc(item["status"])} · {item["size"]:,} bytes</p>{body}</article>')
    back = '<a href="index.html">← Lineage review</a>' if linked else ''
    page = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>Archive media</title><style>
body{margin:4vh auto;padding:0 4%;max-width:1000px;background:#f4f2ea;color:#16382f;font:17px/1.5 system-ui}
a{color:#185f54}h1,h2,h3{font-family:Georgia,serif;margin:.35em 0}h1{font-size:2.4em}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:18px;align-items:start}
article{background:white;border-top:4px solid #528379;padding:20px;overflow-wrap:anywhere;min-width:0}
input,select,button{font:inherit;padding:8px;border:1px solid #528379;border-radius:5px;max-width:100%;box-sizing:border-box}
button{cursor:pointer}input{width:28em}img,video,audio,.zoom{display:block;width:100%}
.zoom{padding:0;border:0;margin-top:1em;cursor:zoom-in}article img{max-height:440px;object-fit:contain}
pre{white-space:pre-wrap;font:1em/1.6 Georgia;max-height:24em;overflow:auto;background:#faf9f5;padding:12px}
dialog{max-width:94vw;width:1100px;max-height:90vh;padding:10px}dialog::backdrop{background:#071a19dd}
nav{position:sticky;top:0;background:white;padding:6px}dialog div{overflow:auto;max-height:76vh}
</style>""" + back + """<h1>Archive media</h1><p>Private local copy · Select a scan to enlarge it.
Compare every machine reading with the original before citing it.</p>
<input type="search" aria-label="Search media" placeholder="Search files, record IDs or OCR text">
<select aria-label="Format"><option value="">All formats</option><option>image</option><option>document</option>
<option>audio</option><option>video</option><option>skipped</option></select>
<p id="total" aria-live="polite"></p><main>""" + ''.join(cards) + """</main>
<dialog aria-label="Scan viewer"><nav><button id="close">Close</button>
<button id="more">Zoom in</button> <button id="less">Zoom out</button></nav><div><img alt="Enlarged scan"></div></dialog>
<script>
const el=s=>document.querySelector(s), d=el('dialog'), img=el('dialog img'), q=el('input'), kind=el('select');
let scale=100;
function resize(n){scale=Math.min(500,Math.max(50,n));img.style.width=scale+'%'}
for(const b of document.querySelectorAll('.zoom')) b.onclick=()=>{
 img.src=b.querySelector('img').src;resize(100);d.showModal();el('dialog div').scrollTo(0,0)};
el('#close').onclick=()=>d.close();el('#more').onclick=()=>resize(scale+50);el('#less').onclick=()=>resize(scale-50);
function filter(){
 let count=0;
 for(const c of document.querySelectorAll('article')){
 const term=q.value.trim().toLowerCase();
 const meta=c.querySelector('small').textContent+' '+c.querySelector('h2').textContent;
 const all=meta.toLowerCase().includes(term);
 let hits=0;
 for(const page of c.querySelectorAll('section')){
  page.hidden=!all&&!page.textContent.toLowerCase().includes(term);
  if(!page.hidden)hits++;
 }
 c.hidden=(kind.value && c.dataset.kind!==kind.value)||(!all&&!hits);
 if(!c.hidden)count++;
 }
 el('#total').textContent=count+' of '+document.querySelectorAll('article').length+' files';
}
q.oninput=kind.onchange=filter;filter();
</script></html>"""
    (dest/('gallery.html' if linked else 'index.html')).write_text(page, encoding='utf-8')


if __name__ == '__main__':
    main()
