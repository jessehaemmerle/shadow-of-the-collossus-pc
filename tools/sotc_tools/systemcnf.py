"""Parse a PS2 SYSTEM.CNF to find the boot ELF on the disc."""

from __future__ import annotations

import dataclasses
import re

_BOOT2 = re.compile(r"^cdrom0:\\+(?P<path>[^;]+)(;\d+)?$", re.IGNORECASE)


@dataclasses.dataclass(frozen=True)
class SystemCnf:
    boot_path: str  # path on the disc, POSIX style, e.g. "SCES_123.45"
    version: str | None
    video_mode: str | None

    @property
    def disc_id(self) -> str:
        """e.g. 'SCES_123.45' -> 'SCES-12345'."""
        name = self.boot_path.rsplit("/", 1)[-1]
        return name.replace("_", "-").replace(".", "")


def parse(text: str) -> SystemCnf:
    values: dict[str, str] = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip().upper()] = value.strip()
    boot = values.get("BOOT2")
    if not boot:
        raise ValueError("SYSTEM.CNF has no BOOT2 line (not a PS2 game disc?)")
    m = _BOOT2.match(boot)
    if not m:
        raise ValueError(f"unexpected BOOT2 value: {boot!r}")
    path = m.group("path").replace("\\", "/").strip("/")
    return SystemCnf(path, values.get("VER"), values.get("VMODE"))
