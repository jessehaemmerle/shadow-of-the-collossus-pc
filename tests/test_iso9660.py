import pytest
from conftest import SYSTEM_CNF, build_iso
from sotc_tools import systemcnf
from sotc_tools.iso9660 import IsoError, IsoImage, _clean_name


@pytest.fixture
def iso(tmp_path):
    big = bytes(range(256)) * 40  # spans several sectors
    return build_iso(
        tmp_path / "t.iso",
        {
            "/SYSTEM.CNF;1": SYSTEM_CNF,
            "/SCES_999.99;1": b"\x7fELF fake",
            "/DATA/BIG.BIN;1": big,
            "/DATA/SUB/EMPTY.DAT;1": b"",
        },
    ), big


def test_walk_and_read(iso):
    path, big = iso
    with IsoImage.open(path) as img:
        assert img.volume_id == "TESTDISC"
        entries = {e.path: e for e in img.walk()}
        assert set(entries) == {
            "SYSTEM.CNF", "SCES_999.99", "DATA", "DATA/BIG.BIN", "DATA/SUB", "DATA/SUB/EMPTY.DAT",
        }
        assert entries["DATA"].is_dir and not entries["DATA/BIG.BIN"].is_dir
        assert img.read_file(img.find("data/big.bin")) == big
        assert img.read_file(img.find("DATA/SUB/EMPTY.DAT")) == b""
        with pytest.raises(FileNotFoundError):
            img.find("NOPE.BIN")


def test_extract_all(iso, tmp_path):
    path, big = iso
    out = tmp_path / "out"
    with IsoImage.open(path) as img:
        files = img.extract_all(out)
    assert len(files) == 4
    assert (out / "DATA" / "BIG.BIN").read_bytes() == big
    assert (out / "SYSTEM.CNF").read_bytes() == SYSTEM_CNF


def test_rejects_non_iso(tmp_path):
    p = tmp_path / "junk.iso"
    p.write_bytes(b"\0" * 64 * 1024)
    with pytest.raises(IsoError):
        IsoImage.open(p)


def test_rejects_truncated_image(iso, tmp_path):
    path, _ = iso
    cut = tmp_path / "cut.iso"
    cut.write_bytes(path.read_bytes()[: 18 * 2048])
    with pytest.raises(IsoError):
        with IsoImage.open(cut) as img:
            for e in img.walk():
                if not e.is_dir:
                    img.read_file(e)


@pytest.mark.parametrize("raw", [b"..", b"../X", b"A/B", b"A\\B", b"", b"C:X"])
def test_unsafe_names_rejected(raw):
    with pytest.raises(IsoError):
        _clean_name(raw)


def test_name_cleanup():
    assert _clean_name(b"SCES_123.45;1") == "SCES_123.45"
    assert _clean_name(b"README.;1") == "README"


def test_systemcnf():
    cnf = systemcnf.parse(SYSTEM_CNF.decode())
    assert cnf.boot_path == "SCES_999.99"
    assert cnf.disc_id == "SCES-99999"
    assert cnf.video_mode == "PAL" and cnf.version == "1.00"
    sub = systemcnf.parse("BOOT2=cdrom0:\\GAME\\MAIN.ELF;1")
    assert sub.boot_path == "GAME/MAIN.ELF"
    with pytest.raises(ValueError):
        systemcnf.parse("BOOT = cdrom0:\\PSX.EXE;1")  # PS1 disc
