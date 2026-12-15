import io
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(REPO / "tools"))

CROSS = "mips-linux-gnu-"
SYSTEM_CNF = b"BOOT2 = cdrom0:\\SCES_999.99;1\r\nVER = 1.00\r\nVMODE = PAL\r\n"


def have_binutils() -> bool:
    return all(shutil.which(CROSS + t) for t in ("as", "ld", "objcopy"))


needs_binutils = pytest.mark.skipif(not have_binutils(), reason="MIPS binutils not installed")


def build_fixture_elf(dest: Path) -> Path:
    """Assemble the synthetic R5900 test program (no game code involved)."""
    obj = dest / "game.o"
    elf = dest / "game.elf"
    subprocess.run(
        [CROSS + "as", "-EL", "-march=r5900", "-mabi=eabi", "-o", obj, FIXTURES / "game.s"],
        check=True,
    )
    subprocess.run(
        [CROSS + "ld", "-EL", "-m", "elf32ltsmip", "-T", FIXTURES / "game.ld", "-o", elf, obj],
        check=True,
    )
    return elf


def build_iso(path: Path, files: dict[str, bytes], volume: str = "TESTDISC") -> Path:
    """Write an ISO 9660 image. Keys are ISO paths such as '/DATA/A.BIN;1'."""
    import pycdlib

    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=1, vol_ident=volume)
    made: set[str] = set()
    for iso_path, data in files.items():
        parts = iso_path.strip("/").split("/")
        for i in range(1, len(parts)):
            d = "/" + "/".join(parts[:i])
            if d not in made:
                iso.add_directory(d)
                made.add(d)
        iso.add_fp(io.BytesIO(data), len(data), iso_path)
    iso.write(str(path))
    iso.close()
    return path
