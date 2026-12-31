"""Offline, read-only GEDCOM triage. No network, searches or tree edits."""
import argparse
import media
from review import read_tree, assess, prepare, link_view
from correlation import identities, dna_review
import html
import json
import os
import re
from collections import defaultdict
from pathlib import Path


def parse(data):
    records, stack = {}, []
    for n, line in enumerate(data.splitlines(), 1):
        if not line.strip():
            continue
        m = re.fullmatch(r'(\d+)\s+(?:(@[^\s@]+@)\s+)?(\S+)(?:\s+(.*))?', line)
        if not m or int(m[1]) > len(stack):
            raise ValueError(f"Invalid GEDCOM hierarchy at line {n}")
        level = int(m[1])
        node = (m[3], (m[4] or '').strip(), [])
        stack = stack[:level]
        if level:
            stack[-1][2].append(node)
        elif m[2]:
            if m[2] in records:
                raise ValueError(f"Duplicate record ID at line {n}")
            records[m[2]] = node
        elif m[3] in ('INDI', 'FAM'):
            raise ValueError(f"Missing identifier at line {n}")
        stack.append(node)
    if not any(x[0] == 'INDI' for x in records.values()):
        raise ValueError('No individuals found')
    return records


def children(node, tag):
    return [x for x in node[2] if x[0] == tag]


def values(node, tag):
    return [x[1] for x in children(node, tag)]


def years(person, tag):
    for event in children(person, tag):
        for date in values(event, 'DATE'):
            match = re.fullmatch(r'(?:(?:\d{1,2} )?(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC) )?(\d{4})', date.upper())
            if match:
                yield int(match[1])


