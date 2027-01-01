from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Protocol


class Kind(StrEnum):
    GENOME = "genome"
    READS = "reads"
    VARIANTS = "variants"
    PROTEIN = "protein"
    STRUCTURE = "structure"


@dataclass(frozen=True)
class RemoteFile:
    url: str
    name: str
    bytes: int | None
    md5: str | None
    format: str
    encoding: str = "identity"


@dataclass(frozen=True)
class Item:
    source: str
    accession: str
    kind: Kind
    title: str
    files: tuple[RemoteFile, ...]
    reference: bool = False
    label: str = ""
    details: dict = field(default_factory=dict)

    @property
    def id(self):
        return f"{self.source}:{self.accession}"

    @property
    def total_bytes(self):
        sizes = [file.bytes for file in self.files]
        return None if None in sizes else sum(sizes)

    def to_dict(self):
        data = asdict(self)
        data["kind"] = str(self.kind)
        data["files"] = [asdict(file) for file in self.files]
        return {"id": self.id, **data, "total_bytes": self.total_bytes}


@dataclass(frozen=True)
class Organism:
    taxonomy_id: int
    name: str
    rank: str | None = None

    def __str__(self):
        return f"{self.name} ({self.taxonomy_id})"


@dataclass(frozen=True)
class Query:
    kind: Kind | None = None
    organism: Organism | None = None
    accession: str | None = None
    filters: dict = field(default_factory=dict)


@dataclass
class SourceAnswer:
    items: list
    total: int
    notes: list = field(default_factory=list)
    checked: int | None = None


class Source(Protocol):
    name: str
    kind: Kind

    def accepts(self, accession: str) -> bool: ...

    def find(self, query: Query, client, limit: int) -> SourceAnswer: ...


class Tool(Protocol):
    name: str
    description: str
