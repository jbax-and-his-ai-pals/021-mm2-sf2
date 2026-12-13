# Mega Man 2 × Street Fighter 2 (NES)

A playable NROM-256 iNES ROM (`play/mm2_sf2.nes`) built from scratch in 6502 assembly using a custom Python assembler (`tools/asm6502.py`) and sprites extracted from *Mega Man 2*.

## Requirements

- Python 3
- Clean base ROMs placed in `roms/` (`roms/mm2.nes`, etc.; `roms/` is gitignored)
- Mesen (for `play/test_mm2_sf2.cmd` visual/save-state testing; set `MESEN_EXE` if not in a standard location)

## Build & Test

Build `play/mm2_sf2.nes` and `build/mm2_sf2.sym.json`:

```bash
python src/nes/build_nes_rom.py
```

Run the Python unit test suite:

```bash
python tests/run_tests.py
```

Run the Mesen playtest / state-injection harness:

```cmd
play\test_mm2_sf2.cmd
```

## Documentation & Layout

- [NES ROM Hacking & Development Guidebook](docs/NES-DEVELOPMENT-GUIDE.md)

| Folder | Contents |
| --- | --- |
| `src/nes/` | ROM builder (`build_nes_rom.py`) and MM2 patcher (`patch_mm2.py`) |
| `tools/` | Custom 6502 assembler (`asm6502.py`), asset extractor, and Mesen state builders |
| `tests/` | Automated ROM and test-pack unit tests (`run_tests.py`) |
| `play/` | Built ROM (`mm2_sf2.nes`), IPS patch, and Mesen test runner |
| `docs/` | Development guidebook |
| `roms/` | Base ROMs (gitignored) |
| `build/` | Symbol files and intermediate build output |
