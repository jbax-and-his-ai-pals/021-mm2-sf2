"""
Verify play/ directory hygiene, test-pack metadata generation, Lua script hygiene,
and play/test_mm2_sf2.cmd --inject-only end-to-end.
"""

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAY_DIR = ROOT / "play"
ROM_PATH = PLAY_DIR / "mm2_sf2.nes"
CMD_PATH = PLAY_DIR / "test_mm2_sf2.cmd"
LUA_PATH = ROOT / "tools" / "build_test_states.lua"
PY_TOOL = ROOT / "tools" / "build_test_states.py"


class TestPlayDirAndSaveStatePack(unittest.TestCase):
    def test_play_dir_contains_only_rom_patch_and_cmd(self):
        names = sorted(p.name for p in PLAY_DIR.iterdir())
        self.assertEqual(names, ["mm2_sf2.ips", "mm2_sf2.nes", "test_mm2_sf2.cmd"])

    def test_build_test_states_meta_only(self):
        res = subprocess.run(
            ["python", str(PY_TOOL), "--write-meta-only"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        sha = hashlib.sha256(ROM_PATH.read_bytes()).hexdigest()
        pack_dir = ROOT / "build" / "test-pack" / sha[:12]
        manifest_path = pack_dir / "manifest.json"
        slots_path = pack_dir / "slots.txt"
        self.assertTrue(manifest_path.is_file())
        self.assertTrue(slots_path.is_file())

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["rom_sha256"], sha)
        self.assertEqual(manifest["pack_id"], sha[:12])
        self.assertEqual(len(manifest["slots"]), 10)

    def test_lua_script_hygiene(self):
        txt = LUA_PATH.read_text(encoding="utf-8")
        self.assertIn("emu.saveSavestate()", txt)
        self.assertIn("emu.loadSavestate(", txt)
        self.assertIn("emu.addEventCallback(", txt)

    def test_cmd_inject_only_with_mock_mesen(self):
        sha = hashlib.sha256(ROM_PATH.read_bytes()).hexdigest()
        pack_dir = ROOT / "build" / "test-pack" / sha[:12]
        pack_dir.mkdir(parents=True, exist_ok=True)
        dummy_mss = pack_dir / "mm2_sf2_1.mss"
        created_dummy = not dummy_mss.exists()
        if created_dummy:
            dummy_mss.write_bytes(b"MSS_TEST_DUMMY")

        try:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                mock_mesen = tmp_path / "Mesen.exe"
                mock_mesen.write_bytes(b"MZ")
                save_dir = tmp_path / "SaveStates"

                env = os.environ.copy()
                env["MESEN_EXE"] = str(mock_mesen)
                env["MESEN_SAVESTATES_DIR"] = str(save_dir)

                res = subprocess.run(
                    ["cmd", "/c", str(CMD_PATH), "--inject-only"],
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, res.stdout + "\n" + res.stderr)
                self.assertTrue((save_dir / "mm2_sf2_1.mss").is_file())
                self.assertIn("Dry-run / inject-only complete", res.stdout)
        finally:
            if created_dummy and dummy_mss.exists():
                dummy_mss.unlink()


if __name__ == "__main__":
    unittest.main()
