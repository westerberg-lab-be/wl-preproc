"""What a transfer declares when it finishes a system's files. Frozen interface
— see spec section 3.5, amended 2026-08-15 by spec section 5.

The marker's *existence* is the session-complete signal and that is unchanged:
wl.works' `nas_artifact_observation.complete` reads presence, and presence still
means exactly what it meant. The body is additional, and an empty DONE stays
legal — it means "complete, no integrity data", recorded as `declared_only`
rather than silently treated as verified.
"""

from __future__ import annotations

import datetime
from pathlib import Path, PurePosixPath

import blake3 as _blake3
import yaml
from pydantic import BaseModel, ConfigDict, field_validator

from wl_xpreproc.contracts.paths import SYSTEMS, XCON_DIRNAME

DONE_SCHEMA_VERSION = 1


class FileEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str  # relative to the system directory
    bytes: int
    blake3: str

    @field_validator("path")
    @classmethod
    def _relative_and_contained(cls, value: str) -> str:
        """Every consumer of `DoneMarker.files` joins `path` onto a system
        directory unchecked (`verify.py`: `system_dir / entry.path`), so what
        this rejects is not hypothetical. Two shapes, both reachable with no
        malice at all — a transfer script with a reversed `relpath` call, or
        one that emits an absolute path by accident:

        - `..` anywhere in the path walks back out of the system directory.
        - an absolute path is worse and needs no `..`: `Path.__truediv__`
          discards the left operand entirely when the right one is absolute,
          so `system_dir / "/etc/passwd"` *is* `/etc/passwd`, silently.

        Checked once here rather than at each call site, because a check any
        one consumer forgets to add is a check that does not exist — the
        contract is the one place that protects all of them at once, present
        and future.

        This cannot see a *symlink* planted inside a real system directory
        that a clean, `..`-free relative path resolves through to somewhere
        outside it — that is a property of what is actually on disk at
        verify time, not of this string, and no amount of string validation
        here can close it. What this closes is the string-only escape: no
        `..`, no absolute path, full stop, for every consumer, forever.
        """
        parsed = PurePosixPath(value)
        if parsed.is_absolute():
            raise ValueError(
                f"path must be relative to the system directory, got an absolute "
                f"path: {value!r}"
            )
        if ".." in parsed.parts:
            raise ValueError(f"path must not contain '..' components: {value!r}")
        return value


class DoneMarker(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int
    system: str
    transfer_finished_at: datetime.datetime
    files: list[FileEntry]

    @field_validator("system")
    @classmethod
    def _known_system(cls, value: str) -> str:
        # `xcon` too: the rig's record, whose marker lists its files as a
        # system's does (design spec
        # `2026-10-18-training-records-and-backup-clock-design.md`, amendment 35).
        if value not in (*SYSTEMS, XCON_DIRNAME):
            raise ValueError(f"unknown system: {value!r}, expected from {[*SYSTEMS, XCON_DIRNAME]}")
        return value

    @field_validator("transfer_finished_at")
    @classmethod
    def _must_be_aware(cls, value: datetime.datetime) -> datetime.datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("transfer_finished_at must be timezone-aware")
        return value

    @classmethod
    def from_yaml(cls, text: str) -> DoneMarker:
        return cls.model_validate(yaml.safe_load(text))

    def to_yaml(self) -> str:
        return yaml.safe_dump(self.model_dump(mode="json"), sort_keys=False)


def blake3_file(path: Path, chunk_bytes: int = 4 * 1024 * 1024) -> str:
    """The digest this contract's `blake3` field means.

    Streamed rather than read whole: a SpikeGLX .bin is hundreds of gigabytes
    and `Path.read_bytes()` on one would be an out-of-memory bug rather than a
    slow path.
    """
    digest = _blake3.blake3()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()
