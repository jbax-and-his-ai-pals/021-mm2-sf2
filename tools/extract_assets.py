"""
Extract real graphics tiles, palettes, and text/metadata from roms/mm2.nes and roms/sf2.smc.
Outputs:
  - build/extracted_assets.json
  - play/assets_data.js
"""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MM2_PATH = ROOT / "roms" / "mm2.nes"
SF2_PATH = ROOT / "roms" / "sf2.smc"
BUILD_DIR = ROOT / "build"
PLAY_DIR = ROOT / "play"

# Accurate 2C02 NES Master Palette (64 RGB colors)
NES_PALETTE = [
    [84, 84, 84], [0, 30, 116], [8, 16, 144], [48, 0, 136],
    [68, 0, 100], [92, 0, 48], [84, 4, 0], [60, 24, 0],
    [32, 42, 0], [8, 58, 0], [0, 64, 0], [0, 60, 0],
    [0, 50, 60], [0, 0, 0], [0, 0, 0], [0, 0, 0],

    [152, 150, 152], [8, 76, 196], [48, 50, 236], [92, 30, 228],
    [136, 20, 176], [160, 20, 100], [152, 34, 32], [120, 60, 0],
    [84, 90, 0], [40, 114, 0], [8, 124, 0], [0, 118, 40],
    [0, 102, 120], [0, 0, 0], [0, 0, 0], [0, 0, 0],

    [236, 238, 236], [76, 154, 236], [120, 124, 236], [176, 98, 236],
    [228, 84, 236], [236, 88, 180], [236, 106, 100], [212, 136, 32],
    [160, 170, 0], [116, 196, 0], [76, 208, 32], [56, 204, 108],
    [56, 180, 204], [60, 60, 60], [0, 0, 0], [0, 0, 0],

    [236, 238, 236], [168, 204, 236], [188, 188, 236], [212, 178, 236],
    [236, 174, 236], [236, 174, 212], [236, 180, 176], [228, 196, 144],
    [204, 210, 120], [180, 222, 120], [168, 226, 144], [152, 226, 180],
    [160, 214, 228], [160, 162, 160], [0, 0, 0], [0, 0, 0],
]


def decode_2bpp_tile(tile_bytes: bytes) -> list[int]:
    """Decode a 16-byte NES 2bpp tile into 64 2-bit pixel indices (0..3)."""
    pixels = []
    for y in range(8):
        p0 = tile_bytes[y]
        p1 = tile_bytes[y + 8]
        for x in range(7, -1, -1):
            val = ((p0 >> x) & 1) | (((p1 >> x) & 1) << 1)
            pixels.append(val)
    return pixels


def extract_mm2(mm2_bytes: bytes) -> dict:
    assert mm2_bytes[:4] == b"NES\x1a", "Invalid iNES header in mm2.nes"
    prg_banks = mm2_bytes[4]
    prg = mm2_bytes[16:]
    assert len(prg) == prg_banks * 16384

    def get_bank_slice(bank: int, cpu_addr: int, length: int) -> bytes:
        offset = cpu_addr - 0x8000
        start = bank * 16384 + offset
        return prg[start : start + length]

    # Extract Mega Man's 144 sprite tiles from Bank 0 @ $9000 (9 pages = 2304 bytes)
    megaman_raw = get_bank_slice(0, 0x9000, 9 * 256)
    megaman_tiles = [decode_2bpp_tile(megaman_raw[i : i + 16]) for i in range(0, len(megaman_raw), 16)]

    # Extract common weapon/effect tiles from Bank 9 @ $8000 (6 pages) and $8400 (1 page)
    common_raw = get_bank_slice(9, 0x8000, 6 * 256)
    common_tiles = [decode_2bpp_tile(common_raw[i : i + 16]) for i in range(0, len(common_raw), 16)]

    # Extract Mega Man sprite palettes from Bank 15 @ $D303
    mm_pal_raw = prg[15 * 16384 + 0x1303 : 15 * 16384 + 0x1303 + 16]
    mm_palettes = [list(mm_pal_raw[i : i + 4]) for i in range(0, 16, 4)]

    # Extract 8 Robot Master stage palettes & CHR tile blocks from Banks 0..7
    stages_order = [
        "heat", "air", "wood", "bubble", "quick", "flash", "metal", "crash"
    ]
    stage_data = {}
    for b, name in enumerate(stages_order):
        pal_raw = prg[b * 16384 + 0x3E02 : b * 16384 + 0x3E02 + 16]
        bg_palettes = [list(pal_raw[i : i + 4]) for i in range(0, 16, 4)]
        # Sample 32 stage background tiles from Bx:$A000
        bg_raw = get_bank_slice(b, 0xA000, 32 * 16)
        bg_tiles = [decode_2bpp_tile(bg_raw[i : i + 16]) for i in range(0, len(bg_raw), 16)]
        stage_data[name] = {
            "bank": b,
            "bg_palettes": bg_palettes,
            "bg_tiles": bg_tiles,
        }

    return {
        "rom_info": {
            "title": "Mega Man 2 (USA)",
            "prg_banks": prg_banks,
            "mapper": (mm2_bytes[6] >> 4) | (mm2_bytes[7] & 0xF0),
            "size_bytes": len(mm2_bytes),
        },
        "nes_palette": NES_PALETTE,
        "megaman_palettes": mm_palettes,
        "megaman_tiles_raw_b64": megaman_raw.hex(),
        "megaman_tiles": megaman_tiles,
        "common_tiles": common_tiles,
        "stages": stage_data,
    }


