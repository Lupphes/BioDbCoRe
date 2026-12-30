from dataclasses import dataclass


@dataclass(frozen=True)
class RemoteFile:
    url: str
    name: str
    bytes: int | None
    md5: str | None
    format: str
