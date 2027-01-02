# Ancestors · Offline evidence review

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="launch-still.webp">
  <img src="launch.webp" width="100%" alt="Ancestry Tools. Review possible duplicates offline.">
</picture>


Review GEDCOM evidence, identify possible duplicates, compare autosomal SNPs
and check three-way segment overlaps locally with Python 3.9+.
Read the [project survey](PROJECTS.md) for design references and review priorities.
Core review stays offline. Optional Library of Congress searches run separately.
The example uses invented records. Core review uses the standard library. OCR and TIFF previews use optional local tools.

## Ancestral Time Machine

[Watch the 10-second demo](voyage.mp4) · [Download the interactive map](voyage.html)

Open the HTML file in a browser to explore the fictional journey offline. The Vale family, settlements, treaty, war and
frontiers are invented. The map follows seven events over 500 years and 16
generations. Select an event, scrub the timeline or change playback speed.

```sh
python3 timemachine.py voyage.ged voyage.json ../voyage --details
python3 timemachine.py voyage.ged voyage.json ../film --details --mp4 --seconds 10
python3 audit.py voyage.ged ../review-map --timeline voyage.json
```

Open index.html in a fresh output directory. The audit command adds a link
to timeline.html. Optional silent index.mp4 export requires Python Playwright,
Google Chrome and FFmpeg with libx264 on PATH. The HTML works offline without
those tools. Reduced-motion settings disable autoplay.

### Map a private snapshot

Use a GEDCOM or GEDZIP and a private UTF-8 JSON file like voyage.json.
Set **root** to the chosen INDI pointer and remove the fictional flag for
real records. **places** maps exact PLAC strings to decimal [latitude, longitude].
It takes precedence over PLAC / MAP / LATI and LONG coordinates, which use
N/S and E/W prefixes. No online geocoding occurs. Optional **eras** take an
inclusive start and end year, label and optional border polyline of coordinate
pairs. The first matching era wins. Only add context you have independently
verified. The tool supplies no historical border or war database.

The importer follows recorded parent links in all family groups, including
adoptive and other relationships. Each person appears at their nearest depth,
with the root as generation 1. It includes individuals with a dated death
through the current year. This filter depends on accurate records. Events
need a single exact year or standard English month date and one mapped place.
Supported events are birth, death, residence, emigration, immigration, burial
and census. Each stop gets equal screen time regardless of elapsed years.
The year counter interpolates between stops. Dashed arcs connect different
people and solid arcs connect one person's consecutive records. Neither gives
a verified itinerary or explains why anyone moved.

Default exports replace names with aliases, hide place labels and round
coordinates to whole degrees. Years, approximate locations and supplied era
labels and lines remain visible in the HTML source and may identify a family.
**--details** retains names, place labels and exact points. Inspect every
export before sharing. Never put private inputs or outputs in a repository.