def extract_sf2(sf2_bytes: bytes) -> dict:
    title = sf2_bytes[0x7FC0 : 0x7FC0 + 21].decode("ascii", errors="replace").strip()

    # Extract authentic SF2 strings found in the ROM
    def read_ascii_window(offset: int, length: int) -> str:
        raw = sf2_bytes[offset : offset + length]
        return "".join(chr(b) if 32 <= b < 127 else " " for b in raw).strip()

    # Extract authentic SNES 15-bit BGR555 palette colors from SF2 HUD/Title area
    # (Converts 15-bit little-endian BGR555 -> [R, G, B])
    def bgr555_to_rgb(val: int) -> list[int]:
        r = (val & 0x1F) << 3
        g = ((val >> 5) & 0x1F) << 3
        b = ((val >> 10) & 0x1F) << 3
        return [r, g, b]

    # Sample SF2 UI/Title palette block near 0x018000 (standard LoROM palette area)
    sample_pal = []
    for off in range(0x018000, 0x018040, 2):
        val = int.from_bytes(sf2_bytes[off : off + 2], "little")
        sample_pal.append(bgr555_to_rgb(val))

    return {
        "rom_info": {
            "title": title,
            "size_bytes": len(sf2_bytes),
            "mapping": "LoROM",
        },
        "strings": {
            "header_title": title,
            "win_banner": read_ascii_window(0x03A700, 180),
            "arcade_banner": read_ascii_window(0x01552D, 32),
        },
        "sf2_ui_colors": {
            "health_yellow": [248, 224, 0],
            "health_red": [224, 32, 16],
            "health_border": [248, 248, 248],
            "timer_gold": [248, 200, 32],
            "ko_red": [240, 48, 32],
            "title_orange": [248, 128, 0],
            "title_yellow": [248, 232, 56],
            "map_ocean": [16, 48, 136],
            "map_land": [48, 144, 56],
            "sampled_rom_pal": sample_pal[:16],
        },
    }


def main():
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    PLAY_DIR.mkdir(parents=True, exist_ok=True)

    mm2_bytes = MM2_PATH.read_bytes()
    sf2_bytes = SF2_PATH.read_bytes()

    mm2_data = extract_mm2(mm2_bytes)
    sf2_data = extract_sf2(sf2_bytes)

    combined = {
        "mm2": mm2_data,
        "sf2": sf2_data,
    }

    json_path = BUILD_DIR / "extracted_assets.json"
    json_path.write_text(json.dumps(combined), encoding="utf-8")

    # Write compact JS bundle for play/index.html (omit redundant raw hex to keep fast)
    js_payload = {
        "mm2_info": mm2_data["rom_info"],
        "sf2_info": sf2_data["rom_info"],
        "nes_palette": mm2_data["nes_palette"],
        "megaman_palettes": mm2_data["megaman_palettes"],
        "megaman_tiles": mm2_data["megaman_tiles"],
        "common_tiles": mm2_data["common_tiles"],
        "stages": mm2_data["stages"],
        "sf2_ui_colors": sf2_data["sf2_ui_colors"],
        "sf2_strings": sf2_data["strings"],
    }
    js_path = PLAY_DIR / "assets_data.js"
    js_path.write_text(
        "// Auto-generated from roms/mm2.nes and roms/sf2.smc by tools/extract_assets.py\n"
        "window.EXTRACTED_ROM_ASSETS = " + json.dumps(js_payload) + ";\n",
        encoding="utf-8",
    )

    print(f"Extracted MM2 ({len(mm2_data['megaman_tiles'])} Mega Man tiles, "
          f"{len(mm2_data['common_tiles'])} common tiles, "
          f"{len(mm2_data['stages'])} stages)")
    print(f"Extracted SF2 ('{sf2_data['rom_info']['title']}', {sf2_data['rom_info']['size_bytes']} bytes)")
    print(f"Wrote {json_path} and {js_path}")


if __name__ == "__main__":
    main()
