"""End to end: disc image -> extract -> configure -> split -> rebuild -> matching check.

Runs on a synthetic disc holding a tiny hand-written R5900 program, so CI
exercises the whole workflow without any game data.
"""

import json
import shutil
import subprocess
import sys

from conftest import REPO, SYSTEM_CNF, build_fixture_elf, build_iso, needs_binutils


@needs_binutils
def test_full_pipeline_matches(tmp_path):
    proj = tmp_path / "proj"
    shutil.copytree(REPO / "tools", proj / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(REPO / "Makefile", proj / "Makefile")

    work = tmp_path / "work"
    work.mkdir()
    elf = build_fixture_elf(work)
    iso = build_iso(
        tmp_path / "disc.iso",
        {"/SYSTEM.CNF;1": SYSTEM_CNF, "/SCES_999.99;1": elf.read_bytes(), "/DATA/X.BIN;1": b"x" * 5000},
    )

    venv_bin = f"PY={sys.executable}"
    def make(*targets):
        return subprocess.run(
            ["make", "-C", str(proj), venv_bin, *targets],
            capture_output=True, text=True,
        )

    r = make(f"ISO={iso}", "extract")
    assert r.returncode == 0, r.stdout + r.stderr
    disc = json.loads((proj / "config" / "disc.json").read_text())
    assert disc["disc_id"] == "SCES-99999" and disc["boot_elf"] == "SCES_999.99"

    for target in ("configure", "split", "check"):
        r = make(target)
        assert r.returncode == 0, f"{target}:\n{r.stdout}\n{r.stderr}"
    assert "OK" in r.stdout

    # A one-byte change in the disassembly must break the match.
    asm = next((proj / "asm").rglob("*.data.s"))
    asm.write_text(asm.read_text().replace("0x00000029", "0x0000002A"))
    r = make("check")
    assert r.returncode != 0 and "NOT MATCHING" in r.stdout