The map uses [Natural Earth 1:110m land](https://www.naturalearthdata.com/downloads/110m-physical-vectors/110m-land/),
[public domain](https://www.naturalearthdata.com/about/terms-of-use/).
land.json contains exterior rings rounded to three decimals. Coastlines are
generalized and small islands may be absent.

## Try the example

Run from this directory, choosing a fresh output folder each time.

```sh
python3 -m unittest -v
python3 audit.py demo.ged ../example-review --ledger demo.json
```

Open the generated **index.html** locally. Search IDs or notes and filter by priority.
The example contains two birth years, an apparently impossible death date for
a birth parent, and two copies of one source. All three review items remain P1.

## Explore the review dashboard

```sh
python3 audit.py example.ged ../workshop --ledger workshop.json
```

This synthetic example has six cards. Choose **Manual** for a restricted
transcription and two incomplete searches. Choose **Links** and select either
person to follow related cards. **Show all** clears filters. The timeline shows
reported birth and death years, including disagreements. Open the proof checklist
to see what still needs review.

Each audit writes **proof.json** with one review packet per link. Review the
full queue as well. The checklist is a prompt, never a proof certification.
**counts.json** contains aggregate counts only. Keep the other files private.
Even aggregate counts may be sensitive in small datasets.

### Source review

Start with the existing evidence fields. Add **page** for a precise locator.
Record **literal** exactly as read, preserving uncertain letters. Keep
**translation** and **interpretation** separate. These fields require the
literal text and locator. Use **review** values pending, unclear or verified,
and **access** values open or restricted. A transcription requires explicit
verification to count. A restricted or pending item holds every copy of that
origin out of support, while contrary evidence still raises a conflict.
Update a working ledger after manual review, then generate a new output folder.
Legacy evidence without transcription or status keeps its previous behavior.

### Search coverage

Use **attempts** as in workshop.json. Required fields are collection, place,
span, query, outcome (hit, miss, blocked or incomplete) and coverage (complete,
partial or unknown). Date and notes are optional. The same four scope fields
are matched ignoring case and extra whitespace. A blocked or incomplete search,
or a miss without complete coverage, goes to Manual. No search outcome counts
as automatic evidence. The original free-text searches array still works.

### GEDZIP input

Use a .gdz or .gedzip in place of a .ged file. Supply a single UTF-8 root
.ged or .gedcom member up to 64 MiB and at most 20,000 archive entries.
The inventory checks literal FILE references first, then percent-decoded names.
It never fetches remote URLs. By default only the tree member is read. Use
the options below to copy and view supported attachments.
The ledger digest covers the embedded GEDCOM bytes only. Verify any changed
attachments separately. Encrypted entries, ambiguous trees, symlinks,
duplicate paths and traversal paths are rejected.

### Media gallery and local OCR

Run one command per new private output directory. All paths below are examples.

```sh
python3 audit.py ../archive.gdz ../viewer --media
python3 audit.py ../archive.gdz ../searchable --ocr --lang eng
python3 media.py ../loose-scans ../register.pdf ../page.jpg --ocr --lang eng
```

Open index.html. For GEDZIP select **Open archive media**. Search by original
file name, enclosing GEDCOM record ID or OCR text. Matching pages remain visible.
Select a scan to zoom, press Escape to return and use **Save page text** to
export a reading. PDFs open in the browser's PDF viewer. The standalone command
accepts one or more loose files and also works without OCR.

* **--media** copies supported attachments, including unreferenced ones, to
  generated names in media/. Originals retain their bytes and embedded metadata.
  media.json maps names, SHA-256 digests, enclosing record IDs and page results.
  An OBJE record ID identifies a media record. It may serve multiple people.
* **--ocr** implies extraction. Install Tesseract and the desired trained data.
  Check `tesseract --list-langs` before choosing a language such as eng or eng+fra.
  PDF OCR needs Poppler (pdfinfo and pdftoppm). TIFF previews need Pillow.
  On macOS, `brew install tesseract poppler` supplies the command-line tools.
  Install Pillow in your Python environment with `python3 -m pip install Pillow`.
* **Review** every page against the original. Machine readings are separate
  UTF-8 text files. They never populate evidence or change the ledger. Expect
  errors on handwriting, columns, faded ink and historical type. Empty text
  does not establish an absence. Review skipped or incomplete items in media.json.
* **Scope** includes JPEG, PNG, GIF, WebP, TIFF, PDF, MP3, WAV, Ogg, M4A,
  MOV, MP4 and WebM with recognized headers. Browser codec support varies.
  OCR processes images and rendered PDF pages only. Audio is not transcribed.
  TIFF previews and OCR share a 250-page budget per run. Files over 128 MiB
  or exceeding 512 MiB cumulative extracted originals are skipped. Derived
  previews require extra disk space. External commands time out after 90 seconds each.
* **Privacy** applies to the entire report folder. Keep it outside Git and
  synced or shared directories. Use trusted inputs only. Header checks are
  not malware detection. Opening an original invokes the local viewer.
  No remote OCR service, server or network access is required.

## Review one relationship

1. On an authorized review, run `python3 audit.py /private/tree.ged /private/review-01`.
   Keep all inputs and outputs outside Git. Use a protected local folder.
   Treat the HTML, ledger and queue as sensitive even though names are omitted by default.
   Citations, IDs and free text can reveal living people.
2. Copy the generated ledger.json to a separate private working file. Each key
   identifies family, child and parent, in that order. Check the identities,
   relationship type, dates, places and family line against the original records.
   A family citation or birth source is only a lead. Read it before assigning a position.
3. For each reviewed item, add an object to the link's evidence array as in demo.json.
   Use the same **origin** for an original, its scan, index and transcript, and for
   accounts copied from that record. Compare informants for independence.
   Include repository, collection, record, page or image and what it says in **citation**.
   Set **position** to supports, opposes or uncertain. A mixed origin is excluded
   from support. Any opposition triggers review. Origin grouping uses trimmed,
   case-insensitive labels supplied by the reviewer.
4. Record previous searches including dates, jurisdictions, coverage, variants
   and negative results in **searches**. Check the log before repeating work.
   Use **next** for one specific record to check. In **argument**, state the
   question, compare independent evidence, explain conflicts and alternatives,
   identify gaps and give a provisional conclusion with citations.
5. Run `python3 audit.py /private/tree.ged /private/review-02 --ledger /private/working.json`.
   Compare queue.json and the dashboard with the earlier review. The ledger is bound
   to the exact input bytes. For a new export, generate a fresh ledger and manually
   reconcile IDs before transferring reviewed evidence.

## Limits

P1 covers contradictions and broken links. P2 covers gaps and leads, P3 a single supporting
origin, and P4 multiple supporting origins. These are review priorities only.
Check all person and family flags before drawing conclusions. One person may
appear in several items. No score establishes genealogical proof.

This is a subset reader for INDI, FAM, FAMC, PEDI, CHIL, HUSB, WIFE, BIRT, DEAT,
DATE and selected SOUR/PAGE fields. It skips unsupported tags. It compares
unqualified years and standard English month dates at year precision only.
Biological timing checks require explicit birth pedigree and allow the year
after a parent's death. Missing or alternative pedigrees require manual review.
It does not resolve identities, infer independence, process genotype files itself or certify lineage.

Workflow inspired by [Genealogy Workforce](https://github.com/sethladd/genealogy-workforce-antigravity-plugin).
This is a separate implementation.

## DNA correlation and possible duplicates

Run the fictional five-item example in a fresh directory.

```sh
python3 audit.py example.ged ../correlation-review --ledger example.json
```

Search the dashboard for **DNA** or **duplicate identity** and expand Review notes.
Only use authorized, pseudonymous comparison summaries. Keep the alias key separately.
Never enter raw DNA in the ledger, real kit IDs or identifying URLs. Outputs retain all supplied fields.

### DNA review

In a link's optional `dna` array, enter one object per unordered autosomal comparison
as shown in example.json. Supply two stable aliases in `kits` (case insensitive),
reported total shared centimorgans in `cm`, the proposed relationship and descent
paths in `hypothesis`, the inclusive interval in `range_cm`, its cited source and
version in `reference`, and the match record locator in `citation`. The example
interval is invented for testing. No relationship table is bundled.

An out-of-range value flags the comparison and link P1 for investigation.
A compatible result stays P2 and adds no documentary support. Compare alternatives
and check pedigree collapse, endogamy and measurement differences before drawing
conclusions. For each pair, common_matches lists aliases with positive reported
sharing with both members inside that link only. No shared segments are verified.
The reviewer supplies the tree paths and checks how each match bears on the link.
Do not use this comparison for Y-DNA, mtDNA or sequence data.

### Identity review

Distinct person IDs with an identical normalized multi-token NAME, including
alternate NAME entries, become candidates only when they also share a birth or
death year, the same event place, or a parent or child ID in the same role.
Years are displayed as two lists per ID, birth then death. Different years and
possible siblings receive cautions. Common names and places can still yield false
positives. Spelling changes and missing records can hide duplicates. Review
originals and family groups before any decision. No records are merged.

## Offline autosomal DNA tools

Use only files you have permission to compare. Keep every input, alias map and
output outside the checkout, in protected local storage. The commands create a
fresh directory with review.json and a searchable index.html. Neither sends data
or modifies the ledger. Never submit real reports in issues or pull requests.

### Raw genotype comparison

```sh
python3 dna.py ../comparison --build 37 --raw ../one.txt ../two.txt ../three.txt
```

Supply two or three distinct UTF-8 files, assigned A, B and C in argument order.
Use comma or tab separated rows with marker ID, chromosome, one-based position,
and a two-letter genotype or two allele columns. An rsid header and # comments
are optional. Include only forward-strand data on the same verified reference
build (37 or 38). The build flag is an assertion for files without a declaration.
Conflicting build or GRCh numbers in comments stop the run. No liftover or strand
correction is performed. Use separate kits for separate people.

Only diploid A/C/G/T calls on chromosomes 1–22 are compared. Inspect the counts
for heterozygous, excluded and missing calls. IBS0, IBS1 and IBS2 count pairs
sharing zero, one or both allele copies by state. The three-kit scan requires a
common allele at each compared marker. Unphased runs may switch parental copies.
A shared run cannot establish inheritance or confirm a common ancestor.

Runs require at least 500 shared markers and 1,000,000 inclusive bp by default.
A discordance, different marker ID at a common position, common no-call,
chromosome change or gap over 500,000 bp ends a run. Absent positions are skipped.
Tune --min-snps, --min-bp and --max-gap for exploratory screening. These are
engineering defaults with no clinical or statistical validation. No cM estimate,
phasing, medical interpretation, sequencing reads or VCF input is supported.

### Segment triangulation

Save these invented rows as a CSV outside the checkout.

```csv
kit1,kit2,build,chrom,start,end
A,B,37,1,1000000,6000000
A,C,37,1,2000000,7000000
B,C,37,1,3000000,8000000
```

```sh
python3 dna.py ../overlaps --build 37 --segments ../pairs.csv --min-bp 1000000
```

Expect one candidate on chromosome 1 from 3,000,000 through 6,000,000.
Use independently reported matching segments with short pseudonyms, one build
and 1-based inclusive endpoints. All three pairs must overlap on the same
autosome. A missing pair gives no candidate. Identical intervals collapse.
Distinct nested intervals may describe the same event. Review phase, marker
density and pair quality separately. See the [three-pair criterion](https://www.myheritage.com/help/en/articles/12852447-what-are-triangulated-segments-in-the-chromosome-browser-one-to-many).
This mode cannot verify the underlying genetic calls or parental side.

## Repeated search review

The GEDCOM dashboard flags identical search log entries across links after
normalizing case and whitespace. Include collection, place, date span and outcome
to make a negative search reusable. Similar wording alone never blocks a search.

## Optional Library of Congress searches

Use Python 3.9+ to search [loc.gov](https://www.loc.gov/apis/json-and-yaml/) for public terms. Only the command contacts the API. It reads no tree, track, DNA or other project data. Do not enter private names. Run from this repository.

```sh
python3 loc_search.py '"Vale Harbour"' --count 5 > ~/loc-leads.json
python3 loc_search.py '"Vale Harbour"' --count 5 --offline --html > ~/loc-leads.html
```

Open **Library of Congress** in a newly generated Time Machine HTML map and select the JSON file. The list stays local until you follow an item link. Existing exported pages are unchanged. The printable HTML also works independently. Verify identity, original date, provenance and reuse rights before citing a match.

Use `--collection papers` for Chronicling America, or select `maps`, `manuscripts`, `veterans` or `all`. Optional filters include `--dates 1941-03-01/1941-03-31` and `--page 2`. A date filter may hide later oral histories. Each invocation requests one page, with a maximum of 50 results. Only use an export after the command succeeds.

Local cache at `~/.cache/loc-research/AncestryTools.db` includes query text. Remove the file to clear it. Use `--refresh` for a new response. A shared timestamp spaces outgoing searches by at least five seconds. A challenge, HTTP error or timeout ends the command without automatic retries. Follow the [Library limits](https://www.loc.gov/apis/json-and-yaml/working-within-limits/). Only if approved for this project, set `ANCESTRY_LOC_USER_AGENT` privately in your environment. Never commit an issued identifier or include it in exports.

## License

This project is MIT licensed. See [LICENSE](LICENSE).