def audit(data, ledger=None):
    records = parse(data)
    people = {k: v for k, v in records.items() if v[0] == 'INDI'}
    families = {k: v for k, v in records.items() if v[0] == 'FAM'}
    ledger = {} if ledger is None else ledger
    rows = []
    links = defaultdict(set)
    dates = {}

    def add(rank, key, issue, action, **extra):
        rows.append(dict(priority=rank, id=key, finding=issue, next=action, **extra))

    for pid, person in people.items():
        b, d = (set(years(person, t)) for t in ('BIRT', 'DEAT'))
        dates[pid] = b, d
        for tag, group in [('birth', b), ('death', d)]:
            if len(group) > 1:
                add(1, pid, f'Conflicting {tag} years {sorted(group)}', 'Compare original entries and check for merged identities.')
        if b and d and min(d) < max(b):
            add(1, pid, 'Death precedes a reported birth', 'Verify identity and date transcription.')
        for f in children(person, 'FAMC'):
            links[pid].add(f[1])
            if f[1] not in families or pid not in values(families[f[1]], 'CHIL'):
                add(2, pid, 'Missing reciprocal CHIL for ' + f[1], 'Check family references in the export.')
    for fid, fam in families.items():
        for child in values(fam, 'CHIL'):
            if child not in people:
                add(1, fid, 'Missing child ' + child, 'Check the export for missing records.')
            else:
                if fid not in links[child]:
                    add(2, child, 'Missing reciprocal FAMC for ' + fid, 'Check child references in the export.')
                links[child].add(fid)
        for parent in values(fam, 'HUSB') + values(fam, 'WIFE'):
            if parent not in people:
                add(1, fid, 'Missing parent ' + parent, 'Check the export for missing records.')

    relatives = defaultdict(set)
    for child, groups in links.items():
        for fid in groups & families.keys():
            family = families[fid]
            for parent in values(family, 'HUSB') + values(family, 'WIFE'):
                if parent in people:
                    relatives[child].add(('parent', parent))
                    relatives[parent].add(('child', child))
    identities(people, dates, relatives, add)
    history = defaultdict(list)
    prior_searches = defaultdict(set)
    unused = set(ledger)
    for child, fids in links.items():
        if len(fids) > 1:
            add(2, child, 'Multiple family groups', 'Distinguish birth, adoption, foster and step relationships.')
        for fid in sorted(fids & families.keys()):
            family = families[fid]
            refs = [x for x in children(people[child], 'FAMC') if x[1] == fid]
            pedigree = {v.casefold() for x in refs for v in values(x, 'PEDI')}
            parents = set(values(family, 'HUSB') + values(family, 'WIFE'))
            if not parents:
                add(3, fid, 'No parent listed', 'Check whether the family record is incomplete.')
            for parent in sorted(parents & people.keys()):
                key = '/'.join([fid, child, parent])
                unused.discard(key)
                cb = dates[child][0]
                pb, pd = dates[parent]
                start = len(rows)
                if child == parent:
                    add(1, key, 'Self-parent link', 'Check identifiers before any merge.')
                elif pedigree == {'birth'} and cb:
                    if pb and max(pb) >= min(cb):
                        add(1, key, 'Birth parent born too late', 'Recheck dates and parent identity.')
                    if pd and min(pd) + 1 < max(cb):
                        add(1, key, 'Birth parent died too early', 'Verify death and birth records.')
                candidates = set()
                for node in [family, *refs, *children(people[child], 'BIRT')]:
                    for source in children(node, 'SOUR'):
                        pages = values(source, 'PAGE') or ['']
                        for page in pages:
                            candidates.add((source[1] + ' ' + page).strip())
                        if source[1].startswith('@') and records.get(source[1], ('',))[0] != 'SOUR':
                            add(2, key, 'Unresolved source ' + source[1], 'Locate the missing source record.')
                entry = ledger.get(key, {})
                if not isinstance(entry, dict) or set(entry) - {'evidence', 'searches', 'next', 'argument', 'dna', 'attempts'}:
                    raise ValueError('Invalid ledger entry for ' + key)
                if not all(isinstance(entry.get(field, ''), str) for field in ('argument', 'next')):
                    raise ValueError('Argument and next step must be text')
                pending = assess(entry, key, add, history)
                groups = defaultdict(set)
                for item in entry.get('evidence', []):
                    origin = item['origin'].strip().casefold()
                    groups[origin].add(item['position'])
                for origin in pending:
                    groups[origin].add('uncertain')
                support = sum(v == {'supports'} for v in groups.values())
                if any('opposes' in v for v in groups.values()):
                    rank, label, action = 1, 'Contrary evidence', 'Explain the disagreement before accepting this link.'
                elif not support:
                    rank, label, action = 2, 'Unsubstantiated', 'Check a record explicitly naming the child and parent.'
                elif support == 1:
                    rank, label, action = 3, 'One supporting origin', 'Seek independent corroboration.'
                else:
                    rank, label, action = 4, 'Multiple supporting origins', 'Check independence and write a proof argument.'
                if dna_review(entry.get('dna', []), key, add) and rank != 1:
                    rank, label, action = 1, 'DNA discrepancy', 'Review the hypothesis and the supplied range.'
                if rank != 1 and any(r['priority'] == 1 for r in rows[start:]):
                    rank, label, action = 1, 'Link conflict', 'Resolve identity or chronology before evaluating support.'
                if pending and rank > 2:
                    rank, label, action = 2, 'Pending source review', 'Resolve the manual review items.'
                searches = entry.get('searches', [])
                if not isinstance(searches, list) or not all(isinstance(s, str) for s in searches):
                    raise ValueError('Invalid search log for ' + key)
                for search in searches:
                    normalized = ' '.join(search.casefold().split())
                    if normalized:
                        prior_searches[normalized].add(key)
                add(rank, key, label, entry.get('next') or action,
                    path=[fid, child, parent], held_origins=sorted(pending), attempts=entry.get('attempts', []),
                    timeline=sorted((year, pid, event) for pid in (parent, child)
                                    for event, years_set in zip(('Birth', 'Death'), dates[pid])
                                    for year in years_set),
                    relationship=sorted(pedigree) or ['unspecified'],
                    leads=sorted(candidates), supporting_origins=support,
                    evidence=entry.get('evidence', []), searches=list(dict.fromkeys(searches)),
                    argument=entry.get('argument', ''))
    for search, keys in prior_searches.items():
        if len(keys) > 1:
            add(2, 'Search log', 'Repeated search across links',
                'Check scope and previous outcomes before repeating the lookup.',
                search=search, links=sorted(keys))
    for scope, logs in history.items():
        if len(logs) > 1:
            add(2, 'Search log', 'Repeated search scope',
                'Compare outcomes and coverage before another lookup.',
                scope=scope, links=sorted({x[0] for x in logs}), outcomes=logs)
    if unused:
        raise ValueError('Ledger contains unmatched links. Check IDs before reuse.')
    return sorted(rows, key=lambda x: (x['priority'], x['id'], x['finding']))


