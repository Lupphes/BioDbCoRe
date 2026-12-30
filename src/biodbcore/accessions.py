import re

from .errors import UsageError

GENOME = r"GC[AF]_\d{9}\.\d+"
RUN = r"[SED]RR\d{6,}"
VARIANTS = r"ERZ\d{6,}|PRJ[EDN][A-Z]\d+"
PROTEIN = r"[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2}"
REVIEWED = r"reviewed-[1-9]\d*"


def matches(pattern, accession):
    return re.fullmatch(pattern, accession) is not None


def route(accession, sources):
    for source in sources:
        if source.accepts(accession):
            return source
    raise UsageError(f"Unknown accession: {accession}. No installed source accepts it.")
