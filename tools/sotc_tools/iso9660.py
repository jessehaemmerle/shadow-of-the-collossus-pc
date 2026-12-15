"""Minimal, dependency-free ISO 9660 reader for PS2 disc images.

PS2 DVDs carry a plain ISO 9660 file system (often as a UDF bridge), which is
all we need to pull SYSTEM.CNF, the boot ELF and the data files out of a disc
image the user dumped from their own disc.

The image is untrusted input: every offset and length is bounds-checked and
names are sanitised before they touch the host file system.
"""

from __future__ import annotations

import dataclasses
import os
import re
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Iterator

SECTOR = 2048
PVD_SECTOR = 16
FLAG_DIRECTORY = 0x02
FLAG_MULTI_EXTENT = 0x80
MAX_DEPTH = 64

_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\- ]+$")


class IsoError(Exception):
    """Raised when the image is not a readable ISO 9660 file system."""


@dataclasses.dataclass(frozen=True)
class Entry:
    path: str  # POSIX style, no version suffix, e.g. "DATA/FOO.BIN"
    is_dir: bool
    extents: tuple[tuple[int, int], ...]  # (lba, length) pairs

    @property
    def size(self) -> int:
        return sum(length for _, length in self.extents)

    @property
    def lba(self) -> int:
        return self.extents[0][0] if self.extents else 0


def _clean_name(raw: bytes) -> str:
    name = raw.decode("ascii", errors="replace")
    if ";" in name:
        name = name.split(";", 1)[0]
    if name.endswith(".") and "." not in name[:-1]:
        name = name[:-1]  # "FOO." -> "FOO" (ISO files without extension)
    if not name or name in (".", "..") or not _SAFE_NAME.match(name):
        raise IsoError(f"unsafe or invalid file name in image: {raw!r}")
    return name


class IsoImage:
    def __init__(self, fh: BinaryIO):
        self._fh = fh
        fh.seek(0, os.SEEK_END)
        self.image_size = fh.tell()
        pvd = self._read(PVD_SECTOR * SECTOR, SECTOR)
        if pvd[0] != 1 or pvd[1:6] != b"CD001":
            raise IsoError("no ISO 9660 primary volume descriptor at sector 16")
        block = int.from_bytes(pvd[128:130], "little")
        if block != SECTOR:
            raise IsoError(f"unsupported logical block size {block}")
        self.volume_id = pvd[40:72].decode("ascii", errors="replace").strip()
        self._root = self._parse_record(pvd[156:190])
        if self._root is None or not (self._root[2] & FLAG_DIRECTORY):
            raise IsoError("root directory record is invalid")

    @classmethod
    def open(cls, path: Path) -> "IsoImage":
        return cls(open(path, "rb"))

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> "IsoImage":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- low level -----------------------------------------------------
    def _read(self, offset: int, length: int) -> bytes:
        if offset < 0 or length < 0 or offset + length > self.image_size:
            raise IsoError(
                f"read past end of image (offset {offset:#x}, length {length:#x})"
            )
        self._fh.seek(offset)
        data = self._fh.read(length)
        if len(data) != length:
            raise IsoError("short read")
        return data

    @staticmethod
    def _parse_record(rec: bytes):
        if len(rec) < 34 or rec[0] < 34:
            return None
        lba = int.from_bytes(rec[2:6], "little")
        size = int.from_bytes(rec[10:14], "little")
        flags = rec[25]
        name_len = rec[32]
        if 33 + name_len > rec[0]:
            raise IsoError("directory record name overruns record")
        return lba, size, flags, rec[33 : 33 + name_len]

    def _dir_records(self, lba: int, size: int):
        data = self._read(lba * SECTOR, size)
        pos = 0
        while pos < len(data):
            length = data[pos]
            if length == 0:
                # records never cross sector boundaries; skip the padding
                pos = (pos // SECTOR + 1) * SECTOR
                continue
            if pos + length > len(data):
                raise IsoError("directory record overruns directory extent")
            rec = self._parse_record(data[pos : pos + length])
            pos += length
            if rec is None:
                raise IsoError("malformed directory record")
            if rec[3] in (b"\x00", b"\x01"):
                continue  # "." and ".."
            yield rec

    # -- public API ----------------------------------------------------
    def walk(self) -> Iterator[Entry]:
        """Yield every file and directory, depth-first, parents first."""
        seen: set[int] = set()

        def visit(lba: int, size: int, prefix: str, depth: int):
            if depth > MAX_DEPTH:
                raise IsoError("directory tree too deep")
            if lba in seen:
                raise IsoError("directory loop in image")
            seen.add(lba)
            pending: list[tuple[str, int, int]] = []
            pending_name: str | None = None
            for rlba, rsize, flags, raw in self._dir_records(lba, size):
                name = _clean_name(raw)
                path = f"{prefix}{name}"
                if flags & FLAG_DIRECTORY:
                    yield Entry(path, True, ((rlba, rsize),))
                    yield from visit(rlba, rsize, path + "/", depth + 1)
                    continue
                if pending_name is not None and pending_name != path:
                    raise IsoError(f"multi-extent file {pending_name} is truncated")
                pending.append((path, rlba, rsize))
                if flags & FLAG_MULTI_EXTENT:
                    pending_name = path
                    continue
                yield Entry(path, False, tuple((l, s) for _, l, s in pending))
                pending, pending_name = [], None
            if pending:
                raise IsoError(f"multi-extent file {pending[0][0]} is truncated")

        root_lba, root_size, _, _ = self._root
        yield from visit(root_lba, root_size, "", 0)

    def find(self, path: str) -> Entry:
        want = path.strip("/").upper()
        for entry in self.walk():
            if entry.path.upper() == want:
                return entry
        raise FileNotFoundError(path)

    def read_file(self, entry: Entry) -> bytes:
        return b"".join(self._read(lba * SECTOR, size) for lba, size in entry.extents)

    def extract_all(self, dest: Path) -> list[Entry]:
        dest = dest.resolve()
        files = []
        for entry in self.walk():
            target = (dest / PurePosixPath(entry.path)).resolve()
            if dest != target and dest not in target.parents:
                raise IsoError(f"refusing to write outside {dest}: {entry.path}")
            if entry.is_dir:
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "wb") as out:
                for lba, size in entry.extents:
                    remaining, offset = size, lba * SECTOR
                    while remaining:
                        chunk = min(remaining, 8 * 1024 * 1024)
                        out.write(self._read(offset, chunk))
                        offset += chunk
                        remaining -= chunk
            files.append(entry)
        return files
