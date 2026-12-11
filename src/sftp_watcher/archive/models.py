from dataclasses import dataclass


@dataclass(frozen=True)
class ArchiveResult:
    bucket: str
    object_key: str
