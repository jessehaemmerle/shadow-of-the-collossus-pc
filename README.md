# shadow-of-the-collossus-pc

Werkzeuge für eine **byte-genaue Dekompilierung** (matching decomp) der
PS2-PAL-Fassung. Langfristiges Ziel ist ein nativer Port für Windows und Linux.

> **Keine Spieldaten im Repo.** Du verwendest deine **eigene** Disc-Kopie
> (`ISO=...`). Alles, was daraus entsteht (ISO, extrahierte Dateien, `*.rom`,
> `asm/`, `assets/`, `build/`), ist in `.gitignore` ausgeschlossen. Ins Repo
> kommen nur Werkzeuge, Konfiguration, Hashes und selbst geschriebener C-Code in
> `src/`.

## Voraussetzungen

- Python ≥ 3.10, `make`
- MIPS-Binutils, z. B. unter Debian/Ubuntu: `sudo apt install binutils-mips-linux-gnu`
- Windows: WSL2 mit Ubuntu verwenden; die Befehle sind dieselben.

## Ablauf

```bash
make setup                               # venv mit splat + spimdisasm
make verify ISO=~/dumps/sotc.iso         # SHA-1 deiner Kopie anzeigen
make verify ISO=~/dumps/sotc.iso record=1  # einmalig als Referenz in config/disc.sha1 speichern
make extract ISO=~/dumps/sotc.iso        # Disc nach iso/extracted/ entpacken, Boot-ELF aus SYSTEM.CNF ermitteln
make configure                           # flaches Zielabbild <ELF>.rom + splat-Konfiguration <ELF>.yaml
make split                               # splat disassembliert nach asm/
make                                     # neu assemblieren und linken nach build/
make check                               # byte-genauer Vergleich mit dem Original
```

`make check` muss nach `make split` sofort **OK** melden. Das ist die
Ausgangsbasis. Ab da wird Funktion für Funktion Assembler durch C in `src/`
ersetzt, und nach jedem Schritt muss `make check` weiter OK melden.

`make test` prüft die Werkzeuge selbst mit einer synthetischen Test-Disc und
einem winzigen, selbst geschriebenen R5900-Programm. Dafür sind keine Spieldaten
nötig; derselbe Test läuft auch in der CI.

## Aufbau

| Pfad | Inhalt |
|---|---|
| `tools/sotc_tools/iso9660.py` | ISO-9660-Leser ohne Abhängigkeiten, mit Prüfung jeder Größe und Position und Schutz vor Pfaden außerhalb des Zielordners |
| `tools/sotc_tools/systemcnf.py` | liest `SYSTEM.CNF` (BOOT2 → Boot-ELF, Disc-ID, PAL/NTSC) |
| `tools/sotc_tools/cli.py` | `verify`, `extract`, `configure`, `check` |
| `Makefile` | Build mit den GNU-Binutils (`-march=r5900`) und splat |
| `tests/` | Unit-Tests und End-to-End-Test der ganzen Kette |

## Stand und Fahrplan

Ehrliche Einordnung: Eine matching decomp eines PS2-Titels dieser Größe ist ein
Projekt über viele Monate. Ein PC-Port kommt **danach**.

1. **Fertig:** Disc entpacken, splat-Konfiguration erzeugen, neu bauen, Abgleich
   per Hash, Tests und CI.
2. **Als Nächstes, mit deiner Disc:** die erzeugte `*.yaml` verfeinern
   (Dateigrenzen, Symbole in `symbol_addrs.txt`, Overlays/IRX-Module), dann
   Ghidra mit den splat-Symbolen einrichten.
3. **Compiler finden:** den passenden EE-GCC (2.9x/3.x) bestimmen und unter
   `EE_CC` einbinden, damit C-Funktionen byte-genau kompilieren.
4. **Dekompilieren:** Funktion für Funktion; Fortschritt wird in Prozent der
   abgeglichenen Bytes gemessen.
5. **PC-Port:** Ersatzschicht für die PS2-Hardware: GS/VU1 auf Vulkan/OpenGL,
   SPU2 auf SDL-Audio, Pad-Eingabe, IOP-Module und Speicherkarte. Die Spiellogik
   wird nativ für x86-64 kompiliert. Die Assets werden zur Laufzeit aus der
   eigenen Disc-Kopie geladen.

Wer das Spiel heute schon unter Windows oder Linux spielen möchte, kann es mit
[PCSX2](https://pcsx2.net) von der eigenen Disc-Kopie starten.
