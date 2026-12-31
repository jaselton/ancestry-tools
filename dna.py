"""Offline autosomal comparison for two or three pseudonymous kits."""
import argparse
import csv
import itertools
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from audit import dashboard

BUILDS = ('37', '38')


def read_kit(path, build):
    calls, qc = {}, Counter()
    with path.open(encoding='utf-8-sig') as stream:
        for n, raw in enumerate(stream, 1):
            line = raw.strip()
            if not line:
                continue
            if line.startswith('#'):
                for declared in re.findall(r'(?i)(?:build|GRCh)\s*[:=]?\s*(\d+)', line):
                    if declared != build:
                        raise ValueError('Conflicting genome build')
                continue
            fields = [s.strip().strip('"') for s in re.split(r'\t|,', line)]
            if fields[0].lower() == 'rsid':
                continue
            if len(fields) not in (4, 5):
                raise ValueError(f'Invalid field count at row {n}')
            marker, chrom, pos = fields[:3]
            chrom = chrom.upper().removeprefix('CHR')
            if chrom in ('X', 'Y', 'MT', 'M', 'XY', '23', '24', '25', '26', '0'):
                qc['excluded'] += 1
                continue
            if not (chrom.isdecimal() and 1 <= int(chrom) <= 22 and
                    pos.isdecimal() and int(pos) > 0 and marker):
                raise ValueError(f'Invalid locus at row {n}')
            key = int(chrom), int(pos)
            if key in calls:
                raise ValueError(f'Repeated coordinate at row {n}')
            genotype = ''.join(fields[3:]).upper()
            if not re.fullmatch('[ACGT]{2}', genotype):
                qc['uncalled_or_non_snp'] += 1
                calls[key] = (marker, '')
            else:
                qc['called'] += 1
                qc['heterozygous'] += int(genotype[0] != genotype[1])
                calls[key] = (marker, sys.intern(''.join(sorted(genotype))))
    if not qc['called']:
        raise ValueError('No callable autosomal SNPs')
    return calls, dict(qc)


def scan(kits, min_snps, min_bp, max_gap):
    """Scan common markers for a shared allele, with strict breaks."""
    counts = Counter()
    runs = []
    start = last = None
    size = 0

    def finish():
        if size >= min_snps and last[1] - start[1] + 1 >= min_bp:
            runs.append(dict(chrom=start[0], start=start[1], end=last[1], snps=size))

    common = set(min(kits, key=len))
    for kit in kits:
        common.intersection_update(kit)
    for key in sorted(common):
        calls = [k[key] for k in kits]
        alleles = [g for _, g in calls]
        if len({m for m, _ in calls}) != 1 or not all(alleles):
            counts['excluded'] += 1
            finish()
            size = 0
            continue
        counts['compared'] += 1
        shared = bool(set.intersection(*(set(g) for g in alleles)))
        if len(kits) == 2:
            counts['IBS2' if alleles[0] == alleles[1] else 'IBS1' if shared else 'IBS0'] += 1
        if size and (not shared or key[0] != last[0] or key[1] - last[1] > max_gap):
            finish()
            size = 0
        if shared:
            if not size:
                start = key
            size += 1
            last = key
    finish()
    return dict(counts), runs


