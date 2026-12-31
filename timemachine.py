"""Build a standalone offline map of recorded ancestral places."""
import argparse
import base64
from datetime import date
from collections import Counter, defaultdict, deque
import json
import math
import os
from pathlib import Path
import re
import subprocess

from audit import parse, values, children, unique_fields
from review import read_tree

HERE = Path(__file__).resolve().parent
EVENTS = {'BIRT':'Birth', 'DEAT':'Death', 'RESI':'Residence', 'EMIG':'Emigration',
          'IMMI':'Immigration', 'BURI':'Burial', 'CENS':'Census'}
DATE = re.compile(r'(?:(?:\d{1,2} )?(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC) )?(\d{4})')


def year(event):
    dates = values(event, 'DATE')
    m = DATE.fullmatch(dates[0].upper()) if len(dates) == 1 else None
    return int(m[1]) if m else None


def point(pair):
    if not isinstance(pair, list) or len(pair) != 2 or any(
            type(v) not in (int, float) or not math.isfinite(v) or abs(v) > limit
            for v, limit in zip(pair, (90,180))):
        raise ValueError('Expected a latitude and longitude pair')
    return pair


def locate(place, lookup):
    if place[1] in lookup:
        return point(lookup[place[1]])
    maps = children(place, 'MAP')
    if len(maps) != 1:
        return None
    result = []
    for tag, axis in [('LATI','NS'),('LONG','EW')]:
        parts = values(maps[0], tag)
        if len(parts) != 1 or not re.fullmatch(f'[{axis}][0-9]+(?:[.][0-9]+)?', parts[0]):
            return None
        result.append(float(parts[0][1:]) * (1 if parts[0][0] == axis[0] else -1))
    return point(result)


def ancestors(records, root):
    if root not in records or records[root][0] != 'INDI':
        raise ValueError('Select an individual as root')
    links = defaultdict(set)
    for key, node in records.items():
        if node[0] == 'FAM':
            for child in values(node,'CHIL'):
                links[child].add(key)
        elif node[0] == 'INDI':
            links[key].update(values(node,'FAMC'))
    queue = deque([(root,0)])
    seen = {}
    while queue:
        pid, depth = queue.popleft()
        if pid in seen or pid not in records or records[pid][0] != 'INDI':
            continue
        seen[pid] = depth
        for fid in sorted(links[pid]):
            family = records.get(fid)
            if family and family[0] == 'FAM':
                for parent in values(family,'HUSB') + values(family,'WIFE'):
                    queue.append((parent, depth+1))
    return seen


def story(raw, config, details=False):
    records = parse(raw.decode('utf-8-sig'))
    events, skipped = [], Counter()
    for i, (pid, depth) in enumerate(ancestors(records, config['root']).items(),1):
        person = records[pid]
        deaths = children(person,'DEAT')
        if (not deaths or any(d[1].upper() == 'N' for d in deaths)
                or not any(0 < (year(d) or 0) <= date.today().year for d in deaths)):
            skipped['without_dated_death'] += 1
            continue
        alias = f'Ancestor {i}' if depth else 'Root'
        name = (values(person,'NAME') or [alias])[0].replace('/','')
        for event in person[2]:
            if event[0] not in EVENTS:
                continue
            when, places = year(event), children(event,'PLAC')
            if not when or len(places) != 1:
                skipped['undated_or_missing_place'] += 1
                continue
            xy = locate(places[0], config.get('places',{}))
            if xy is None:
                skipped['unmapped'] += 1
                continue
            events.append(dict(year=when, person=name if details else alias, group=i,
                               place=places[0][1] if details else 'Recorded location',
                               event=EVENTS[event[0]], depth=depth,
                               xy=xy if details else [round(v) for v in xy]))
    events.sort(key=lambda e:(e['year'],-e['depth']))
    if not events:
        raise ValueError('No eligible mapped events. Check death dates and place coordinates.')
    eras = []
    for era in config.get('eras',[]):
        if (type(era['start']) is not int or type(era['end']) is not int
                or era['start'] > era['end'] or not isinstance(era['label'],str)):
            raise ValueError('Invalid era')
        eras.append(dict(start=era['start'],end=era['end'],label=era['label'],
                         border=[point(x) for x in era.get('border',[])]))
    return dict(events=events, eras=eras, skipped=dict(skipped), detailed=details, seconds=10,
                fictional=config.get('fictional') is True)


def render(data):
    template = (HERE/'atlas.html').read_text(encoding='utf-8')
    return template.replace('__LAND__',(HERE/'land.json').read_text()).replace(
        '__STORY__', json.dumps(data,ensure_ascii=True).replace('<','\\u003c'))


def movie(page, seconds):
    from playwright.sync_api import sync_playwright
    output = page.with_suffix('.mp4')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome',headless=True)
        tab = browser.new_page()
        tab.goto(page.as_uri())
        tab.evaluate('stopFilm()')
        fps = 30
        command = ['ffmpeg','-loglevel','error','-n','-f','image2pipe','-framerate',str(fps),
                   '-i','-','-an','-c:v','libx264','-crf','17','-pix_fmt','yuv420p',
                   '-movflags','+faststart',str(output)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
            for frame in range(seconds*fps):
                encoded = tab.evaluate('t=>{draw(t);return canvas.toDataURL("image/jpeg",.96).split(",")[1]}',
                                       frame/(seconds*fps-1))
                process.stdin.write(base64.b64decode(encoded))
        if process.returncode:
            raise RuntimeError('Video encoding failed')
        browser.close()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tree',type=Path)
    parser.add_argument('config',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--details',action='store_true')
    parser.add_argument('--mp4',action='store_true')
    parser.add_argument('--seconds',type=int,default=10)
    args = parser.parse_args()
    dest = args.output.resolve()
    if HERE in dest.parents or not 5 <= args.seconds <= 300:
        parser.error('Use a new folder outside the checkout and 5 to 300 seconds')
    raw, _ = read_tree(args.tree)
    config = json.loads(args.config.read_text(encoding='utf-8'),object_pairs_hook=unique_fields)
    data = story(raw,config,args.details)
    data['seconds'] = args.seconds
    page = dest/'index.html'
    dest.mkdir(mode=0o700,parents=True,exist_ok=False)
    page.write_text(render(data),encoding='utf-8')
    print(len(data['events']), 'events. Skipped:', data['skipped'])
    if args.mp4:
        movie(page,args.seconds)


if __name__ == '__main__':
    main()
