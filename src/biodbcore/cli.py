import argparse
import json
import logging
import sys

from pathlib import Path

from . import __version__, blast, core
from .accessions import ALPHAFOLD, GENOME, PROTEIN, RUN, VARIANTS, matches
from .download import format_bytes
from .errors import BioDbCoReError, UsageError, write_failure
from .model import Kind

STATUS_TEXT = {"downloaded": "downloaded", "checked": "checked", "present": "already present"}


def build_parser():
    parser = argparse.ArgumentParser(prog="biodbcore", description="Find and fetch biological data files.")
    parser.add_argument("--version", action="version", version=f"biodbcore {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    find = commands.add_parser("find", help="find data items for an organism or an accession")
    find.add_argument("accession_argument", nargs="?", metavar="ACCESSION", help="an accession, for example GCF_000146045.2")
    find.add_argument("--kind", choices=[k.value for k in Kind])
    find.add_argument("--organism", help="scientific name, for example 'Saccharomyces cerevisiae'")
    find.add_argument("--taxonomy_id", type=int)
    find.add_argument("--accession")
    find.add_argument("--max_results", type=int, default=core.DEFAULT_MAX_RESULTS)
    find.add_argument("--include_subtaxa", action="store_true", help="reads: also search the subtaxa")
    find.add_argument("--instrument_platform", help="reads: ENA platform name, for example ILLUMINA or pacbio")
    find.add_argument("--library_strategy", help="reads: ENA strategy name, for example WGS")
    find.add_argument("--minimum_coverage", type=float, help="reads: needs --genome_size_ungapped")
    find.add_argument("--maximum_coverage", type=float, help="reads: needs --genome_size_ungapped")
    find.add_argument("--genome_size_ungapped", type=int, help="reads: genome size in bases for the coverage filter")
    find.add_argument("--json", action="store_true", help="write the result as JSON")

    fetch = commands.add_parser("fetch", help="download the files of one item")
    fetch.add_argument("item", help="an item id from find, for example ncbi-genomes:GCF_000146045.2")
    fetch.add_argument("--outdir", help="data folder (default: BIODBCORE_DATA_DIR)")
    fetch.add_argument("--max_bytes", help="size limit, for example 500MB (default: BIODBCORE_MAX_BYTES or 2GB)")
    fetch.add_argument("--json", action="store_true", help="write the result as JSON")

    search = commands.add_parser("blast", help="search one sequence in a FASTA file with local BLAST+")
    search.add_argument("--query", help="FASTA file with one sequence")
    search.add_argument("--sequence", help="the sequence letters, instead of --query")
    search.add_argument("--database", required=True, help="FASTA file to search, plain or gzip")
    search.add_argument("--max_hits", type=int, default=blast.DEFAULT_MAX_HITS, help=f"1 to {blast.MAX_HITS} (default {blast.DEFAULT_MAX_HITS})")
    search.add_argument("--evalue", type=float, default=blast.DEFAULT_EVALUE, help="highest e-value of a hit (default 1e-5)")
    search.add_argument("--json", action="store_true", help="write the result as JSON")

    commands.add_parser("serve", help="run the MCP server over stdio")
    sources = commands.add_parser("sources", help="list the installed sources")
    sources.add_argument("--json", action="store_true", help="write the result as JSON")
    return parser


def main(argv=None, *, client=None, sources=None, resolver=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["find"]:
        try:
            _refuse_unquoted_organism(argv)
        except UsageError as error:
            print(error, file=sys.stderr)
            return error.exit_code
    args = build_parser().parse_args(argv)
    _configure_logging()
    try:
        if args.command == "find":
            return _find(args, client, sources, resolver)
        if args.command == "fetch":
            return _fetch(args, client, sources)
        if args.command == "blast":
            return _blast(args)
        if args.command == "serve":
            from .server import serve

            core.data_folder()
            serve()
            return 0
        return _sources(args, sources)
    except BioDbCoReError as error:
        print(error, file=sys.stderr)
        return error.exit_code
    except OSError as error:
        print(write_failure(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Stopped. A partial file stays as .part and the next fetch resumes it." if args.command == "fetch" else "Stopped.", file=sys.stderr)
        return 130


def _refuse_unquoted_organism(argv):
    for index, token in enumerate(argv):
        option, equals, value = token.partition("=")
        if len(option) > 2 and "--organism".startswith(option):
            break
    else:
        return
    words = [value] if equals else []
    end = index + 1
    for token in argv[end:]:
        if token.startswith("-") or (len(words) > 0 and any(matches(p, token) for p in (GENOME, RUN, VARIANTS, PROTEIN, ALPHAFOLD))):
            break
        words.append(token)
        end += 1
    if len(words) < 2:
        return
    rest = argv[:index] + argv[end:]
    command = " ".join(["biodbcore", *rest, "--organism", f'"{" ".join(words)}"'])
    raise UsageError(f"The organism name has a space. Put it in quotes:\n  {command}")


def _find(args, client, sources, resolver):
    if args.accession and args.accession_argument and args.accession != args.accession_argument:
        raise UsageError(f"Give the accession once: {args.accession_argument} or {args.accession}.")
    filters = {
        key: getattr(args, key)
        for key in (
            "include_subtaxa",
            "instrument_platform",
            "library_strategy",
            "minimum_coverage",
            "maximum_coverage",
            "genome_size_ungapped",
        )
        if getattr(args, key) is not None and getattr(args, key) is not False
    }
    result = core.find(
        kind=args.kind,
        organism=args.organism,
        taxonomy_id=args.taxonomy_id,
        accession=args.accession or args.accession_argument,
        filters=filters,
        max_results=args.max_results,
        client=client,
        sources=sources,
        resolver=resolver,
    )
    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    elif result.candidates:
        print(_table(["TAXONOMY_ID", "NAME", "RANK"], [[str(c.taxonomy_id), c.name, c.rank or ""] for c in result.candidates]))
    elif not result.items:
        for line in result.notes + ([result.message] if result.message else []):
            print(line)
    else:
        _print_items(result)
    if result.candidates:
        print(result.message, file=sys.stderr)
        return 2
    return 0


def _print_items(result):
    for note in result.notes:
        print(note)
    rows = []
    for item in result.items:
        size = item.total_bytes
        checksum = "md5" if item.files and all(f.md5 for f in item.files) else "none"
        name = f"{item.id} {item.label}" if item.label else item.id
        rows.append([name, "yes" if item.reference else "no", str(len(item.files)), format_bytes(size) if size is not None else "unknown", checksum])
    print(_table(["ITEM", "REFERENCE", "FILES", "SIZE", "CHECKSUM"], rows, widths=[None, 11, 7, 10]))
    if result.total > len(result.items):
        print(f"Showing {len(result.items)} of {result.total:,} items. Add --max_results for more.")
    print(f"Fetch with: biodbcore fetch {result.items[0].id} --outdir <folder>")


def _fetch(args, client, sources):
    result = core.fetch(args.item, outdir=args.outdir, max_bytes=args.max_bytes, client=client, sources=sources)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0
    for outcome in result.files:
        print(f"{STATUS_TEXT[outcome.status]:<16} {outcome.path}  {outcome.record['check']}")
    return 0


def _blast(args):
    if (args.query is None) == (args.sequence is None):
        raise UsageError("Give the query with --query FILE or --sequence LETTERS.")
    try:
        query = Path(args.query).read_text() if args.query is not None else args.sequence
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(f"Cannot read {args.query}: {getattr(error, 'strerror', None) or error}.") from None
    result = blast.search(query, args.database, max_hits=args.max_hits, evalue=args.evalue)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0
    count = len(result.hits)
    print(f"{result.program}: {result.query_letters} letters against {Path(result.database).name}, {count} hit{'' if count == 1 else 's'}")
    if not result.hits:
        print(f"No hit with an e-value below {result.evalue:g}.")
        return 0
    rows = [
        [
            hit.subject,
            f"{hit.identity:.1f}",
            str(hit.length),
            f"{hit.query_start}-{hit.query_end}",
            f"{hit.subject_start}-{hit.subject_end}",
            hit.strand or "",
            f"{hit.evalue:.3g}",
        ]
        for hit in result.hits
    ]
    print(_table(["SUBJECT", "IDENTITY", "LENGTH", "QUERY", "SUBJECT_RANGE", "STRAND", "EVALUE"], rows))
    return 0


def _sources(args, sources):
    listed = core.list_sources(sources)
    if args.json:
        print(json.dumps(listed, indent=2))
    else:
        print(_table(["NAME", "KIND"], [[s["name"], s["kind"]] for s in listed]))
    return 0


def _table(header, rows, widths=None):
    widths = list(widths or [])
    widths += [None] * (len(header) - len(widths))
    lines = []
    for index in range(len(header) - 1):
        if widths[index] is None:
            widths[index] = max(len(row[index]) for row in [header, *rows]) + 2
    for row in [header, *rows]:
        cells = [cell.ljust(widths[i]) for i, cell in enumerate(row[:-1])] + [row[-1]]
        lines.append("".join(cells).rstrip())
    return "\n".join(lines)


def _configure_logging():
    logger = logging.getLogger("biodbcore")
    for old in list(logger.handlers):
        logger.removeHandler(old)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
