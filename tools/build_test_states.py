"""
Generate and validate deterministic Mesen F1-F10 save-state packs for play/mm2_sf2.nes.
Packs are keyed by the ROM's SHA-256 prefix under build/test-pack/<sha256[:12]>/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROM_PATH = ROOT / "play" / "mm2_sf2.nes"
LUA_SCRIPT = ROOT / "tools" / "build_test_states.lua"
TEST_PACK_ROOT = ROOT / "build" / "test-pack"

SLOTS = [
    {"slot": 1,  "key": "F1",  "name": "Title Screen (SF2 PLAY / TOURNEY / WORLD WARRIORS)"},
    {"slot": 2,  "key": "F2",  "name": "Character Select (5x2 World Warriors)"},
    {"slot": 3,  "key": "F3",  "name": "VS Matchup Screen (Mega Man vs Heat Man)"},
    {"slot": 4,  "key": "F4",  "name": "Boss: Mega Man (P-Buster) vs Heat Man"},
    {"slot": 5,  "key": "F5",  "name": "Boss: Heat Man (Atomic Fire) vs Air Man"},
    {"slot": 6,  "key": "F6",  "name": "Boss: Air Man (Air Shooter) vs Wood Man"},
    {"slot": 7,  "key": "F7",  "name": "Boss: Wood Man (Leaf Shield) vs Bubble Man"},
    {"slot": 8,  "key": "F8",  "name": "Boss: Quick Man (Boomerang) vs Flash Man"},
    {"slot": 9,  "key": "F9",  "name": "Boss: Metal Man (Metal Blade) vs Crash Man"},
    {"slot": 10, "key": "F10", "name": "Boss: Dr. Wily (Wily Tech) vs Heat Man"},
]


def find_mesen(cli_path: str | None = None) -> Path | None:
    if cli_path:
        p = Path(cli_path)
        if p.is_file():
            return p
    env_p = os.environ.get("MESEN_EXE")
    if env_p and Path(env_p).is_file():
        return Path(env_p)
    for name in ("Mesen.exe", "Mesen"):
        w = shutil.which(name)
        if w:
            return Path(w)

    local_app = os.environ.get("LOCALAPPDATA", "")
    user_prof = os.environ.get("USERPROFILE", "")
    candidates = [
        Path(local_app) / "Programs" / "Mesen" / "Mesen.exe",
        Path(local_app) / "Mesen" / "Mesen.exe",
        Path(user_prof) / "Documents" / "Mesen2" / "Mesen.exe",
        Path(r"C:\tools\Mesen\Mesen.exe"),
        Path(r"C:\tools\Mesen2\Mesen.exe"),
        Path(r"C:\Program Files\Mesen\Mesen.exe"),
        Path(r"C:\Program Files\Mesen2\Mesen.exe"),
        Path(r"C:\Mesen\Mesen.exe"),
        Path(r"C:\Mesen2\Mesen.exe"),
        Path(user_prof) / "Downloads" / "Mesen.exe",
        Path(user_prof) / "Desktop" / "Mesen.exe",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def write_pack_metadata(pack_dir: Path, rom_sha256: str) -> None:
    pack_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "rom": "play/mm2_sf2.nes",
        "rom_sha256": rom_sha256,
        "pack_id": rom_sha256[:12],
        "slots": [
            {**s, "file": f"mm2_sf2_{s['slot']}.mss"}
            for s in SLOTS
        ],
    }
    (pack_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    lines = [
        f"Mega Fighter II (mm2_sf2.nes) - Test Save States (SHA256: {rom_sha256[:12]})",
        "=" * 70,
    ]
    for s in SLOTS:
        lines.append(f"  {s['key']:<3} -> {s['name']}")
    (pack_dir / "slots.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    TEST_PACK_ROOT.mkdir(parents=True, exist_ok=True)
    (TEST_PACK_ROOT / "latest.txt").write_text(rom_sha256[:12] + "\n", encoding="utf-8")


def write_runner_config(mode: str, pack_dir: Path) -> None:
    out_posix = pack_dir.as_posix()
    cfg_text = (
        "return {\n"
        f'  mode = "{mode}",\n'
        f'  out_dir = "{out_posix}",\n'
        '  rom_stem = "mm2_sf2",\n'
        "}\n"
    )
    (TEST_PACK_ROOT / "runner_config.lua").write_text(cfg_text, encoding="utf-8")


def run_mesen_lua(mesen: Path, mode: str, pack_dir: Path) -> None:
    write_runner_config(mode, pack_dir)
    cmd = [str(mesen), "--testrunner", str(ROM_PATH), str(LUA_SCRIPT)]
    res = subprocess.run(cmd, cwd=str(ROOT))
    if res.returncode != 0:
        raise RuntimeError(f"Mesen {mode} failed with exit code {res.returncode}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build F1-F10 Mesen save states for play/mm2_sf2.nes")
    parser.add_argument("--mesen", help="Path to Mesen.exe")
    parser.add_argument("--write-meta-only", action="store_true", help="Write manifest.json and slots.txt without running Mesen")
    args = parser.parse_args()

    if not ROM_PATH.is_file():
        print(f"ERROR: ROM not found: {ROM_PATH}", file=sys.stderr)
        return 1

    rom_sha256 = hashlib.sha256(ROM_PATH.read_bytes()).hexdigest()
    pack_dir = TEST_PACK_ROOT / rom_sha256[:12]
    write_pack_metadata(pack_dir, rom_sha256)

    if args.write_meta_only:
        print(f"Wrote test-pack metadata to {pack_dir}")
        return 0

    mesen = find_mesen(args.mesen)
    if not mesen:
        print(
            "ERROR: Mesen.exe not found. Pass --mesen <path> or set MESEN_EXE.",
            file=sys.stderr,
        )
        return 1

    print(f"Generating F1-F10 save states using {mesen}...")
    run_mesen_lua(mesen, "generate", pack_dir)
    print("Validating generated save states...")
    run_mesen_lua(mesen, "validate", pack_dir)
    print(f"Done! Pack ready at {pack_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
