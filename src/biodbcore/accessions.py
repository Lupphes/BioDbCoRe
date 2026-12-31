import re

from .errors import UsageError

GENOME = r"GC[AF]_\d{9}\.\d+"
RUN = r"[SED]RR\d{6,}"
VARIANTS = r"ERZ\d{6,}|PRJ[EDN][A-Z]\d+"
PROTEIN = r"[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2}"
REVIEWED = r"reviewed-[1-9]\d*"
PDB = r"[1-9][A-Z0-9]{3}"
ALPHAFOLD = rf"AF-(?:{PROTEIN})(?:-[1-9]\d*)?-F[1-9]\d*"
STRUCTURE_BY_ORGANISM = (
    "Structures are found by UniProt accession or PDB id, not by organism. "
    "BioDbCoRe does not map gene or protein names to UniProt accessions: give the accession, for example P00330."
)


def matches(pattern, accession):
    return re.fullmatch(pattern, accession) is not None


def refuse_unless_accepted(source, accession):
    if accession is not None and not source.accepts(accession):
        raise UsageError(f"{accession!r} is not an accession of {source.name}.")


def unknown(accession, sources):
    hint = ""
    if accession != accession.upper() and any(source.accepts(accession.upper()) for source in sources):
        hint = f" Accessions are upper case: {accession.upper()}."
    return UsageError(f"Unknown accession: {accession}. No installed source accepts it.{hint}")
