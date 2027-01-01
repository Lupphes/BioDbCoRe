from pathlib import Path

from . import blast, core, registry
from .errors import FetchError, SourceError, UsageError, write_failure

FIND_DESCRIPTION = (
    "Find biological data files (genome, reads, variants, protein, structure) for an organism or an accession. "
    "Returns items with source, size, format and checksum. Downloads nothing."
)
FETCH_DESCRIPTION = (
    "Download the files of one item from find_data into the data folder. "
    "Resumes partial files that have an MD5 from the source, and checks checksums. Refuses files above max_bytes. Returns paths, not file content."
)
BLAST_DESCRIPTION = blast.BlastLocal.description
SOURCES_DESCRIPTION = "List the data sources and tools that are installed, with the kinds each one serves."
ARGUMENTS = {
    "kind": "genome, reads, variants, protein or structure. Needed with organism or taxonomy_id. Structures are found by accession only.",
    "organism": "Scientific name, for example Saccharomyces cerevisiae",
    "taxonomy_id": "NCBI taxonomy id",
    "accession": (
        "GCF_, GCA_, SRR, ERR, DRR, ERZ, PRJEB, PRJNA or PRJDB accession, UniProt accession such as P00330, "
        "reviewed-<taxonomy id> for all reviewed proteins of a taxon, AlphaFold id such as AF-P00330-F1, "
        "or PDB id such as 4W6Z. Accessions are upper case"
    ),
    "filters": (
        "Read filters, only for kind reads with organism or taxonomy_id: include_subtaxa (true or false), "
        "instrument_platform (text, for example ILLUMINA), library_strategy (text, for example WGS), "
        "minimum_coverage and maximum_coverage (numbers, need genome_size_ungapped), "
        "genome_size_ungapped (whole number of bases). Other names are refused."
    ),
    "max_results": "Most items to return, 1 to 100, default 10",
    "item": "Item id from find_data, for example ncbi-genomes:GCF_000146045.2",
    "subfolder": "Folder below the data folder (BIODBCORE_DATA_DIR)",
    "sequence": (
        "One protein or DNA sequence: letters only, or one FASTA record. At most 100,000 letters. "
        "Use it only for letters that the user gave. Give sequence or query, not both"
    ),
    "query": (
        "FASTA file with one sequence below the data folder, plain or gzip, as fetch_data gives its path, "
        "for example protein/P00330/P00330.fasta.gz. For a known accession, fetch it first and pass its path here"
    ),
    "database": (
        "FASTA file below the data folder, as fetch_data gives its path, "
        "for example protein/reviewed-559292/reviewed-559292.fasta.gz. "
        "blastp, blastn, tblastn or blastx follows from the two sequence types"
    ),
    "max_hits": "Most hits to return, 1 to 100, default 10",
    "evalue": "Highest e-value of a hit, default 1e-5",
    "max_bytes": "A lower size limit, in bytes or with a unit, for example 500MB. It cannot go above the setting BIODBCORE_MAX_BYTES, default 2GB",
}
TEXT_LIMIT = core.TEXT_LIMIT
MAX_RESULTS = 100
UNCUT = {"url", "path"}


def find_data(kind=None, organism=None, taxonomy_id=None, accession=None, filters=None, max_results=None, **context):
    if isinstance(max_results, int) and not isinstance(max_results, bool) and max_results > MAX_RESULTS:
        raise UsageError(f"max_results must be at most {MAX_RESULTS}.")
    try:
        result = core.find(
            kind=kind,
            organism=organism,
            taxonomy_id=taxonomy_id,
            accession=accession,
            filters=filters,
            max_results=core.DEFAULT_MAX_RESULTS if max_results is None else max_results,
            **context,
        )
    except SourceError as error:
        raise SourceError(_clip_lines(error)) from None
    notes = [_clip(note) for note in result.notes]
    if result.message:
        raise UsageError("\n".join([*(f"Warning: {_clip(warning)}" for warning in result.warnings), *notes, _clip_lines(result.message)]))
    return _clip(result.to_dict())


def fetch_data(item, subfolder=None, max_bytes=None, progress=None, **context):
    try:
        result = core.fetch(item, core.data_folder().absolute(), max_bytes, subfolder=subfolder, fixed_limit=True, progress=progress, **context)
    except (SourceError, FetchError) as error:
        raise type(error)(_clip_lines(error)) from None
    except OSError as error:
        raise FetchError(write_failure(error)) from error
    return _clip(result.to_dict())


def blast_local(sequence=None, database=None, max_hits=None, evalue=None, query=None):
    if not database:
        raise UsageError("Give the database: a FASTA file below the data folder.")
    if bool(query) == bool(sequence):
        raise UsageError("Give exactly one of query (a FASTA file below the data folder) and sequence.")
    folder = core.data_folder().resolve()
    if query:
        query_file = core.data_folder(subfolder=query)
        if query_file.exists() and not query_file.is_file():
            raise UsageError(f"The query {query} is not a regular file.")
        sequence = blast.read_query(query_file, query)
    fasta = core.data_folder(subfolder=database)
    result = blast.search(
        sequence,
        fasta,
        max_hits=blast.DEFAULT_MAX_HITS if max_hits is None else max_hits,
        evalue=blast.DEFAULT_EVALUE if evalue is None else evalue,
        time_limit=blast.time_limit(),
    )
    data = result.to_dict()
    data["database"] = str(Path(fasta).relative_to(folder))
    data["query"] = str(query_file.relative_to(folder)) if query else "sequence"
    return data


def list_sources(sources=None):
    return {"sources": core.list_sources(sources), "tools": sorted(registry.tools())}


def _clip(value):
    if isinstance(value, dict):
        return {key: item if key in UNCUT else _clip(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clip(item) for item in value]
    return value[:TEXT_LIMIT] if isinstance(value, str) else value


def _clip_lines(text):
    return "\n".join(_clip(line) for line in str(text).splitlines())