def triangulate(stream, build, min_bp):
    """Intersect all three reported pair intervals on one autosome."""
    table = defaultdict(lambda: defaultdict(set))
    reader = csv.DictReader(stream)
    if reader.fieldnames != ['kit1', 'kit2', 'build', 'chrom', 'start', 'end']:
        raise ValueError('Unexpected segment header')
    for n, row in enumerate(reader, 2):
        if None in row or None in row.values():
            raise ValueError(f'Incomplete segment row {n}')
        a, b = sorted((row['kit1'].upper(), row['kit2'].upper()))
        if (a == b or row['build'] != build or
                not all(re.fullmatch('[A-Z0-9_-]{1,24}', k) for k in (a, b)) or
                not all(row[f].isdecimal() for f in ('chrom', 'start', 'end'))):
            raise ValueError(f'Invalid pair or build at row {n}')
        chrom, start, end = (int(row[f]) for f in ('chrom', 'start', 'end'))
        if not 1 <= chrom <= 22 or not 0 < start <= end:
            raise ValueError(f'Invalid coordinates at row {n}')
        table[chrom][a, b].add((start, end))
    if not table:
        raise ValueError('Empty segment table')
    hits = set()
    for chrom, edges in table.items():
        adj = defaultdict(set)
        for a, b in edges:
            adj[a].add(b)
        for (a, b), ab in edges.items():
            for c in adj[a] & adj[b]:
                for x, y, z in itertools.product(ab, edges[a, c], edges[b, c]):
                    left = max(x[0], y[0], z[0])
                    right = min(x[1], y[1], z[1])
                    if right - left + 1 >= min_bp:
                        hits.add((a, b, c, chrom, left, right))
    return [dict(kits=[a,b,c], chrom=chrom, start=l, end=r)
            for a,b,c,chrom,l,r in sorted(hits)]


def review(args):
    rows = []

    def add(key, finding, action, **details):
        rows.append(dict(priority=2, id=key, finding=finding, next=action,
                         build=args.build, **details))

    if args.segments:
        with args.segments.open(encoding='utf-8-sig', newline='') as stream:
            hits = triangulate(stream, args.build, args.min_bp)
        add('Segments', f'Three-pair overlaps found: {len(hits)}', 'Review each interval separately.',
            min_bp=args.min_bp)
        for hit in hits:
            add(' / '.join(hit['kits']), 'Segment triangulation candidate',
                'Verify phase and original pair calls before assigning a shared ancestor.', **hit)
    else:
        if len(args.raw) not in (2, 3) or any(a.samefile(b) for a, b in itertools.combinations(args.raw, 2)):
            raise ValueError('Provide two or three distinct files')
        kits = {}
        for alias, path in zip('ABC', args.raw):
            kits[alias], qc = read_kit(path, args.build)
            add(alias, 'Autosomal marker quality', 'Check call coverage and strand alignment.', **qc)
        for size in range(2, len(kits)+1):
            for group in itertools.combinations(kits, size):
                counts, runs = scan([kits[k] for k in group], args.min_snps, args.min_bp, args.max_gap)
                label = 'Pairwise allele sharing' if size == 2 else 'Three-way shared allele screen'
                if not counts.get('compared'):
                    label = 'No comparable markers'
                add(' / '.join(group), label,
                    'Unphased runs can switch parental sides. Confirm with independently called segments.',
                    counts=counts, runs=runs, min_snps=args.min_snps,
                    min_bp=args.min_bp, max_gap=args.max_gap)
    return rows


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--raw', nargs='+', type=Path)
    source.add_argument('--segments', type=Path)
    parser.add_argument('--build', choices=BUILDS, required=True)
    parser.add_argument('--min-bp', type=int, default=1000000)
    parser.add_argument('--min-snps', type=int, default=500)
    parser.add_argument('--max-gap', type=int, default=500000)
    args = parser.parse_args()
    if min(args.min_bp, args.min_snps, args.max_gap) < 1:
        parser.error('Thresholds must be positive')
    dest = args.output.resolve()
    if Path(__file__).resolve().parent in dest.parents:
        parser.error('Use a new private directory outside the code folder')
    try:
        rows = review(args)
        dest.mkdir(mode=0o700, parents=True, exist_ok=False)
        (dest/'review.json').write_text(json.dumps(rows, indent=2) + '\n', encoding='utf-8')
        (dest/'index.html').write_text(dashboard(rows), encoding='utf-8')
    except (OSError, UnicodeError, csv.Error):
        parser.error('Check input access, encoding and output location. Use a fresh directory.')
    except ValueError as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
