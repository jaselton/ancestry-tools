"""Local archive inspection and structured evidence review."""
import re
import stat
from urllib.parse import unquote
from collections import Counter
from zipfile import ZipFile, is_zipfile

MAX_TREE = 64 * 1024 * 1024


def read_tree(path):
    if not is_zipfile(path):
        if path.suffix.lower() in ('.gdz', '.gedzip'):
            raise ValueError('Invalid GEDZIP')
        return path.read_bytes(), None
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > 20000:
            raise ValueError('Too many archive members')
        seen, files = set(), set()
        for item in entries:
            name = item.filename
            if (item.orig_filename != name or name.casefold() in seen or
                    any(x in ('', '.', '..') for x in name.rstrip('/').split('/'))
                    or '\\' in name or ':' in name or stat.S_ISLNK(item.external_attr >> 16)
                    or item.flag_bits & 1):
                raise ValueError('Unsafe, encrypted or duplicate archive member')
            seen.add(name.casefold())
            if not item.is_dir():
                files.add(name)
        trees = [f for f in files if f.lower().endswith(('.ged', '.gedcom'))]
        if len(trees) != 1 or '/' in trees[0]:
            raise ValueError('Expected a single root GEDCOM file')
        with archive.open(trees[0]) as stream:
            raw = stream.read(MAX_TREE + 1)
        if len(raw) > MAX_TREE:
            raise ValueError('Tree exceeds import limit')
        files.remove(trees[0])
        refs = set(re.findall(r'(?m)^\d+ FILE ([^\r\n]+)', raw.decode('utf-8-sig')))
        refs = {ref if ref in files else unquote(ref) for ref in refs}
        return raw, dict(attachments=len(files), referenced=len(refs),
                         missing=sorted(refs - files), unreferenced=len(files - refs))


def check_text(obj, required, optional=()):
    if (not isinstance(obj, dict) or not set(required) <= obj.keys()
            or obj.keys() - set(required) - set(optional)
            or not all(isinstance(v, str) and v.strip() for v in obj.values())):
        raise ValueError('Check review fields and nonempty text values')


def assess(entry, key, add, history):
    evidence, attempts = entry.get('evidence', []), entry.get('attempts', [])
    if not isinstance(evidence, list) or not isinstance(attempts, list):
        raise ValueError('Evidence and attempts must be lists')
    pending = set()
    for item in evidence:
        check_text(item, ('origin', 'citation', 'position'),
                   ('page', 'literal', 'translation', 'interpretation', 'review', 'access'))
        review = item.get('review')
        access = item.get('access', 'open')
        if (review not in (None, 'verified', 'unclear', 'pending')
                or access not in ('open', 'restricted')
                or item['position'] not in ('supports', 'opposes', 'uncertain')):
            raise ValueError('Invalid evidence status')
        if ('literal' in item or 'translation' in item or 'interpretation' in item) and (
                'page' not in item or 'literal' not in item):
            raise ValueError('A reading needs its page and literal transcription')
        reasons = []
        if review in ('pending', 'unclear') or ('literal' in item and review != 'verified'):
            reasons.append('Compare the literal reading with the original page.')
        if access == 'restricted':
            reasons.append('Verify access with the archive before using this record.')
        if reasons:
            pending.add(item['origin'].strip().casefold())
            add(2, key, 'Manual review required', ' '.join(reasons), document=item)
    for attempt in attempts:
        check_text(attempt, ('collection', 'place', 'span', 'query', 'outcome', 'coverage'),
                   ('date', 'notes'))
        if attempt['outcome'] not in ('hit', 'miss', 'blocked', 'incomplete'):
            raise ValueError('Invalid search outcome')
        if attempt['coverage'] not in ('complete', 'partial', 'unknown'):
            raise ValueError('Invalid search coverage')
        scope = tuple(' '.join(attempt[x].casefold().split())
                      for x in ('collection', 'place', 'span', 'query'))
        history[scope].append((key, attempt['outcome'], attempt['coverage']))
        if attempt['outcome'] in ('blocked', 'incomplete') or (
                attempt['outcome'] == 'miss' and attempt['coverage'] != 'complete'):
            add(2, key, 'Incomplete search', 'Verify access and coverage before drawing a negative conclusion.',
                attempt=attempt)
    return pending


def proof_packet(row, issues):
    checklist = []
    if not row['searches'] and not row.get('attempts'):
        checklist.append('Document the search scope and outcomes.')
    if not row['evidence'] or any('page' not in e for e in row['evidence']):
        checklist.append('Add a page, image or other precise locator for each source.')
    if row['supporting_origins'] < 2:
        checklist.append('Review independence and look for corroboration.')
    if issues:
        checklist.append('Address flagged issues in the argument.')
    if not row['argument'].strip():
        checklist.append('Write a cited conclusion with alternative explanations.')
    return dict(link=row['id'], issues=sorted(issues), checklist=checklist,
                assessment=row['finding'], supporting_origins=row['supporting_origins'],
                held_origins=row['held_origins'], timeline=row['timeline'], leads=row['leads'],
                argument=row['argument'], evidence=row['evidence'],
                attempts=row.get('attempts', []), searches=row['searches'], next=row['next'])


def prepare(rows):
    by_id = {}
    for row in rows:
        if row['priority'] <= 2 and 'relationship' not in row:
            for key in [row['id'], *row.get('links', [])]:
                by_id.setdefault(key, set()).add(row['finding'])
            if row['finding'] == 'Possible duplicate identity':
                for key in row['id'].split(' ↔ '):
                    by_id.setdefault(key, set()).add(row['finding'])
    packets = []
    for row in rows:
        if 'relationship' not in row:
            continue
        issues = set().union(*(by_id.get(k, set()) for k in [row['id'], *row['path']]))
        if row['priority'] == 1:
            issues.add(row['finding'])
        packet = proof_packet(row, issues)
        row['checklist'] = packet['checklist']
        row['issues'] = packet['issues']
        packets.append(packet)
    summary = dict(links=len(packets), priorities=dict(Counter(str(r['priority']) for r in rows)),
                   manual_reviews=sum(r['finding'] == 'Manual review required' for r in rows))
    return packets, summary


def link_view(row):
    from html import escape
    if 'relationship' not in row:
        return ''
    _, child, parent = row['path']
    buttons = [f'<button type="button" data-person="{escape(pid)}">{label} {escape(pid)}</button>'
               for label, pid in [('Parent', parent), ('Child', child)]]
    events = ''.join(f'<li><strong>{year}</strong> {event} · {escape(pid)}</li>'
                     for year, pid, event in row['timeline'])
    notes = ''.join(f'<li>{escape(text)}</li>' for text in row.get('checklist', []))
    docs = []
    for item in row['evidence']:
        lines = ''.join(f'<div><b>{field.title()}</b> {escape(item[field])}</div>'
                        for field in ('literal', 'translation', 'interpretation', 'access', 'review')
                        if field in item)
        status = ('Held for review' if item['origin'].strip().casefold() in row['held_origins']
                  else item['position'].capitalize())
        docs.append(f'<section><div>{status}</div><b>{escape(item["citation"])}</b> · {escape(item.get("page", "Locator needed"))}{lines}</section>')
    return ('<div class="path">' + ' → '.join(buttons) + '</div>'
            + (f'<ol>{events}</ol>' if events else '') + ''.join(docs)
            + (f'<details><summary>Proof checklist ({len(row["checklist"])})</summary><ul>{notes}</ul></details>' if notes else ''))