def dashboard(rows):
    esc = html.escape
    body = []
    paths = {row['id']: row['path'] for row in rows if 'path' in row}
    for row in rows:
        details = {k: v for k, v in row.items() if k not in ('priority', 'id', 'finding', 'next') and v != "" and v != []}
        focus = [row['id'], *row.get('path', []), *row.get('links', [])]
        for k in [row['id'], *row.get('links', [])]:
            focus.extend(paths.get(k, []))
        if row['finding'] == 'Possible duplicate identity':
            focus.extend(row['id'].split(' ↔ '))
        category = ('Links' if 'relationship' in row else
                    'Manual' if row['finding'] in ('Manual review required', 'Incomplete search') else
                    'Conflicts' if row['priority'] == 1 else 'Other')
        body.append('<article data-focus="{}" data-category="{}" data-rank="{}"><b>P{} · {}</b><h2>{}</h2><p>{}</p>{}<details><summary>Review notes</summary><pre>{}</pre></details></article>'.format(
            esc(json.dumps(focus)), category, row['priority'], row['priority'], esc(row['id']), esc(row['finding']),
            esc(row['next']), link_view(row), esc(json.dumps(details, ensure_ascii=False, indent=2))))
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Lineage review</title><style>
body{background:#f4f2ea;color:#16382f;font:17px/1.45 system-ui;margin:4vh auto;padding:0 4%;max-width:800px}
h1,h2{font-family:Georgia,serif;margin:.4em 0}h2{font-size:22px}
article{background:white;border-left:5px solid #528379;padding:18px;margin:14px 0;overflow-wrap:anywhere}
[data-rank="1"]{border-color:#ad4524}input,select{font:inherit;padding:8px;max-width:90%}
summary{cursor:pointer}pre{white-space:pre-wrap;font-size:14px}
button{padding:8px 12px;border:1px solid #136a55;border-radius:6px;background:#e6f4ed;color:#164e41;cursor:pointer;font:inherit}
button:hover,button:focus{background:#cde5db}.path{margin:15px 0}
ol{list-style:none;border-left:2px solid #528379;padding-left:15px}ol li{margin:6px 0}
section{background:#f7f6ee;padding:12px;margin:10px 0}details{margin-top:10px}
input,select,button{margin:3px;max-width:95%;box-sizing:border-box}
</style><h1>Lineage review</h1><p>Private · Priorities guide review. No relationship is certified.
Leads are unverified. DNA ranges are reviewer supplied. Duplicate candidates require manual review. Approximate dates are excluded from chronology checks.</p>
<input aria-label="Search" placeholder="Search links or notes" id="query">
<select id="rank" aria-label="Priority"><option value="">All priorities</option>
<option value="1">P1 · Conflicts and errors</option><option value="2">P2 · Gaps and leads</option>
<option value="3">P3 · Corroboration</option><option value="4">P4 · Proof review</option></select>
<select id="category" aria-label="Queue"><option value="">All queues</option>
<option>Links</option><option>Manual</option><option>Conflicts</option><option>Other</option></select>
<button id="reset">Show all</button><p id="focusLabel"></p>
<p id="total" aria-live="polite"></p>""" + ''.join(body) + """
<script>
const q=document.querySelector('#query'), r=document.querySelector('#rank');
const category=document.querySelector('#category');
let person='';
function filter(){
 document.querySelector('#focusLabel').textContent=person?'Showing records for '+person:'';
 let n=0;
 for(const card of document.querySelectorAll('article')){
 card.hidden=(person && !JSON.parse(card.dataset.focus).includes(person))||
 (category.value && category.value!==card.dataset.category)||!!(r.value && r.value!==card.dataset.rank)||!card.textContent.toLowerCase().includes(q.value.toLowerCase());
 if(!card.hidden)n++;
 }
 document.querySelector('#total').textContent=n+' review items';
}
function selectPerson(id){
 person=id;
 q.value=r.value=category.value='';
 filter();
 document.querySelector('#focusLabel').scrollIntoView();
}
for(const b of document.querySelectorAll('[data-person]'))b.onclick=()=>selectPerson(b.dataset.person);
document.querySelector('#reset').onclick=()=>selectPerson('');
q.oninput=r.onchange=category.onchange=filter;filter();
</script></html>"""


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Duplicate JSON key. Reconcile ledger entries before review.')
    return obj


def main():
    import hashlib
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tree', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--ledger', type=Path)
    parser.add_argument('--timeline', type=Path, help='Ancestral Time Machine scenario JSON')
    parser.add_argument('--media', action='store_true', help='Extract supported GEDZIP attachments')
    media.options(parser)
    args = parser.parse_args()
    raw, archive = read_tree(args.tree)
    view = args.media or args.ocr
    if view and archive is None:
        parser.error('Use a GEDZIP archive or media.py for loose files.')
    if args.ocr:
        media.validate_tools(args.lang)
    digest = hashlib.sha256(raw).hexdigest()
    ledger = {'sha256': digest, 'links': {}}
    if args.ledger:
        ledger = json.loads(args.ledger.read_text(encoding='utf-8'), object_pairs_hook=unique_fields)
        if ledger.get('sha256') != digest:
            parser.error('Different tree snapshot. Reconcile IDs and evidence manually.')
    rows = audit(raw.decode('utf-8-sig'), ledger['links'])
    if archive is not None:
        rows.append(dict(priority=2 if archive['missing'] else 4, id='GEDZIP',
                         finding='Attachment inventory', next='Check unresolved file references locally.',
                         inventory=archive))
    if args.timeline:
        from timemachine import story, render
        scenario = json.loads(args.timeline.read_text(encoding='utf-8'), object_pairs_hook=unique_fields)
        timeline = render(story(raw, scenario))
    packets, summary = prepare(rows)
    if not args.ledger:
        ledger['links'] = {r['id']: {'evidence': [], 'attempts': [], 'dna': [], 'searches': [], 'argument': '', 'next': ''}
                           for r in rows if 'relationship' in r}
    dest = args.output.resolve()
    if Path(__file__).resolve().parent in dest.parents:
        parser.error('Keep reports outside the code directory.')
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, content in [('queue.json', rows), ('ledger.json', ledger), ('proof.json', packets), ('counts.json', summary)]:
        (dest / name).write_text(json.dumps(content, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    report = dashboard(rows)
    if args.timeline:
        (dest/'timeline.html').write_text(timeline, encoding='utf-8')
        report = report.replace('</h1>', '</h1><p><a href="timeline.html">Ancestral Time Machine</a></p>', 1)
    if view:
        media.from_zip(args.tree, dest, raw, args.lang if args.ocr else None)
        report = report.replace('</h1>', '</h1><a href="gallery.html">Open archive media</a>', 1)
    (dest / 'index.html').write_text(report, encoding='utf-8')
    print(f'{len(rows)} review items. No searches performed.')


if __name__ == '__main__':
    main()
