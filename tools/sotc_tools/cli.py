"""Command line front end: verify, extract, configure, check.

Everything here works on a disc image the user dumped from their own disc.
Game data never leaves the git-ignored folders (iso/, *.rom, asm/, build/).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import systemcnf
from .iso9660 import IsoError, IsoImage

ROOT = Path(__file__).resolve().parents[2]
DISC_JSON = ROOT / "config" / "disc.json"
DISC_SHA1 = ROOT / "config" / "disc.sha1"
DEFAULT_OUT = ROOT / "iso" / "extracted"

# Sections that are ALLOC in the ELF but are metadata, not game code/data.
# They are left out of the flat image so it matches what splat rebuilds.
OBJCOPY_STRIP = (".reginfo", ".MIPS.abiflags", ".gnu.attributes")
OBJCOPY_CANDIDATES = ("mips-linux-gnu-objcopy", "mipsel-linux-gnu-objcopy", "mips64el-linux-gnu-objcopy")


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_objcopy(explicit: str | None = None) -> str:
    for name in ([explicit] if explicit else OBJCOPY_CANDIDATES):
        if name and shutil.which(name):
            return name
    sys.exit(
        "error: no MIPS objcopy found (tried: "
        + ", ".join([explicit] if explicit else OBJCOPY_CANDIDATES)
        + "). Install binutils-mips-linux-gnu or pass --objcopy."
    )


def load_disc() -> dict:
    if not DISC_JSON.exists():
        sys.exit("error: config/disc.json missing - run `make extract ISO=<your dump>` first")
    return json.loads(DISC_JSON.read_text())


def basename_for(disc: dict) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "", disc["boot_elf"].rsplit("/", 1)[-1])


# -- commands ------------------------------------------------------------
def cmd_verify(args) -> int:
    iso = Path(args.iso)
    digest = sha1_file(iso)
    print(f"{iso.name}: sha1 {digest}, {iso.stat().st_size} bytes")
    if args.record:
        DISC_SHA1.parent.mkdir(parents=True, exist_ok=True)
        DISC_SHA1.write_text(digest + "\n")
        print(f"recorded as reference in {DISC_SHA1.relative_to(ROOT)}")
        return 0
    if not DISC_SHA1.exists():
        print("no reference hash yet; run with --record once you trust this dump")
        return 0
    expected = DISC_SHA1.read_text().split()[0].lower()
    if digest != expected:
        print(f"MISMATCH: expected {expected}", file=sys.stderr)
        return 1
    print("OK: matches the recorded reference dump")
    return 0


def cmd_extract(args) -> int:
    iso_path = Path(args.iso)
    out = Path(args.out)
    try:
        with IsoImage.open(iso_path) as iso:
            cnf = systemcnf.parse(iso.read_file(iso.find("SYSTEM.CNF")).decode("ascii", "replace"))
            files = iso.extract_all(out)
            volume = iso.volume_id
    except (IsoError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    elf = out / cnf.boot_path
    if not elf.is_file():
        print(f"error: boot ELF {cnf.boot_path} named in SYSTEM.CNF is not on the disc", file=sys.stderr)
        return 1
    disc = {
        "disc_id": cnf.disc_id,
        "volume_id": volume,
        "boot_elf": cnf.boot_path,
        "video_mode": cnf.video_mode,
        "version": cnf.version,
        "iso_sha1": sha1_file(iso_path),
        "elf_sha1": sha1_file(elf),
        "file_count": len(files),
    }
    DISC_JSON.parent.mkdir(parents=True, exist_ok=True)
    DISC_JSON.write_text(json.dumps(disc, indent=2) + "\n")
    print(f"extracted {len(files)} files to {out}")
    print(f"disc {disc['disc_id']} ({volume}), boot ELF {cnf.boot_path}, mode {cnf.video_mode}")
    print(f"wrote {DISC_JSON.relative_to(ROOT)}")
    return 0


def cmd_configure(args) -> int:
    disc = load_disc()
    elf = Path(args.extracted) / disc["boot_elf"]
    if sha1_file(elf) != disc["elf_sha1"]:
        print("error: extracted ELF differs from config/disc.json; re-run extract", file=sys.stderr)
        return 1
    name = basename_for(disc)
    objcopy = find_objcopy(args.objcopy)
    rom = ROOT / f"{name}.rom"
    yaml = ROOT / f"{name}.yaml"

    local_elf = ROOT / name  # splat derives every name from the ELF file name
    shutil.copyfile(elf, local_elf)
    try:
        if yaml.exists() and not args.force:
            print(f"{yaml.name} exists, keeping it (use --force to regenerate)")
        else:
            subprocess.run(
                [sys.executable, "-m", "splat", "create_config", name, "--objcopy", objcopy],
                cwd=ROOT,
                check=True,
            )
        strip = [arg for sec in OBJCOPY_STRIP for arg in ("-R", sec)]
        subprocess.run(
            [objcopy, "-O", "binary", "--gap-fill=0x00", *strip, str(local_elf), str(rom)],
            check=True,
        )
    finally:
        local_elf.unlink(missing_ok=True)

    digest = sha1_file(rom)
    text = yaml.read_text()
    text = re.sub(r"(?m)^sha1: *[0-9a-fA-F]*$", f"sha1: {digest}", text, count=1)
    text = text.replace("# name: Your game name here!", f"name: {disc['disc_id']}", 1)
    yaml.write_text(text)
    print(f"target image {rom.name}: sha1 {digest} ({rom.stat().st_size} bytes)")
    print(f"splat config: {yaml.name}")
    return 0


def cmd_check(args) -> int:
    disc = load_disc()
    name = basename_for(disc)
    yaml = ROOT / f"{name}.yaml"
    built = ROOT / "build" / f"{name}.rom"
    m = re.search(r"(?m)^sha1: *([0-9a-fA-F]{40})", yaml.read_text())
    if not m:
        print(f"error: no sha1 in {yaml.name}", file=sys.stderr)
        return 1
    if not built.exists():
        print(f"error: {built.relative_to(ROOT)} not built yet - run `make`", file=sys.stderr)
        return 1
    got, want = sha1_file(built), m.group(1).lower()
    if got != want:
        print(f"{built.name}: NOT MATCHING ({got} != {want})")
        return 1
    print(f"{built.name}: OK (sha1 {got})")
    return 0


def cmd_basename(args) -> int:
    print(basename_for(load_disc()))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sotc_tools", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("verify", help="hash a disc image and compare with config/disc.sha1")
    v.add_argument("iso")
    v.add_argument("--record", action="store_true", help="store this hash as the reference")
    v.set_defaults(func=cmd_verify)

    e = sub.add_parser("extract", help="extract all files and identify the boot ELF")
    e.add_argument("iso")
    e.add_argument("--out", default=str(DEFAULT_OUT))
    e.set_defaults(func=cmd_extract)

    c = sub.add_parser("configure", help="build the flat target image and splat yaml")
    c.add_argument("--extracted", default=str(DEFAULT_OUT))
    c.add_argument("--objcopy")
    c.add_argument("--force", action="store_true", help="regenerate an existing yaml")
    c.set_defaults(func=cmd_configure)

    k = sub.add_parser("check", help="compare build/<name>.rom against the target hash")
    k.set_defaults(func=cmd_check)

    b = sub.add_parser("basename", help="print the project base name (for the Makefile)")
    b.set_defaults(func=cmd_basename)

    args = p.parse_args(argv)
    return args.func(args)
