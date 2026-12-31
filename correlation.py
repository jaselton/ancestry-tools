"""Review leads only. No raw genetic data or inferred merges."""
from collections import defaultdict
from itertools import combinations
import math
import re
import unicodedata


def normalize(text):
    decomposed = unicodedata.normalize('NFKD', text.casefold())
    clean = ''.join(c for c in decomposed if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+', clean))


def identities(people, dates, relatives, add):
    names = defaultdict(set)
    places = defaultdict(set)
    for pid, person in people.items():
        for tag, text, fields in person[2]:
            if tag == 'NAME':
                name = normalize(text)
                if len(name.split()) >= 2:
                    names[name].add(pid)
            elif tag in ('BIRT', 'DEAT'):
                for field, value, _ in fields:
                    if field == 'PLAC' and normalize(value):
                        places[pid].add((tag, normalize(value)))
    seen = set()
    for group in names.values():
        for a, b in combinations(sorted(group), 2):
            if (a, b) in seen:
                continue
            seen.add((a, b))
            signals, cautions = [], []
            for label, left, right in zip(('birth', 'death'), dates[a], dates[b]):
                if left & right:
                    signals.append('Matching ' + label + ' year')
                if left and right and left != right:
                    cautions.append('Different reported ' + label + ' years')
            if places[a] & places[b]:
                signals.append('Matching event and place')
            shared = relatives[a] & relatives[b]
            if shared:
                signals.append('Shared relative in the same role')
            if not signals:
                continue
            if any(pid == b for role, pid in relatives[a]):
                cautions.append('Already linked as close relatives')
            if any(role == 'parent' for role, pid in shared):
                cautions.append('Check for siblings or reused names')
            add(2, a + ' ↔ ' + b, 'Possible duplicate identity',
                'Compare original records, dates and relatives. Keep both IDs until resolved.',
                signals=['Matching normalized name'] + signals, cautions=cautions,
                years={pid: [sorted(y) for y in dates[pid]] for pid in (a, b)},
                shared_relatives=sorted(shared))


def valid_number(value):
    return type(value) in (int, float) and 0 <= value and (
        type(value) is int or math.isfinite(value))


def dna_review(items, key, add):
    if not isinstance(items, list):
        raise ValueError('Expected a DNA list for ' + key)
    pairs = {}
    neighbors = defaultdict(set)
    for item in items:
        if not isinstance(item, dict) or set(item) != {
                'kits', 'cm', 'hypothesis', 'range_cm', 'reference', 'citation'}:
            raise ValueError('Check DNA fields for ' + key)
        kits, bounds = item['kits'], item['range_cm']
        if (not isinstance(kits, list) or len(kits) != 2 or
                not all(isinstance(k, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,32}', k) for k in kits)
                or not isinstance(bounds, list) or len(bounds) != 2
                or not all(valid_number(n) for n in [*bounds, item['cm']])
                or bounds[0] > bounds[1]
                or not all(isinstance(item[f], str) and item[f].strip()
                           for f in ('hypothesis', 'citation', 'reference'))):
            raise ValueError('Invalid DNA comparison for ' + key)
        a, b = sorted(k.upper() for k in kits)
        if a == b or (a, b) in pairs:
            raise ValueError('Self or repeated DNA comparison for ' + key)
        pairs[a, b] = item
        if item['cm'] > 0:
            neighbors[a].add(b)
            neighbors[b].add(a)
    outside = False
    for (a, b), item in sorted(pairs.items()):
        low, high = item['range_cm']
        fits = low <= item['cm'] <= high
        outside |= not fits
        add(2 if fits else 1, key,
            'DNA within supplied range' if fits else 'DNA outside supplied range',
            'Check the proposed paths, alternative relationships, endogamy and match source.',
            comparison=item, common_matches=sorted(neighbors[a] & neighbors[b]),
            caution='Shared matches alone do not establish segment triangulation or ancestry.')
    return outside
