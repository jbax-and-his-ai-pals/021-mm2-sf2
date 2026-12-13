"""
Patches the literal roms/mm2.nes ROM into Mega Fighter II (MM2 x SF2):
  - Generates a standard IPS patch: play/mm2_sf2.ips
  - Writes the patched ROM:         play/mm2_sf2.nes (262,160 bytes, MMC1)

Features patched directly into roms/mm2.nes:
  1. Bank 13 Title Screen text -> SF2 PLAY / TOURNEY / WORLD WARRIORS
  2. Bank 13 Stage Select ($8015) -> Replaced with even-aligned 5x2 Character Select
     using MM2's real 4x4 portraits, vanilla $0F palettes, vanilla OAM face sprite
     overlays (from Bank 13 $8541), and live Ability readout, followed by the
     Dr. Light / Get-A-Weapon style VS Matchup Screen!
  3. Bank 14 ($8091) -> Bank 15 SF2_BOSS_HOOK ($F2E3):
       - Warps to Boss Corridor ($B0 = 2) right at the Boss Room
       - Enforces single signature ability per fighter (Mega Man = P-Buster only;
         Robot Masters = their own single weapon only!)
"""

from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from asm6502 import Assembler

MM2_PATH = ROOT / "roms" / "mm2.nes"
MM3_PATH = ROOT / "roms" / "mm3.nes"
OUT_ROM = ROOT / "play" / "mm2_sf2.nes"
OUT_IPS = ROOT / "play" / "mm2_sf2.ips"
OUT_SYM = ROOT / "build" / "mm2_sf2.sym.json"


def encode_mm2_text(s: str, width: int | None = None) -> bytes:
    """Encode ASCII into MM2 Stage Select PT1 tile indices (A-Z -> 0x01..0x1A, space -> 0x20 blue BG)."""
    out = []
    for ch in s.upper():
        if "A" <= ch <= "Z":
            out.append(ord(ch) - ord("A") + 1)
        elif ch == ".":
            out.append(0x2E)
        else:
            out.append(0x20)
    if width is not None:
        while len(out) < width:
            out.append(0x20)
        out = out[:width]
    return bytes(out)


# 10 Fighters (5x2 grid) placed on EVEN tile coordinates with exact vanilla BG palette indices:
# BG0=0 (Blue/Cyan/White), BG1=1 (Green/Lime/White), BG2=2 (Wood/Tan/Brown), BG3=3 (Magenta/Gold/Maroon)
FIGHTERS = [
    {"name": "MEGA MAN",   "short": "MEGA",  "ability": "P-BUSTER",    "port": 0x70, "quads": (0, 0, 0, 0), "rc": (4, 2),   "van": None,            "stage": 0},
    {"name": "HEAT MAN",   "short": "HEAT",  "ability": "ATOMIC FIRE", "port": 0x60, "quads": (3, 3, 3, 3), "rc": (4, 8),   "van": (0x3C, 4, 0x30, 0x60), "stage": 0},
    {"name": "AIR MAN",    "short": "AIR",   "ability": "AIR SHOOTER", "port": 0x40, "quads": (0, 0, 0, 0), "rc": (4, 14),  "van": (0x0C, 5, 0x70, 0x20), "stage": 1},
    {"name": "WOOD MAN",   "short": "WOOD",  "ability": "LEAF SHIELD", "port": 0x80, "quads": (2, 2, 2, 2), "rc": (4, 20),  "van": (0x4C, 10, 0xB0, 0x60),"stage": 2},
    {"name": "BUBBLE MAN", "short": "BUBBL", "ability": "BUBBLE LEAD", "port": 0x30, "quads": (1, 1, 1, 1), "rc": (4, 26),  "van": (0x00, 3, 0x30, 0x20), "stage": 3},
    {"name": "QUICK MAN",  "short": "QUICK", "ability": "BOOMERANG",   "port": 0x50, "quads": (3, 3, 3, 3), "rc": (12, 2),  "van": (0x20, 7, 0xB0, 0x20), "stage": 4},
    {"name": "FLASH MAN",  "short": "FLASH", "ability": "TIME STOP",   "port": 0xA0, "quads": (0, 0, 0, 0), "rc": (12, 8),  "van": (0x84, 8, 0x70, 0xA0), "stage": 5},
    {"name": "METAL MAN",  "short": "METAL", "ability": "METAL BLADE", "port": 0x90, "quads": (3, 0, 3, 3), "rc": (12, 14), "van": (0x74, 4, 0x30, 0xA0), "stage": 6},
    {"name": "CRASH MAN",  "short": "CRASH", "ability": "CRASH BOMB",  "port": 0xB0, "quads": (0, 3, 0, 3), "rc": (12, 20), "van": (0xA4, 6, 0xB0, 0xA0), "stage": 7},
    {"name": "DR. WILY",   "short": "WILY",  "ability": "WILY TECH",   "port": 0xC0, "quads": (2, 2, 2, 2), "rc": (12, 26), "van": None,            "stage": 0},
]

STAGE_TO_FIGHTER = [1, 2, 3, 4, 5, 6, 7, 8]

def extract_mm3_megaman_portrait(mm3_bytes: bytes) -> bytes:
    """Extract Mega Man's 32x32 center Stage Select portrait from mm3.nes and adapt to MM2 BG0."""
    mm3_chr = mm3_bytes[16 + mm3_bytes[4] * 16384 :]
    tile_ids = [
        0x1F4C, 0x1F4D, 0x1F4E, 0x1F4F,
        0x1F5C, 0x1F5D, 0x1F5E, 0x1F5F,
        0x1F6C, 0x1F6D, 0x1F6E, 0x1F6F,
        0x1F7C, 0x1F7D, 0x1F7E, 0x1F7F,
    ]
    # Decode to 32x32 grid and swap 2 <-> 3 (MM3: 3=Blue, 2=Cyan -> MM2 BG0: 2=Blue, 3=Cyan)
    grid = [[0] * 32 for _ in range(32)]
    swap = {0: 0, 1: 1, 2: 3, 3: 2}
    for idx, tid in enumerate(tile_ids):
        tr, tc = divmod(idx, 4)
        tb = mm3_chr[tid * 16 : (tid + 1) * 16]
        for y in range(8):
            b0, b1 = tb[y], tb[y + 8]
            for x in range(8):
                v = ((b0 >> (7 - x)) & 1) | (((b1 >> (7 - x)) & 1) << 1)
                grid[tr * 8 + y][tc * 8 + x] = swap[v]

    # Clear rows 24..31 cols 4..27 so zero MM3 placeholder box pixels remain
    for y in range(24, 32):
        for x in range(4, 28):
            grid[y][x] = 0

    # Refine rows 15..23: symmetric anime eyes on black/transparent skin base (SP0 peach face overlays on top!)
    for y in range(15, 24):
        for x in range(9, 23):
            grid[y][x] = 1
    # Nose bridge & lower face set to 0 (Black) in BG0 so SP0 peach-skin OAM sprites color them cleanly
    for y in range(16, 24):
        for x in range(14, 18):
            grid[y][x] = 0
    for y in range(17, 22):
        for x in (10, 11, 12, 19, 20, 21):
            grid[y][x] = 0
        # Cyan bottom iris row
        grid[21][10] = 3
        grid[21][11] = 3
        grid[21][12] = 3
        grid[21][19] = 3
        grid[21][20] = 3
        grid[21][21] = 3
    # Symmetric white catchlight pixel at upper-left of BOTH pupils
    grid[17][10] = 1
    grid[17][19] = 1

    # Helmet cheek-guards curving inward (rows 21..27) so no black gap between helmet and cheeks
    cheek_bounds = {
        21: (4, 8, 23, 27),
        22: (5, 8, 23, 26),
        23: (5, 8, 23, 26),
        24: (6, 8, 23, 25),
        25: (6, 9, 22, 25),
        26: (7, 9, 22, 24),
        27: (8, 10, 21, 23),
    }
    for y, (l0, l1, r0, r1) in cheek_bounds.items():
        for x in range(l0, l1 + 1):
            grid[y][x] = 2
        for x in range(r0, r1 + 1):
            grid[y][x] = 2

    # Curved dark-blue chinstrap / collar on rows 28..29 with cyan center highlight
    for x in range(9, 23):
        grid[28][x] = 2
    for x in range(10, 22):
        grid[29][x] = 2
    grid[29][15] = 3
    grid[29][16] = 3
    # Row 30..31 clean black outline
    for x in range(11, 21):
        grid[30][x] = 0

    charmap = {0: ".", 1: "1", 2: "2", 3: "3"}
    return encode_nes_4x4_portrait(["".join(charmap[v] for v in row) for row in grid])


# Dr. Wily 32x32 BG2 portrait (0=Black, 2=Tan/Skin, 3=Brown; avoid '1'=Green)
# Paired with 6 SP0 OAM tiles ($30..$35) for his longer white Einstein hair tufts and bushy mustache.
DR_WILY_PORTRAIT = [
    "................................",
    "..........000000000000..........",
    "........0022222222222200........",
    ".......022222222222222320.......",
    "......02222222222222233220......",
    ".....0222222222222223332220.....",
    ".....0222222222222233322220.....",
    ".....0322222222222222222230.....",
    ".....0332222222222222222330.....",
    ".....0332222222222222222330.....",
    ".....0222222222222222222220.....",
    "......02222222222222222220......",
    "......02000222222222200020......",
    "......02200002222220000220......",
    "......02222000022000022220......",
    "......02000002022020000020......",
    "......02022002022020022020......",
    "......02000022233222000020......",
    "......02222222322322222220......",
    ".......022222322223222220.......",
    ".......022322233332223220.......",
    ".......022332200002233220.......",
    "........0222222222222220........",
    "........0222222222222220........",
    "........0222222222222220........",
    ".........02220000002220.........",
    ".........02203333330220.........",
    "..........022000000220..........",
    "...........0222332220...........",
    "............00000000............",
    "................................",
    "................................",
]

# 6 SP0 OAM tiles ($30..$35) for Dr. Wily: white ('1') longer Einstein hair tufts + bushy mustache
WILY_OAM_TILES = [
    # 0x30: Upper-left hair tuft (y-1, x+0)
    [
        "...111..",
        ".111111.",
        "11111111",
        "11111111",
        "1111111.",
        "1111111.",
        ".11111..",
        ".1111...",
    ],
    # 0x31: Upper-right hair tuft (y-1, x+24)
    [
        "..111...",
        ".111111.",
        "11111111",
        "11111111",
        ".1111111",
        ".1111111",
        "..11111.",
        "...1111.",
    ],
    # 0x32: Left mustache (y+23, x+8)
    [
        "......11",
        "...11111",
        ".1111111",
        "11111111",
        "1111111.",
        ".1111...",
        "........",
        "........",
    ],
    # 0x33: Right mustache (y+23, x+16)
    [
        "11......",
        "11111...",
        "1111111.",
        "11111111",
        ".1111111",
        "...1111.",
        "........",
        "........",
    ],
    # 0x34: Lower-left flowing hair locks (y+5, x+0)
    [
        ".11111..",
        "111111..",
        "11111...",
        "111111..",
        ".11111..",
        ".1111...",
        "..111...",
        "..11....",
    ],
    # 0x35: Lower-right flowing hair locks (y+5, x+24)
    [
        "..11111.",
        "..111111",
        "...11111",
        "..111111",
        "..11111.",
        "...1111.",
        "...111..",
        "....11..",
    ],
]

# 4 SP0 OAM tiles ($36..$39) for Mega Man's authentic MM3 peach-skin face ('2'=$36 Skin, '3'=$26 Peach)
MM_OAM_FACE_TILES = [
    # 0x36: Top-left (rows 16..23, cols 8..15)
    [
        "......22",
        "......22",
        "......22",
        "......22",
        "......22",
        "......22",
        ".3222222",
        ".3222222",
    ],
    # 0x37: Top-right (rows 16..23, cols 16..23)
    [
        "22......",
        "22......",
        "22......",
        "22......",
        "22......",
        "22......",
        "2222223.",
        "2222223.",
    ],
    # 0x38: Bottom-left (rows 24..31, cols 8..15)
    [
        "..322...",
        "..322222",
        "...32222",
        "........",
        "........",
        "........",
        "........",
        "........",
    ],
    # 0x39: Bottom-right (rows 24..31, cols 16..23)
    [
        "...223..",
        "222223..",
        "22223...",
        "........",
        "........",
        "........",
        "........",
        "........",
    ],
]


def encode_8x8_tile(grid_8x8: list[str]) -> bytes:
    """Convert an 8x8 char grid ('.', '1', '2', '3') into 16-byte NES 2bpp tile."""
    charmap = {".": 0, "0": 0, "1": 1, "2": 2, "3": 3}
    p0, p1 = bytearray(8), bytearray(8)
    for r in range(8):
        for c, ch in enumerate(grid_8x8[r]):
            v = charmap[ch]
            if v & 1:
                p0[r] |= 1 << (7 - c)
            if v & 2:
                p1[r] |= 1 << (7 - c)
    return bytes(p0 + p1)


def encode_nes_4x4_portrait(grid_32x32: list[str]) -> bytes:
    """Convert a 32x32 char grid ('.', '1', '2', '3') into 16 NES 2bpp tiles (256 bytes)."""
    assert len(grid_32x32) == 32 and all(len(r) == 32 for r in grid_32x32)
    charmap = {".": 0, "0": 0, "1": 1, "2": 2, "3": 3}
    out = bytearray()
    for tr in range(4):
        for tc in range(4):
            p0 = bytearray(8)
            p1 = bytearray(8)
            for r in range(8):
                row_str = grid_32x32[tr * 8 + r][tc * 8 : tc * 8 + 8]
                b0 = 0
                b1 = 0
                for c, ch in enumerate(row_str):
                    v = charmap[ch]
                    bit = 7 - c
                    if v & 1:
                        b0 |= 1 << bit
                    if v & 2:
                        b1 |= 1 << bit
                p0[r] = b0
                p1[r] = b1
            out.extend(p0)
            out.extend(p1)
    assert len(out) == 256
    return bytes(out)


def build_patched_oam_tiles(mm2_prg: bytes) -> dict[int, bytes]:
    """Build 6 patched PT0 OAM tiles from Bank 5 $9000 to eliminate 8-sprite scanline overflows."""
    pt0 = mm2_prg[5 * 16384 + 0x1000 : 5 * 16384 + 0x2000]

    def get_tile(t: int) -> list[list[int]]:
        tb = pt0[t * 16 : (t + 1) * 16]
        return [[((tb[r] >> (7 - c)) & 1) | (((tb[r + 8] >> (7 - c)) & 1) << 1) for c in range(8)] for r in range(8)]

    def pack_tile(px: list[list[int]]) -> bytes:
        p0, p1 = bytearray(8), bytearray(8)
        for r in range(8):
            for c in range(8):
                v = px[r][c]
                if v & 1:
                    p0[r] |= 1 << (7 - c)
                if v & 2:
                    p1[r] |= 1 << (7 - c)
        return bytes(p0 + p1)

    # 1. Air Man gem (0x27): shift rows 0..4 down 3 rows -> rows 3..7
    t27 = get_tile(0x27)
    new_27 = [[0] * 8 for _ in range(3)] + t27[:5]

    # 2. Air Man bolts (0x25, 0x26): keep rows 5..7 at rows 5..7 so ny stays at 46 (sl 46..53)
    t25 = get_tile(0x25)
    new_25 = [[0] * 8 for _ in range(5)] + t25[5:8]
    t26 = get_tile(0x26)
    new_26 = [[0] * 8 for _ in range(5)] + t26[5:8]

    # 2b. Wood Man upper cheeks (0x10, 0x11): shift rows 0..2 down to rows 5..7 so ny moves 39->34 (sl 34..41, out of sl 42..46)
    t10 = get_tile(0x10)
    new_10 = [[0] * 8 for _ in range(5)] + t10[:3]
    t11 = get_tile(0x11)
    new_11 = [[0] * 8 for _ in range(5)] + t11[:3]

    # 3. Flash Man ear (0x17 + 0x1A): merge 0x17 rows 2..7 + 0x1A rows 0..1
    t17 = get_tile(0x17)
    t1a = get_tile(0x1A)
    new_17 = t17[2:8] + t1a[0:2]

    # 4. Quick Man face (0x29 cols 6..7 + 0x2A cols 0..7 + 0x2B cols 0..5 -> 16x8 in 0x2A, 0x2B)
    t29 = get_tile(0x29)
    t2a = get_tile(0x2A)
    t2b = get_tile(0x2B)
    new_2a = []
    new_2b = []
    for r in range(8):
        # 0x29 is 4 rows higher than 0x2A/0x2B? No: 0x29..0x2B are all at Y=0x2E (same Y)!
        row16 = [t29[r][6], t29[r][7]] + t2a[r][0:8] + t2b[r][0:6]
        new_2a.append(row16[0:8])
        new_2b.append(row16[8:16])

    return {
        0x27: pack_tile(new_27),
        0x25: pack_tile(new_25),
        0x26: pack_tile(new_26),
        0x17: pack_tile(new_17),
        0x2A: pack_tile(new_2a),
        0x2B: pack_tile(new_2b),
        0x10: pack_tile(new_10),
        0x11: pack_tile(new_11),
        0x0B: pack_tile([[0] * 8] + get_tile(0x0B)[:7]),
    }


def build_vanilla_oam_overlays(mm2_prg: bytes) -> tuple[bytes, list[int], list[int]]:
    """Extract vanilla Stage Select OAM face overlays from Bank 13 $8541 and remap to 5x2 grid.

    Applies scanline-budget optimizations (Air Y-shift, Flash ear merge, Quick face merge)
    so every scanline 0..239 has <= 8 sprites with zero hardware drop.
    Returns (oam_bytes, per_fighter_byte_offsets, per_fighter_byte_counts).
    """
    b13 = mm2_prg[13 * 16384 : 14 * 16384]
    oam = bytearray()
    offs: list[int] = []
    cnts: list[int] = []
    sprites_for_check: list[tuple[int, int, int, int]] = []

    for idx, f in enumerate(FIGHTERS):
        offs.append(len(oam))
        if f["name"] == "DR. WILY":
            nx0 = f["rc"][1] * 8
            ny0 = f["rc"][0] * 8
            wily_sprites = [
                (ny0 - 1, 0x30, 0x00, nx0 + 0),
                (ny0 - 1, 0x31, 0x00, nx0 + 24),
                (ny0 + 5, 0x34, 0x00, nx0 + 0),
                (ny0 + 5, 0x35, 0x00, nx0 + 24),
                (ny0 + 23, 0x32, 0x00, nx0 + 8),
                (ny0 + 23, 0x33, 0x00, nx0 + 16),
    ]
            for ny, tile, attr, nx in wily_sprites:
                oam.extend([ny, tile, attr, nx])
                sprites_for_check.append((ny, tile, attr, nx))
            cnts.append(len(wily_sprites) * 4)
            continue
        if f["name"] == "MEGA MAN":
            nx0 = f["rc"][1] * 8
            ny0 = f["rc"][0] * 8
            mm_sprites = [
                (ny0 + 17, 0x36, 0x00, nx0 + 8),
                (ny0 + 17, 0x37, 0x00, nx0 + 16),
                (ny0 + 25, 0x38, 0x00, nx0 + 8),
                (ny0 + 25, 0x39, 0x00, nx0 + 16),
            ]
            for ny, tile, attr, nx in mm_sprites:
                oam.extend([ny, tile, attr, nx])
                sprites_for_check.append((ny, tile, attr, nx))
            cnts.append(len(mm_sprites) * 4)
            continue
        off, cnt, vx0, vy0 = f["van"]
        new_x0 = f["rc"][1] * 8
        new_y0 = f["rc"][0] * 8
        f_start = len(oam)
        for i in range(cnt):
            y, tile, attr, x = b13[0x0541 + off + i * 4 : 0x0541 + off + (i + 1) * 4]
            ny = (new_y0 + (y - vy0)) & 0xFF
            nx = (new_x0 + (x - vx0)) & 0xFF

            if f["name"] == "AIR MAN":
                if i == 0:
                    ny = (ny - 3) & 0xFF
            elif f["name"] == "BUBBLE MAN":
                if i == 1:
                    ny = (ny - 1) & 0xFF
            elif f["name"] == "WOOD MAN":
                if i in (3, 4):
                    ny = (ny - 5) & 0xFF
            elif f["name"] == "FLASH MAN":
                if i == 3:
                    continue  # merged into sprite 0 (tile 0x17)
            elif f["name"] == "QUICK MAN":
                if i == 2:
                    continue  # merged into sprites 3 & 4 (tiles 0x2A, 0x2B)
                elif i == 3:
                    nx = (new_x0 + 6) & 0xFF
                elif i == 4:
                    nx = (new_x0 + 14) & 0xFF

            oam.extend([ny, tile, attr, nx])
            sprites_for_check.append((ny, tile, attr, nx))
        cnts.append(len(oam) - f_start)

    # Verify <= 8 sprites on every scanline 0..239
    for sl in range(240):
        hitting = sum(1 for ny, _, _, _ in sprites_for_check if ny <= sl < ny + 8)
        assert hitting <= 8, f"Scanline {sl} has {hitting} sprites (> 8)!"

    return bytes(oam), offs, cnts


# Demo Box Origin: Row 20..23, Cols 2..5 -> X=16 ($10), Y=160 ($A0)
DEMO_BOX_X = 16
DEMO_BOX_Y = 160

# Bank/address slots (all verified $FF padding < $BFE0) for the 10 x 256B fighter BG CHR blocks
DEMO_CHR_SLOTS = [
    (0, 0xB4D0),  # 0: Mega Man
    (1, 0xB4F0),  # 1: Heat Man
    (3, 0xB4F0),  # 2: Air Man
    (4, 0xB4F0),  # 3: Wood Man
    (5, 0xB4E0),  # 4: Bubble Man
    (6, 0xB4A0),  # 5: Quick Man
    (6, 0xBC20),  # 6: Flash Man
    (6, 0xBE70),  # 7: Metal Man
    (7, 0xB4E0),  # 8: Crash Man
    (7, 0xBE70),  # 9: Dr. Wily
]

# BG palette index (0..3) for each fighter's 32x32 demo box
DEMO_BG_PAL = [0, 3, 0, 2, 1, 3, 0, 3, 3, 0]

# SP3 palette (3 colors: $0373..$0375) per fighter - all with C1=$0F (black outline) matching MM2
DEMO_SP3_PAL = [
    (0x0F, 0x2C, 0x11),  # 0: Mega Man (Black, Cyan, Blue - Buster arm)
    (0x0F, 0x28, 0x16),  # 1: Heat Man (Black, Gold, Orange-Red - Atomic Fire)
    (0x0F, 0x30, 0x2C),  # 2: Air Man (Black, White, Cyan - Air Shooter)
    (0x0F, 0x29, 0x19),  # 3: Wood Man (Black, Lime, Green - Leaf Shield)
    (0x0F, 0x30, 0x2C),  # 4: Bubble Man (Black, White, Cyan - Bubble Lead)
    (0x0F, 0x30, 0x15),  # 5: Quick Man (Black, White, Magenta - Quick Boomerang)
    (0x0F, 0x30, 0x2C),  # 6: Flash Man (Black, White, Cyan - Time Stopper)
    (0x0F, 0x30, 0x28),  # 7: Metal Man (Black, White, Gold - Metal Blade)
    (0x0F, 0x30, 0x16),  # 8: Crash Man (Black, White, Orange-Red - Crash Bomb)
    (0x0F, 0x28, 0x16),  # 9: Dr. Wily (Black, Gold, Orange-Red - Wily Tech)
]


def _pack_8x8_ints(px: list[list[int]]) -> bytes:
    p0, p1 = bytearray(8), bytearray(8)
    for r in range(8):
        for c in range(8):
            v = px[r][c]
            if v & 1:
                p0[r] |= 1 << (7 - c)
            if v & 2:
                p1[r] |= 1 << (7 - c)
    return bytes(p0 + p1)


def _pack_32x32_ints(grid: list[list[int]]) -> bytes:
    out = bytearray()
    for tr in range(4):
        for tc in range(4):
            tile = [grid[tr * 8 + r][tc * 8 : tc * 8 + 8] for r in range(8)]
            out.extend(_pack_8x8_ints(tile))
    assert len(out) == 256
    return bytes(out)


def _crop_8x8_tile(pts: list[tuple[int, int, int]], ox: int, oy: int, bx: int, by: int) -> bytes:
    """Pack pixels falling inside 8x8 box (bx..bx+7, by..by+7) relative to (ox, oy) into 16B NES tile."""
    ftile = [[0] * 8 for _ in range(8)]
    for x, y, v in pts:
        tx, ty = (x + ox) - bx, (y + oy) - by
        if 0 <= tx < 8 and 0 <= ty < 8:
            ftile[ty][tx] = v
    return _pack_8x8_ints(ftile)


def build_demo_fighter_sprites(mm2_prg: bytes) -> tuple[list[bytes], bytes, list[list[tuple[int, int, int, int]]]]:
    """Build 10x 256B right-facing 32x32 BG sprites, 15x 16B OAM overlay tiles ($60..$6E),
    and per-fighter OAM overlay sprite lists [(y, tile, attr, x), ...]."""
    b10 = mm2_prg[10 * 16384 : 11 * 16384]
    b13 = mm2_prg[13 * 16384 : 14 * 16384]
    mm_chr = mm2_prg[0 * 16384 + 0x1000 : 0 * 16384 + 0x2000]

    bg_chrs: list[bytes] = []
    ovl_tiles: list[bytes] = []  # $60..$67 (8 primary face tiles), $68..$6A (Air Gold), $6B..$6E (Crash White+Face)
    ovl_lists: list[list[tuple[int, int, int, int]]] = [[] for _ in range(10)]

    # --- 0: Mega Man (Bank 10 fid=0x03, H-flipped to face right) ---
    lo, hi = b10[0x0003], b10[0x0203]
    off = (lo | (hi << 8)) - 0x8000
    cnt, pid = b10[off], b10[off + 1]
    poff = (b10[0x0400 + pid] | (b10[0x0500 + pid] << 8)) - 0x8000
    mm_body: list[tuple[int, int, int]] = []
    mm_face: list[tuple[int, int, int]] = []
    for i in range(cnt):
        t, a = b10[off + 2 + i * 2], b10[off + 3 + i * 2]
        dy, dx = b10[poff + 2 + i * 2], b10[poff + 3 + i * 2]
        dy = dy - 256 if dy >= 128 else dy
        dx = dx - 256 if dx >= 128 else dx
        tb = mm_chr[t * 16 : (t + 1) * 16]
        for r in range(8):
            for c in range(8):
                v = ((tb[r] >> (7 - c)) & 1) | (((tb[r + 8] >> (7 - c)) & 1) << 1)
                if v:
                    fx = -(dx + c)
                    fy = dy + r
                    if (a & 3) == 1:
                        mm_face.append((fx, fy, v))
                    else:
                        mm_body.append((fx, fy, v))
    all_x = [x for x, _, _ in mm_body]
    all_y = [y for _, y, _ in mm_body]
    ox = (32 - (max(all_x) - min(all_x) + 1)) // 2 - min(all_x)
    oy = 31 - max(all_y)
    grid = [[0] * 32 for _ in range(32)]
    mm_cmap = {0: 0, 1: 0, 2: 3, 3: 2}
    for x, y, v in mm_body:
        gx, gy = x + ox, y + oy
        if 0 <= gx < 32 and 0 <= gy < 32:
            grid[gy][gx] = mm_cmap[v]
    bg_chrs.append(_pack_32x32_ints(grid))
    fx0 = min(x for x, _, _ in mm_face) + ox
    fy0 = min(y for _, y, _ in mm_face) + oy
    ovl_tiles.append(_crop_8x8_tile(mm_face, ox, oy, fx0, fy0))
    ovl_lists[0].append((DEMO_BOX_Y + fy0, 0x60, 0x00, DEMO_BOX_X + fx0))

    # --- 1..8: Robot Masters from Bank 13 Boss Intro standing metasprites ---
    rm_specs = [
        (0, 0x00, {0: 0, 1: 0, 2: 1, 3: 2}),  # 1: Heat Man (BG3)
        (1, 0x1B, {0: 0, 1: 0, 2: 3, 3: 2}),  # 2: Air Man (BG0: Blue + Cyan; Gold via SP1)
        (2, 0x23, {0: 0, 1: 0, 2: 2, 3: 3}),  # 3: Wood Man (BG2: Tan/Brown + Green leaves; White eyes via SP0)
        (3, 0x04, {0: 0, 1: 0, 2: 1, 3: 3}),  # 4: Bubble Man (BG1)
        (4, 0x07, {0: 0, 1: 0, 2: 1, 3: 2}),  # 5: Quick Man (BG3)
        (5, 0x10, {0: 0, 1: 0, 2: 1, 3: 2}),  # 6: Flash Man (BG0)
        (6, 0x17, {0: 0, 1: 0, 2: 1, 3: 2}),  # 7: Metal Man (BG3)
        (7, 0x1F, {0: 0, 1: 0, 2: 3, 3: 2}),  # 8: Crash Man (BG3: Red/Magenta, ZERO Gold; White+Face via SP0)
    ]
    air_gold_px: list[tuple[int, int, int]] = []
    air_ox = air_oy = 0
    crash_sp0_px: list[tuple[int, int, int]] = []
    crash_ox = crash_oy = 0

    for s, mid, cmap in rm_specs:
        f_idx = s + 1
        chr_buf = bytearray(6 * 256)
        for p in range(6):
            hi_p = b13[0x0671 + s * 6 + p]
            bk_p = b13[0x06A1 + s * 6 + p]
            p_off = bk_p * 16384 + (hi_p - 0x80) * 256
            chr_buf[p * 256 : (p + 1) * 256] = mm2_prg[p_off : p_off + 256]
        mlo, mhi = b13[0x07ED + mid], b13[0x0816 + mid]
        moff = (mlo | (mhi << 8)) - 0x8000
        mcnt = b13[moff]
        body_px: list[tuple[int, int, int]] = []
        face_px: list[tuple[int, int, int]] = []
        gold_px: list[tuple[int, int, int]] = []
        white_px: list[tuple[int, int, int]] = []
        for i in range(mcnt - 1, -1, -1):
            dy, t, a, dx = b13[moff + 1 + i * 4 : moff + 1 + (i + 1) * 4]
            dy = dy - 256 if dy >= 128 else dy
            dx = dx - 256 if dx >= 128 else dx
            pal = a & 3
            hflip = bool(a & 0x40)
            vflip = bool(a & 0x80)
            ti = t - 0xA0
            if not (0 <= ti < 96):
                continue
            tb = chr_buf[ti * 16 : (ti + 1) * 16]
            for r in range(8):
                sr = 7 - r if vflip else r
                for c in range(8):
                    sc = 7 - c if hflip else c
                    v = ((tb[sr] >> (7 - sc)) & 1) | (((tb[sr + 8] >> (7 - sc)) & 1) << 1)
                    if v:
                        fx = -(dx + c)
                        fy = dy + r
                        if pal == 3:
                            body_px.append((fx, fy, cmap[v]))
                            if s == 1 and v == 2:
                                gold_px.append((fx, fy, 2))
                            elif s == 7 and v == 2:
                                white_px.append((fx, fy, 1))
                        elif s == 2 and pal == 2:
                            if v == 3:
                                body_px.append((fx, fy, 1))
                            elif v == 2:
                                face_px.append((fx, fy, 1))
                        elif pal == 1:
                            face_px.append((fx, fy, v))
        all_x = [x for x, _, _ in body_px] + [x for x, _, _ in face_px]
        all_y = [y for _, y, _ in body_px] + [y for _, y, _ in face_px]
        ox = (32 - (max(all_x) - min(all_x) + 1)) // 2 - min(all_x)
        oy = 31 - max(all_y)
        grid = [[0] * 32 for _ in range(32)]
        for x, y, v in body_px:
            gx, gy = x + ox, y + oy
            if 0 <= gx < 32 and 0 <= gy < 32:
                grid[gy][gx] = v
        bg_chrs.append(_pack_32x32_ints(grid))

        if s == 1:
            air_gold_px, air_ox, air_oy = gold_px, ox, oy
        if s == 7:
            crash_sp0_px = white_px + face_px
            crash_ox, crash_oy = ox, oy

        if s != 7 and face_px:
            fx0 = min(x for x, _, _ in face_px) + ox
            fy0 = min(y for _, y, _ in face_px) + oy
            tid = 0x60 + len(ovl_tiles)
            ovl_tiles.append(_crop_8x8_tile(face_px, ox, oy, fx0, fy0))
            ovl_lists[f_idx].append((DEMO_BOX_Y + fy0, tid, 0x00, DEMO_BOX_X + fx0))

    # --- 9: Dr. Wily in Wily Saucer (BG0: 1=White dome, 2=Blue hull, 3=Cyan trim) ---
    wily_saucer = [
        "................................",
        "................................",
        "................................",
        "................................",
        "..........1111111111............",
        "........11333333333311..........",
        ".......13311..........1.........",
        "......131..............1........",
        ".....131................1.......",
        ".....13..................1......",
        ".....1...................1......",
        ".....1...................1......",
        "....12222222222222222222221.....",
        "...1233333333333333333333321....",
        "..122222222222222222222222221...",
        ".1223312223312223312223312222111",
        ".1223312223312223312223312222331",
        ".1222222222222222222222222222331",
        "..122222222222222222222222222111",
        "...12222222222222222222222221...",
        "....112222222222222222222211....",
        "......11111111111111111111......",
        ".......1221..........1221.......",
        "........11............11........",
        "................................",
        "................................",
        "................................",
        "................................",
        "................................",
        "................................",
        "................................",
        "................................",
    ]
    bg_chrs.append(encode_nes_4x4_portrait(wily_saucer))
    wily_pilot = [
        ".11..11.",
        "11222211",
        ".120202.",
        "..22222.",
        "..21112.",
        "...222..",
        "..33333.",
        ".333333.",
    ]
    tid = 0x60 + len(ovl_tiles)
    ovl_tiles.append(encode_8x8_tile(wily_pilot))
    ovl_lists[9].append((DEMO_BOX_Y + 6, tid, 0x00, DEMO_BOX_X + 12))

    # --- Air Man 3 SP1 (Gold $28) chest fan + cannon overlays ---
    for bx, by in [(14, 15), (21, 15), (24, 18)]:
        tid = 0x60 + len(ovl_tiles)
        ovl_tiles.append(_crop_8x8_tile(air_gold_px, air_ox, air_oy, bx, by))
        ovl_lists[2].append((DEMO_BOX_Y + by, tid, 0x01, DEMO_BOX_X + bx))

    # --- Crash Man 4 SP0 (White+Skin+Peach) overlays ---
    for bx, by in [(11, 9), (19, 9), (24, 17), (12, 21)]:
        tid = 0x60 + len(ovl_tiles)
        ovl_tiles.append(_crop_8x8_tile(crash_sp0_px, crash_ox, crash_oy, bx, by))
        ovl_lists[8].append((DEMO_BOX_Y + by, tid, 0x00, DEMO_BOX_X + bx))

    assert len(bg_chrs) == 10 and len(ovl_tiles) == 15
    return bg_chrs, b"".join(ovl_tiles), ovl_lists


def build_demo_oam_and_floor_tiles(mm2_prg: bytes) -> tuple[bytes, bytes]:
    """Extract 31 authentic MM2 projectile/effect OAM tiles ($40..$5E = 496B) + 1 floor BG tile ($E0 = 16B)."""
    b0_chr = mm2_prg[0 * 16384 + 0x1000 : 0 * 16384 + 0x2000]
    b5 = mm2_prg[5 * 16384 : 6 * 16384]

    def b0_t(t: int) -> bytes:
        return b0_chr[t * 16 : (t + 1) * 16]

    def b5_t(hi: int, t: int) -> bytes:
        off = (hi - 0x80) * 256 + t * 16
        return b5[off : off + 16]

    def hflip_tile(tb: bytes) -> bytes:
        out = bytearray(16)
        for r in range(8):
            b0, b1 = tb[r], tb[r + 8]
            nb0 = nb1 = 0
            for c in range(8):
                if (b0 >> c) & 1:
                    nb0 |= 1 << (7 - c)
                if (b1 >> c) & 1:
                    nb1 |= 1 << (7 - c)
            out[r] = nb0
            out[r + 8] = nb1
        return bytes(out)

    proj_tiles: list[bytes] = [
        b0_t(0x69),              # $40: P-Buster lemon (Bank 0 $9690)
        hflip_tile(b0_t(0x0F)),  # $41: Mega Buster extended arm (Bank 0 $90F0 H-flipped)
        b5_t(0x9A, 0x08),        # $42: Atomic Fire frame 0 (Bank 5 $9A80)
        b5_t(0x9A, 0x09),        # $43: Atomic Fire frame 1 (Bank 5 $9A90)
        b5_t(0x99, 0x00),        # $44: Air Shooter f0 TL (Bank 5 $9900)
        b5_t(0x99, 0x01),        # $45: Air Shooter f0 TR (Bank 5 $9910)
        b5_t(0x99, 0x02),        # $46: Air Shooter f0 BL (Bank 5 $9920)
        b5_t(0x99, 0x03),        # $47: Air Shooter f0 BR (Bank 5 $9930)
        b5_t(0x99, 0x04),        # $48: Air Shooter f1 TL (Bank 5 $9940)
        b5_t(0x99, 0x05),        # $49: Air Shooter f1 TR (Bank 5 $9950)
        b5_t(0x99, 0x06),        # $4A: Air Shooter f1 BL (Bank 5 $9960)
        b5_t(0x99, 0x07),        # $4B: Air Shooter f1 BR (Bank 5 $9970)
        b5_t(0x9C, 0x00),        # $4C: Leaf Shield (Bank 5 $9C00)
        b5_t(0x98, 0x00),        # $4D: Bubble Lead TL (Bank 5 $9800)
        b5_t(0x98, 0x01),        # $4E: Bubble Lead TR/BL/BR (Bank 5 $9810)
        b5_t(0x98, 0x0A),        # $4F: Quick Boomerang f0 (Bank 5 $98A0)
        b5_t(0x98, 0x0B),        # $50: Quick Boomerang f1 (Bank 5 $98B0)
        b5_t(0x9A, 0x0C),        # $51: Time Stopper star f0 (Bank 5 $9AC0)
        b5_t(0x9A, 0x0D),        # $52: Time Stopper star f1 (Bank 5 $9AD0)
        b5_t(0x98, 0x0C),        # $53: Metal Blade f0 TL (Bank 5 $98C0)
        b5_t(0x98, 0x0D),        # $54: Metal Blade f0 TR (Bank 5 $98D0)
        b5_t(0x98, 0x0E),        # $55: Metal Blade f1 TL (Bank 5 $98E0)
        b5_t(0x98, 0x0F),        # $56: Metal Blade f1 TR (Bank 5 $98F0)
        b5_t(0x9B, 0x00),        # $57: Crash Bomb TL (Bank 5 $9B00)
        b5_t(0x9B, 0x01),        # $58: Crash Bomb TR (Bank 5 $9B10)
        b5_t(0x9B, 0x02),        # $59: Crash Bomb BL (Bank 5 $9B20)
        b5_t(0x9B, 0x03),        # $5A: Crash Bomb BR (Bank 5 $9B30)
        b0_t(0x83),              # $5B: MM2 Explosion f0 (Bank 0 $9830)
        b0_t(0x84),              # $5C: MM2 Explosion f1 (Bank 0 $9840)
        b0_t(0x6A),              # $5D: Wily plasma orb (Bank 0 $96A0)
        b0_t(0x86),              # $5E: Muzzle spark (Bank 0 $9860)
    ]
    assert len(proj_tiles) == 31

    floor_tile = encode_8x8_tile([
        "33333333",
        "11122233",
        "22222222",
        "........",
        "........",
        "........",
        "........",
        "........",
    ])
    return b"".join(proj_tiles), floor_tile


def build_5x2_nametable() -> bytes:
    """Build even-aligned 5x2 Character Select nametable (rows 0..25 = 832 bytes)."""
    nt = bytearray([0x20] * (26 * 32))

    # Row 2: vanilla 0x21 white triple-stripes flanking "PLAYER SELECT"
    nt[2 * 32 : 2 * 32 + 8] = bytes([0x21] * 8)
    nt[2 * 32 + 8 : 2 * 32 + 24] = encode_mm2_text(" PLAYER SELECT  ", 16)
    nt[2 * 32 + 24 : 2 * 32 + 32] = bytes([0x21] * 8)

    # Light-blue/teal horizontal striping (0x2C / 0x2D) behind portrait rows
    for base_r in (5, 13):
        nt[base_r * 32 + 0] = 0x2C
        nt[base_r * 32 + 31] = 0x2C
        nt[(base_r + 1) * 32 + 0] = 0x2D
        nt[(base_r + 1) * 32 + 31] = 0x2D

    for f in FIGHTERS:
        row, col = f["rc"]
        base = f["port"]
        # Vanilla 6x6 bevel frame around 4x4 portrait
        nt[(row - 1) * 32 + col - 1 : (row - 1) * 32 + col + 5] = bytes([0x22, 0x23, 0x23, 0x23, 0x23, 0x24])
        for pr in range(4):
            rr = (row + pr) * 32 + col
            if col == 2 and pr in (1, 2):
                nt[rr - 1] = 0x26 if pr == 1 else 0x27
            else:
                nt[rr - 1] = 0x25
            for pc in range(4):
                nt[rr + pc] = base + pr * 4 + pc
            nt[rr + 4] = 0x2B
        nt[(row + 4) * 32 + col - 1 : (row + 4) * 32 + col + 5] = bytes([0x28, 0x29, 0x29, 0x29, 0x29, 0x2A])

        lbl_row = row + 5
        nt[lbl_row * 32 + col - 1 : lbl_row * 32 + col + 5] = encode_mm2_text(f["short"], 6)

    # Expanded Bottom Details Panel (rows 19..25): 4x4 demo sprite box on left + FIGHTER/ABILITY + firing lane
    nt[19 * 32 + 1 : 19 * 32 + 31] = bytes([0x22] + [0x23] * 28 + [0x24])
    for rr in (20, 21, 22, 23, 24):
        nt[rr * 32 + 1] = 0x25
        nt[rr * 32 + 30] = 0x2B
    nt[21 * 32 + 0] = 0x2C
    nt[21 * 32 + 1] = 0x26
    nt[21 * 32 + 31] = 0x2C
    nt[22 * 32 + 0] = 0x2D
    nt[22 * 32 + 1] = 0x27
    nt[22 * 32 + 31] = 0x2D
    nt[25 * 32 + 1 : 25 * 32 + 31] = bytes([0x28] + [0x29] * 28 + [0x2A])

    # Left 4x4 demo character box (rows 20..23, cols 2..5 -> PT1 tiles $D0..$DF)
    for dr in range(4):
        for dc in range(4):
            nt[(20 + dr) * 32 + 2 + dc] = 0xD0 + dr * 4 + dc
    # Stage floor strip on row 24 (cols 2..29 -> PT1 tile $E0)
    nt[24 * 32 + 2 : 24 * 32 + 30] = bytes([0xE0] * 28)

    # Right side labels on rows 20..21 (cols 8..15)
    nt[20 * 32 + 8 : 20 * 32 + 16] = encode_mm2_text("FIGHTER:", 8)
    nt[21 * 32 + 8 : 21 * 32 + 16] = encode_mm2_text("ABILITY:", 8)
    return bytes(nt)


def build_5x2_attrs() -> bytes:
    """Build 64-byte attribute table ($23C0..$23FF) with per-quadrant palettes on even 4x4 portraits."""
    grid = [[0] * 16 for _ in range(15)]
    for f in FIGHTERS:
        row, col = f["rc"]
        tl, tr, bl, br = f["quads"]
        ar0, ac0 = row // 2, col // 2
        grid[ar0][ac0] = tl
        grid[ar0][ac0 + 1] = tr
        grid[ar0 + 1][ac0] = bl
        grid[ar0 + 1][ac0 + 1] = br

    attrs = bytearray(64)
    for br in range(8):
        for bc in range(8):
            tl = grid[br * 2][bc * 2]
            tr = grid[br * 2][bc * 2 + 1]
            bl = grid[br * 2 + 1][bc * 2] if br * 2 + 1 < 15 else 0
            br_v = grid[br * 2 + 1][bc * 2 + 1] if br * 2 + 1 < 15 else 0
            attrs[br * 8 + bc] = tl | (tr << 2) | (bl << 4) | (br_v << 6)
    return bytes(attrs)


def make_ips_patch(orig: bytes, patched: bytes) -> bytes:
    assert len(orig) == len(patched)
    out = bytearray(b"PATCH")
    i = 0
    n = len(orig)
    while i < n:
        if orig[i] != patched[i]:
            start = i
            chunk = bytearray()
            while i < n and (orig[i] != patched[i] or (i + 1 < n and orig[i + 1] != patched[i + 1])) and len(chunk) < 0xFFFF:
                chunk.append(patched[i])
                i += 1
            if start == 0x454F46:
                start -= 1
                chunk = bytes([patched[start]]) + chunk
            out += start.to_bytes(3, "big")
            out += len(chunk).to_bytes(2, "big")
            out += chunk
        else:
            i += 1
    out += b"EOF"
    return bytes(out)


def apply_ips_patch(orig: bytes, ips: bytes) -> bytes:
    assert ips[:5] == b"PATCH"
    buf = bytearray(orig)
    pos = 5
    while pos < len(ips):
        if ips[pos : pos + 3] == b"EOF":
            break
        offset = int.from_bytes(ips[pos : pos + 3], "big")
        pos += 3
        size = int.from_bytes(ips[pos : pos + 2], "big")
        pos += 2
        if size == 0:
            rle_len = int.from_bytes(ips[pos : pos + 2], "big")
            val = ips[pos + 2]
            pos += 3
            buf[offset : offset + rle_len] = bytes([val]) * rle_len
        else:
            buf[offset : offset + size] = ips[pos : pos + size]
            pos += size
    return bytes(buf)


def build_patched_rom():
    orig = MM2_PATH.read_bytes()
    assert orig[:4] == b"NES\x1a" and len(orig) == 262160
    rom = bytearray(orig)
    prg = orig[16:]

    def write_bank(bank: int, cpu_addr: int, data: bytes):
        base = 0x8000 if bank < 15 else 0xC000
        off = 16 + bank * 16384 + (cpu_addr - base)
        rom[off : off + len(data)] = data

    def write_ff_bank(bank: int, cpu_addr: int, data: bytes):
        limit = 0xFFE0 if bank == 15 else 0xBFE0
        assert cpu_addr + len(data) <= limit, f"Bank {bank} write overflow: ${cpu_addr + len(data):04X} > ${limit:04X}"
        base = 0x8000 if bank < 15 else 0xC000
        off = 16 + bank * 16384 + (cpu_addr - base)
        assert all(b == 0xFF for b in orig[off : off + len(data)]), f"Bank {bank} ${cpu_addr:04X} is not all $FF!"
        assert rom[off : off + len(data)] == orig[off : off + len(data)], f"Bank {bank} ${cpu_addr:04X} overlaps earlier write!"
        rom[off : off + len(data)] = data

    # 1. Bank 13 Title Screen SF2 Branding
    write_bank(13, 0xAF3D, b"SF2@PLAY")
    write_bank(13, 0xAF49, b"TOURNEY@")
    write_bank(13, 0xAF94, b"WORLD@WARRIORS")

    # 2. Bank 11 Custom CHR at $AAAF (free space: $AAAF..$AE00 = 849 bytes)
    b11_base = 0xAAAF
    b11_data = bytearray()
    b11_addrs = {}

    def add_b11(name: str, data: bytes):
        b11_addrs[name] = b11_base + len(b11_data)
        b11_data.extend(data)

    add_b11("MM_CHR", extract_mm3_megaman_portrait(MM3_PATH.read_bytes()))
    add_b11("WILY_CHR", encode_nes_4x4_portrait(DR_WILY_PORTRAIT))
    patched_oam = build_patched_oam_tiles(prg)
    oam_tile_order = [0x27, 0x25, 0x26, 0x17, 0x2A, 0x2B, 0x10, 0x11, 0x0B]
    add_b11("PATCHED_OAM", b"".join(patched_oam[t] for t in oam_tile_order))
    add_b11("WILY_OAM_CHR", b"".join(encode_8x8_tile(g) for g in WILY_OAM_TILES))
    add_b11("MM_OAM_CHR", b"".join(encode_8x8_tile(g) for g in MM_OAM_FACE_TILES))
    assert b11_base + len(b11_data) <= 0xAE00, f"Bank 11 overflow: {len(b11_data)}"
    write_bank(11, b11_base, bytes(b11_data))

    # 3. Bank 10 Data Tables at $BB36 (free space: $BB36..$BFFF = 1194 bytes)
    b10_base = 0xBB36
    b10_data = bytearray()
    b10_addrs = {}

    def add_b10(name: str, data: bytes):
        b10_addrs[name] = b10_base + len(b10_data)
        b10_data.extend(data)

    oam_overlays, oam_offs, oam_cnts = build_vanilla_oam_overlays(prg)
    demo_bg_chrs, demo_ovl_tiles, demo_ovl_lists = build_demo_fighter_sprites(prg)
    demo_proj_tiles, demo_floor_tile = build_demo_oam_and_floor_tiles(prg)

    # Write 10x 256B demo fighter BG CHR blocks into verified $FF slots
    for (bk, addr), chr_bytes in zip(DEMO_CHR_SLOTS, demo_bg_chrs):
        write_ff_bank(bk, addr, chr_bytes)

    # Write Bank 6 demo OAM/floor tiles ($40..$5E = 496B + $60..$6E = 240B + floor $E0 = 16B)
    write_ff_bank(6, 0xB616, demo_proj_tiles[:224])          # 14 tiles ($40..$4D)
    write_ff_bank(6, 0xB716, demo_proj_tiles[224:448])       # 14 tiles ($4E..$5B)
    write_ff_bank(6, 0xB816, demo_proj_tiles[448:] + demo_floor_tile)  # 3 tiles ($5C..$5E) + floor ($E0) = 64B
    write_ff_bank(6, 0xB856, demo_ovl_tiles[:160])             # 10 overlay tiles ($60..$69 = 160B)
    write_ff_bank(6, 0xBD20, demo_ovl_tiles[160:])             # 5 overlay tiles ($6A..$6E = 80B)

    # Write Bank 6 SF2_UPL_B6_DEMO at $B916 (free space: $B916..$BA00 = 234B)
    asm6 = Assembler(0xB916)
    for ln in [
        ".ORG $B916",
        "SF2_UPL_B6_DEMO:",
        "  BIT $2002",
        "  LDA #$04",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDX #$00",
        "UPL_DP1:",
        "  LDA $B616,X",
        "  STA $2007",
        "  INX",
        "  CPX #$E0",
        "  BNE UPL_DP1",
        "  LDX #$00",
        "UPL_DP2:",
        "  LDA $B716,X",
        "  STA $2007",
        "  INX",
        "  CPX #$E0",
        "  BNE UPL_DP2",
        "  LDX #$00",
        "UPL_DP3:",
        "  LDA $B816,X",
        "  STA $2007",
        "  INX",
        "  CPX #$30",
        "  BNE UPL_DP3",
        "  BIT $2002",
        "  LDA #$06",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDX #$00",
        "UPL_DFC:",
        "  LDA $B856,X",
        "  STA $2007",
        "  INX",
        "  CPX #$A0",
        "  BNE UPL_DFC",
        "  LDX #$00",
        "UPL_DFC2:",
        "  LDA $BD20,X",
        "  STA $2007",
        "  INX",
        "  CPX #$50",
        "  BNE UPL_DFC2",
        "  BIT $2002",
        "  LDA #$1E",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDX #$00",
        "UPL_FLR:",
        "  LDA $B846,X",
        "  STA $2007",
        "  INX",
        "  CPX #$10",
        "  BNE UPL_FLR",
        "  RTS",
    ]:
        asm6.emit(ln)
    b6_buf = asm6.assemble(16384, 0x8000)
    b6_len = asm6.pc - 0xB916
    write_ff_bank(6, 0xB916, bytes(b6_buf[0xB916 - 0x8000 : 0xB916 - 0x8000 + b6_len]))

    add_b10("NT_5X2", build_5x2_nametable())        # 832 bytes
    add_b10("ATTR_5X2", build_5x2_attrs())          # 64 bytes
    add_b10("OAM_FACES", oam_overlays)              # 204 bytes (51 sprites)
    add_b10("F_FRM_IDLE", bytes([0x00, 0x99, 0xD6, 0x52, 0xC9, 0xA4, 0xC5, 0xD3, 0x33, 0xE4]))
    add_b10("F_FRM_W1",   bytes([0x00, 0x9A, 0xD5, 0x53, 0xCA, 0xA5, 0xC6, 0xD4, 0x34, 0xE5]))
    add_b10("F_FRM_W2",   bytes([0x00, 0x9B, 0xD6, 0x54, 0xCB, 0xA6, 0xC7, 0xD3, 0x35, 0xE4]))
    add_b10("F_FRM_JMP",  bytes([0x00, 0x9C, 0xD5, 0x53, 0xCC, 0xA7, 0xC8, 0xD4, 0x36, 0xE6]))
    # 1052 + 64 = 1116 bytes! Put NAMES/ABILITIES in Bank 15 (has 460+ bytes free!)

    assert b10_base + len(b10_data) <= 0xBFE0, f"Bank 10 overflow: {len(b10_data)}"
    write_bank(10, b10_base, bytes(b10_data))

    # 3. Bank 15 Code + tables at $F2E3 (free space: $F2E3..$F8FF = 1565 bytes)
    asm = Assembler(0xF2E3)
    lines = [
        ".ORG $F2E3",
        # --- SF2_BOSS_HOOK: called from Bank 14 $8091 ---
        "SF2_BOSS_HOOK:",
        "  LDA $2A",
        "  CMP #$08",
        "  BCS HOOK_WILY",
        "  LDX #$02",
        "  STX $B0",
        "  LDX $06E0",
        "  CPX #$0A",
        "  BCC F_OK",
        "  LDX #$00",
        "F_OK:",
        "  LDA WEAP_MASK,X",
        "  STA $9A",
        "  LDA WEAP_ID,X",
        "  STA $A9",
        "  RTS",
        "HOOK_WILY:",
        "  LDX #$03",
        "  STX $B0",
        "  RTS",

        # --- SF2_LOAD_P1_CHR: copies 6 pages from $0120..$0125 (HI) & $0126..$012B (BK) to PPU $0000 ---
        "SF2_LOAD_P1_CHR:",
        "  BIT $2002",
        "  LDA #$00",
        "  STA $2006",
        "  STA $2006",
        "  STA $08",
        "  STA $02",
        "PL_CHR_LOOP:",
        "  LDX $02",
        "  LDA $0120,X",
        "  STA $09",
        "  LDA $0126,X",
        "  JSR $C000",
        "  LDY #$00",
        "PL_PG_LOOP:",
        "  LDA ($08),Y",
        "  STA $2007",
        "  INY",
        "  BNE PL_PG_LOOP",
        "  INC $02",
        "  LDA $02",
        "  CMP #$06",
        "  BNE PL_CHR_LOOP",
        "  LDA #$0E",
        "  JSR $C000",
        "  RTS",

        # --- SF2_DRAW_P1: called from Bank 15 $CDF0 and $CDA0 ---
        "SF2_DRAW_P1:",
        "  CPX #$00",
        "  BNE P1_VANILLA",
        "  LDA $06E0",
        "  BEQ P1_VANILLA",
        "  CMP #$0A",
        "  BCC P1_CUSTOM",
        "P1_VANILLA:",
        "  LDY $0400,X",
        "  RTS",
        "P1_CUSTOM:",
        "  PLA",
        "  PLA",
        "  LDX $06E0",
        "  LDA $0400",
        "  CMP #$04",
        "  BCC P1_IDLE",
        "  CMP #$0C",
        "  BCC P1_WALK",
        f"  LDA ${b10_addrs['F_FRM_JMP']:04X},X",
        "  JMP P1_GOT_FRM",
        "P1_IDLE:",
        f"  LDA ${b10_addrs['F_FRM_IDLE']:04X},X",
        "  JMP P1_GOT_FRM",
        "P1_WALK:",
        "  LDA $1C",
        "  AND #$08",
        "  BNE P1_WALK2",
        f"  LDA ${b10_addrs['F_FRM_W1']:04X},X",
        "  JMP P1_GOT_FRM",
        "P1_WALK2:",
        f"  LDA ${b10_addrs['F_FRM_W2']:04X},X",
        "P1_GOT_FRM:",
        "  TAY",
        "  LDA $8100,Y",
        "  STA $08",
        "  LDA $8300,Y",
        "  STA $09",
        "  LDY #$00",
        "  LDA ($08),Y",
        "  STA $04",
        "  INY",
        "  LDA ($08),Y",
        "  TAY",
        "  LDA $8400,Y",
        "  STA $0A",
        "  LDA $8500,Y",
        "  STA $0B",
        "  SEC",
        "  LDA $0460",
        "  SBC $1F",
        "  STA $00",
        "  LDA $0440",
        "  SBC $20",
        "  LDA $04A0",
        "  STA $01",
        "  LDA $0420",
        "  AND #$40",
        "  EOR #$40",
        "  STA $02",
        "  LDA #$02",
        "  STA $07",
        "P1_SPR_LOOP:",
        "  LDX $06",
        "  LDY $07",
        "  LDA ($08),Y",
        "  CMP #$A0",
        "  BCC P1_TILE_OK",
        "  SEC",
        "  SBC #$A0",
        "P1_TILE_OK:",
        "  STA $0201,X",
        "  CLC",
        "  LDA ($0A),Y",
        "  ADC $01",
        "  STA $0200,X",
        "  INY",
        "  LDA ($08),Y",
        "  AND #$FC",
        "  EOR $02",
        "  STA $0202,X",
        "  LDA $02",
        "  BEQ P1_NO_XFLIP",
        "  LDA ($0A),Y",
        "  TAY",
        "  LDA $8600,Y",
        "  JMP P1_GOT_DX",
        "P1_NO_XFLIP:",
        "  LDA ($0A),Y",
        "P1_GOT_DX:",
        "  CLC",
        "  BMI P1_DX_NEG",
        "  ADC $00",
        "  BCC P1_DX_OK",
        "  BCS P1_HIDE_SPR",
        "P1_DX_NEG:",
        "  ADC $00",
        "  BCS P1_DX_OK",
        "P1_HIDE_SPR:",
        "  LDA #$F8",
        "  STA $0200,X",
        "  BNE P1_NEXT_SPR",
        "P1_DX_OK:",
        "  STA $0203,X",
        "  CLC",
        "  TXA",
        "  ADC #$04",
        "  STA $06",
        "  BEQ P1_OAM_FULL",
        "P1_NEXT_SPR:",
        "  INC $07",
        "  INC $07",
        "  DEC $04",
        "  BNE P1_SPR_LOOP",
        "  CLC",
        "  RTS",
        "P1_OAM_FULL:",
        "  SEC",
        "  RTS",

        # --- Helper: Multiply A by 12 -> A ---
        "MUL12:",
        "  ASL A",
        "  ASL A",
        "  STA $00",
        "  ASL A",
        "  CLC",
        "  ADC $00",
        "  RTS",

        # --- Helper: Draw 4x4 Portrait at PPU ($01=hi, $02=lo), $03=port_base ---
        "DRAW_PORTRAIT:",
        "  LDY #$00",
        "DP_ROW:",
        "  BIT $2002",
        "  LDA $01",
        "  STA $2006",
        "  LDA $02",
        "  STA $2006",
        "  LDX #$04",
        "DP_COL:",
        "  LDA $03",
        "  STA $2007",
        "  INC $03",
        "  DEX",
        "  BNE DP_COL",
        "  LDA $02",
        "  CLC",
        "  ADC #$20",
        "  STA $02",
        "  BCC DP_NC",
        "  INC $01",
        "DP_NC:",
        "  INY",
        "  CPY #$04",
        "  BNE DP_ROW",
        "  RTS",

        # --- SF2_WORLD_SELECT: jumped from Bank 13 $8015 (Even-Aligned 5x2 Select) ---
        "SF2_WORLD_SELECT:",
        "  LDA #$10",
        "  STA $F7",
        "  STA $2000",
        "  LDA #$06",
        "  STA $F8",
        "  STA $2001",
        "  LDA #$00",
        "  STA $1E",
        "  STA $1F",
        "  STA $20",
        "  STA $21",
        "  STA $22",
        "  STA $FC",
        "  STA $FD",
        "  STA $1B",
        "  JSR $C644",          # Load MM2 Stage Select CHR (A=0)

        # Upload custom Mega Man ($1700), Dr. Wily ($1C00), and 6 patched OAM tiles from Bank 11
        "  LDA #$0B",
        "  JSR $C000",          # Bank 11
        "  BIT $2002",
        "  LDA #$17",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        f"  LDA #<${b11_addrs['MM_CHR']:04X}",
        "  STA $08",
        f"  LDA #>${b11_addrs['MM_CHR']:04X}",
        "  STA $09",
        "  LDY #$00",
        "UPL_MM:",
        "  LDA ($08),Y",
        "  STA $2007",
        "  INY",
        "  BNE UPL_MM",

        "  BIT $2002",
        "  LDA #$1C",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        f"  LDA #<${b11_addrs['WILY_CHR']:04X}",
        "  STA $08",
        f"  LDA #>${b11_addrs['WILY_CHR']:04X}",
        "  STA $09",
        "  LDY #$00",
        "UPL_WI:",
        "  LDA ($08),Y",
        "  STA $2007",
        "  INY",
        "  BNE UPL_WI",

        # Upload 8 patched OAM tiles (16 bytes each) via compact table loop
        "  LDA #$00",
        "  STA $00",
        "UPL_PO_LP:",
        "  LDX $00",
        "  LDA PATCH_OAM_TIDS,X",
        "  PHA",
        "  LSR A",
        "  LSR A",
        "  LSR A",
        "  LSR A",
        "  BIT $2002",
        "  STA $2006",
        "  PLA",
        "  AND #$0F",
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  STA $2006",
        "  TXA",
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  TAX",
        "  LDY #$10",
        "UPL_PO_B:",
        f"  LDA ${b11_addrs['PATCHED_OAM']:04X},X",
        "  STA $2007",
        "  INX",
        "  DEY",
        "  BNE UPL_PO_B",
        "  INC $00",
        "  LDA $00",
        "  CMP #$09",
        "  BNE UPL_PO_LP",

        # Upload 6 Dr. Wily + 4 Mega Man OAM tiles (160 bytes) to PT0 $0300..$039F (tiles $30..$39)
        "  BIT $2002",
        "  LDA #$03",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDX #$00",
        "UPL_WO:",
        f"  LDA ${b11_addrs['WILY_OAM_CHR']:04X},X",
        "  STA $2007",
        "  INX",
        "  CPX #$A0",
        "  BNE UPL_WO",

        # Upload Bank 6 Demo OAM tiles ($40..$51 -> $0400..$051F, $58..$61 -> $0580..$061F) & Floor BG ($E0 -> $1E00)
        "  LDA #$06",
        "  JSR $C000",          # Bank 6
        "  JSR $B916",          # Bank 6 SF2_UPL_B6_DEMO

        "  LDA #$0A",
        "  JSR $C000",          # Bank 10

        # Upload crisp 8x8 corner cursor tile to PT0 $0FF0 (tile 0xFF)
        "  BIT $2002",
        "  LDA #$0F",
        "  STA $2006",
        "  LDA #$F0",
        "  STA $2006",
        "  LDX #$00",
        "UPL_CUR:",
        "  LDA CUR_TILE,X",
        "  STA $2007",
        "  INX",
        "  CPX #$10",
        "  BNE UPL_CUR",

        # Load Vanilla Stage Select Palettes ($0F black BG + boss colors + skin OAM)
        "  BIT $2002",
        "  LDA #$3F",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDX #$00",
        "UPL_PAL:",
        "  LDA PAL_VANILLA,X",
        "  STA $0356,X",
        "  STA $2007",
        "  INX",
        "  CPX #$20",
        "  BNE UPL_PAL",

        # Clear all Nametables ($2000..$2FFF) with 0x20 (MM2 Blue BG)
        "  BIT $2002",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDA #$20",
        "  LDX #$00",
        "  LDY #$10",
        "CLS_NT:",
        "  STA $2007",
        "  INX",
        "  BNE CLS_NT",
        "  DEY",
        "  BNE CLS_NT",

        # Upload 5x2 Character Select Nametable (832 bytes = $0340)
        "  BIT $2002",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        f"  LDA #<${b10_addrs['NT_5X2']:04X}",
        "  STA $08",
        f"  LDA #>${b10_addrs['NT_5X2']:04X}",
        "  STA $09",
        "  LDX #$03",
        "  LDY #$00",
        "UPL_NT1:",
        "  LDA ($08),Y",
        "  STA $2007",
        "  INY",
        "  BNE UPL_NT1",
        "  INC $09",
        "  DEX",
        "  BNE UPL_NT1",
        "UPL_NT2:",
        "  LDA ($08),Y",
        "  STA $2007",
        "  INY",
        "  CPY #$40",
        "  BNE UPL_NT2",

        # Row 27 ($2360..$237F): full-width 0x21 white triple-stripe
        "  BIT $2002",
        "  LDA #$23",
        "  STA $2006",
        "  LDA #$60",
        "  STA $2006",
        "  LDA #$21",
        "  LDX #$20",
        "UPL_R27:",
        "  STA $2007",
        "  DEX",
        "  BNE UPL_R27",

        # Upload 64-byte Attribute Table ($23C0..$23FF)
        "  BIT $2002",
        "  LDA #$23",
        "  STA $2006",
        "  LDA #$C0",
        "  STA $2006",
        "  LDX #$00",
        "UPL_ATTR:",
        f"  LDA ${b10_addrs['ATTR_5X2']:04X},X",
        "  STA $2007",
        "  INX",
        "  CPX #$40",
        "  BNE UPL_ATTR",

        # Clear all 64 OAM slots ($0200..$02FF) to $F8 before copying portrait overlays
        "  LDX #$00",
        "  LDA #$F8",
        "CLR_OAM_ALL:",
        "  STA $0200,X",
        "  INX",
        "  BNE CLR_OAM_ALL",

        # Copy vanilla Robot Master OAM face overlays into $0204.. ($0200..0203 = cursor)
        "  LDX #$00",
        "CPY_OAM:",
        f"  LDA ${b10_addrs['OAM_FACES']:04X},X",
        "  STA $0204,X",
        "  INX",
        f"  CPX #${len(oam_overlays):02X}",
        "  BNE CPY_OAM",

        # Initialize selected fighter's Name ($2291), Ability ($22B1), Attrs ($23E8), Demo CHR ($1D00), SP3 Pal
        "  LDX $06E0",
        "  CPX #$0A",
        "  BCC INIT_F_OK",
        "  LDX #$00",
        "  STX $06E0",
        "INIT_F_OK:",
        "  LDA #$0E",
        "  JSR $C000",          # Bank 14
        "  JSR $BE14",          # SF2_INIT_F0

        "  LDX $06E0",
        "  BIT $2002",
        "  LDA #$23",
        "  STA $2006",
        "  LDA #$E8",
        "  STA $2006",
        "  LDA DEMO_ATTR_E8,X",
        "  STA $2007",
        "  LDA DEMO_ATTR_E9,X",
        "  STA $2007",

        # Upload initial fighter's 256B Demo BG CHR to PT1 $1D00..$1DFF
        "  LDA DEMO_CHR_LO,X",
        "  STA $08",
        "  LDA DEMO_CHR_HI,X",
        "  STA $09",
        "  LDA DEMO_CHR_BK,X",
        "  JSR $C000",
        "  BIT $2002",
        "  LDA #$1D",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDY #$00",
        "INIT_DCHR:",
        "  LDA ($08),Y",
        "  STA $2007",
        "  INY",
        "  BNE INIT_DCHR",

        # Set initial SP3 palette ($0373..$0375)
        "  LDX $06E0",
        "  LDA DEMO_SP3_1,X",
        "  STA $0373",
        "  LDA DEMO_SP3_2,X",
        "  STA $0374",
        "  LDA DEMO_SP3_3,X",
        "  STA $0375",

        # Init VBlank queue = 0 (done) & Demo state = ready, idle, timer = 45 frames
        "  LDA #$00",
        "  STA $04",
        "  STA $06E2",
        "  LDA #$01",
        "  STA $06E7",
        "  LDA #$2D",
        "  STA $06E1",

        "  BIT $2002",
        "  LDA #$00",
        "  STA $2005",
        "  STA $2005",
        "  LDA #$90",
        "  STA $F7",
        "  STA $2000",
        "  LDA #$1E",
        "  STA $F8",
        "  STA $2001",

        # --- Character Select Input Loop (100% flicker-free via NMI $D1DF strip uploader) ---
        "CS_LOOP:",
        "  JSR $C0AB",
        "  LDX $06E0",
        "  CPX #$0A",
        "  BCC CS_IDX_OK",
        "  LDX #$00",
        "  STX $06E0",
        "CS_IDX_OK:",

        # VBlank strip queue ($04 = 11..1): never disables $2001 or writes $2006/$2007 mid-frame!
        "  LDA $04",
        "  BNE Q_CHK47",
        "  JMP SKIP_TXT",
        "Q_CHK47:",
        "  LDA $47",
        "  BEQ Q_DISPATCH",
        "  JMP SKIP_TXT",
        "Q_DISPATCH:",
        "  LDA $04",
        "  CMP #$0B",
        "  BEQ Q_NAME",
        "  CMP #$0A",
        "  BEQ Q_ABIL",
        "  CMP #$09",
        "  BNE Q_NOT_ATTR",
        "  JMP Q_ATTR",
        "Q_NOT_ATTR:",
        # $04 = 8..1 -> stream 32 bytes of Demo BG CHR to PT1 $1D00 + (8 - $04)*32
        "  LDA #$08",
        "  SEC",
        "  SBC $04",
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  STA $02",
        "  CLC",
        "  LDA DEMO_CHR_LO,X",
        "  ADC $02",
        "  STA $08",
        "  LDA DEMO_CHR_HI,X",
        "  ADC #$00",
        "  STA $09",
        "  LDA DEMO_CHR_BK,X",
        "  JSR $C000",
        "  LDY #$1F",
        "Q_CHR_LP:",
        "  LDA ($08),Y",
        "  STA $03B8,Y",
        "  DEY",
        "  BPL Q_CHR_LP",
        "  LDA #$1D",
        "  STA $03B6",
        "  LDA $02",
        "  STA $03B7",
        "  LDA #$20",
        "  STA $47",
        "  DEC $04",
        "  BNE Q_NOT_DONE",
        "  LDA #$01",
        "  STA $06E7",
        "Q_NOT_DONE:",
        "  JMP SKIP_TXT",

        "Q_NAME:",
        "  LDA #$0E",
        "  JSR $C000",
        "  JSR $BE17",          # SF2_Q_NAME
        "  DEC $04",
        "  JMP SKIP_TXT",

        "Q_ABIL:",
        "  LDA #$0E",
        "  JSR $C000",
        "  JSR $BE1A",          # SF2_Q_ABIL
        "  DEC $04",
        "  JMP SKIP_TXT",

        "Q_ATTR:",
        "  LDA DEMO_ATTR_E8,X",
        "  STA $03B8",
        "  LDA DEMO_ATTR_E9,X",
        "  STA $03B9",
        "  LDA #$23",
        "  STA $03B6",
        "  LDA #$E8",
        "  STA $03B7",
        "  LDA #$02",
        "  STA $47",
        "  DEC $04",

        "SKIP_TXT:",
        "  LDA #$07",
        "  JSR $C000",
        "  JSR $BC13",          # Bank 7 DEMO_UPDATE
        "  LDX $06E0",

        # Draw blinking corner cursor sprite (tile 0xFF) at top-left of 6x6 frame
        "  SEC",
        "  LDA GRID_Y,X",
        "  SBC #$08",
        "  STA $0200",
        "  LDA #$FF",
        "  STA $0201",
        "  LDA #$00",
        "  STA $0202",
        "  SEC",
        "  LDA GRID_X,X",
        "  SBC #$08",
        "  STA $0203",

        # Check D-pad
        "  LDA $27",
        "  AND #$80",
        "  BEQ CHK_L",
        "  INX",
        "  CPX #$0A",
        "  BCC SAV_IDX",
        "  LDX #$00",
        "  JMP SAV_IDX",
        "CHK_L:",
        "  LDA $27",
        "  AND #$40",
        "  BEQ CHK_D",
        "  DEX",
        "  BPL SAV_IDX",
        "  LDX #$09",
        "  JMP SAV_IDX",
        "CHK_D:",
        "  LDA $27",
        "  AND #$20",
        "  BEQ CHK_U",
        "  TXA",
        "  CLC",
        "  ADC #$05",
        "  CMP #$0A",
        "  BCC SAV_A",
        "  SBC #$0A",
        "SAV_A:",
        "  TAX",
        "  JMP SAV_IDX",
        "CHK_U:",
        "  LDA $27",
        "  AND #$10",
        "  BEQ CHK_GO",
        "  TXA",
        "  SEC",
        "  SBC #$05",
        "  BPL SAV_A",
        "  CLC",
        "  ADC #$0A",
        "  JMP SAV_A",
        "SAV_IDX:",
        "  STX $06E0",
        "  LDA #$0B",
        "  STA $04",
        "  LDA #$00",
        "  STA $06E7",
        "  STA $06E2",
        "  LDA #$2D",
        "  STA $06E1",
        "  LDA DEMO_SP3_1,X",
        "  STA $0373",
        "  LDA DEMO_SP3_2,X",
        "  STA $0374",
        "  LDA DEMO_SP3_3,X",
        "  STA $0375",
        "  LDA #$2F",
        "  JSR $C051",
        "CHK_GO:",
        "  LDA $27",
        "  AND #$09",
        "  BNE GO_VS",
        "  JMP CS_LOOP",
        "GO_VS:",
        "  LDA #$00",
        "  STA $47",

        # --- Fighter Selected -> Choose Opponent & Show Polished VS Matchup Screen (Bank 7 $8A80) ---
        "  LDA #$3A",
        "  JSR $C051",
        "  LDA #$07",
        "  JSR $C000",
        "  JSR $8A80",
        "  LDA #$B4",
        "  STA $00",
        "VS_WAIT:",
        "  JSR $C0AB",
        "  LDA $27",
        "  AND #$09",
        "  BNE VS_EXIT",
        "  DEC $00",
        "  BNE VS_WAIT",
        "VS_EXIT:",
        "  LDA #$0D",
        "  JSR $C000",
        "  JSR $847E",
        "  JMP $80EA",

        # --- Bank 15 Data Tables ---
        "PORT_BASE: .BYTE $70, $60, $40, $80, $30, $50, $A0, $90, $B0, $C0",
        "STAGE_TO_F: .BYTE $01, $02, $03, $04, $05, $06, $07, $08",
        "GRID_X: .BYTE $10, $40, $70, $A0, $D0, $10, $40, $70, $A0, $D0",
        "GRID_Y: .BYTE $20, $20, $20, $20, $20, $60, $60, $60, $60, $60",
        "WEAP_MASK: .BYTE $00, $01, $02, $04, $08, $10, $20, $40, $80, $01",
        "WEAP_ID: .BYTE $00, $01, $02, $03, $04, $05, $06, $07, $08, $01",
        "CUR_TILE: .BYTE $FF, $FF, $C0, $C0, $C0, $C0, $C0, $C0, $FF, $FF, $C0, $C0, $C0, $C0, $C0, $C0",
        "PATCH_OAM_TIDS: .BYTE " + ", ".join(f"${t:02X}" for t in oam_tile_order),
        "PAL_VANILLA:",
        "  .BYTE $0F, $20, $11, $2C",   # BG0: Exact B13 $8499 (Black, White, Blue, Cyan)
        "  .BYTE $0F, $20, $29, $19",   # BG1: Exact B13 $849D (Black, White, Lime, Green)
        "  .BYTE $0F, $19, $37, $17",   # BG2: Exact B13 $84A1 (Black, Green, Tan, Brown)
        "  .BYTE $0F, $28, $15, $05",   # BG3: Exact B13 $84A5 (Black, Gold, Magenta, Maroon)
        "  .BYTE $0F, $30, $36, $26",   # SP0: Exact B13 $84A9 (Black, White, Skin, Peach)
        "  .BYTE $0F, $0F, $28, $05",   # SP1: Exact B13 $84AD (Black, Black, Gold, Maroon)
        "  .BYTE $0F, $30, $38, $26",   # SP2: Exact B13 $84B1 (Black, White, Yellow, Peach)
        "  .BYTE $0F, $0F, $36, $26",   # SP3: Exact B13 $84B5 (Black, Black, Skin, Peach)
        "DEMO_CHR_BK:  .BYTE " + ", ".join(f"${bk:02X}" for bk, _ in DEMO_CHR_SLOTS),
        "DEMO_CHR_LO:  .BYTE " + ", ".join(f"${addr & 0xFF:02X}" for _, addr in DEMO_CHR_SLOTS),
        "DEMO_CHR_HI:  .BYTE " + ", ".join(f"${(addr >> 8) & 0xFF:02X}" for _, addr in DEMO_CHR_SLOTS),
        "DEMO_ATTR_E8: .BYTE " + ", ".join(f"${((p << 2) | (p << 6)):02X}" for p in DEMO_BG_PAL),
        "DEMO_ATTR_E9: .BYTE " + ", ".join(f"${(p | (p << 4)):02X}" for p in DEMO_BG_PAL),
        "DEMO_SP3_1:   .BYTE " + ", ".join(f"${c[0]:02X}" for c in DEMO_SP3_PAL),
        "DEMO_SP3_2:   .BYTE " + ", ".join(f"${c[1]:02X}" for c in DEMO_SP3_PAL),
        "DEMO_SP3_3:   .BYTE " + ", ".join(f"${c[2]:02X}" for c in DEMO_SP3_PAL),
    ]
    for line in lines:
        asm.emit(line)

    prg_buf = asm.assemble(16384, 0xC000)
    code_len = asm.pc - 0xF2E3
    assert 0xF2E3 + code_len <= 0xF900, f"Bank 15 overflow: {code_len}"
    write_bank(15, 0xF2E3, bytes(prg_buf[0xF2E3 - 0xC000 : 0xF2E3 - 0xC000 + code_len]))

    # 3b. Bank 7 VS Matchup Screen at $8A80 (free space: $8A80..$9000 = 1408 bytes)
    draw_port_addr = asm.labels["DRAW_PORTRAIT"]
    mul12_addr = asm.labels["MUL12"]
    port_base_addr = asm.labels["PORT_BASE"]
    stage_to_f_addr = asm.labels["STAGE_TO_F"]
    grid_x_addr = asm.labels["GRID_X"]
    grid_y_addr = asm.labels["GRID_Y"]

    nt1_rows = prg[13 * 16384 + 0x063F : 13 * 16384 + 0x065F]
    vs_hdr_bytes = encode_mm2_text("    SF TOURNAMENT MATCHUP       ", 32)
    vs_go_bytes = encode_mm2_text("     PRESS START TO FIGHT       ", 32)
    names_bytes = b"".join(encode_mm2_text(f["name"], 12) for f in FIGHTERS)

    asm7 = Assembler(0x8A80)
    b7_lines = [
        ".ORG $8A80",
        "VS_MAIN:",
        "  LDX $06E0",
        "  INX",
        "  CPX #$08",
        "  BCC B7_OPP_OK",
        "  LDX #$00",
        "B7_OPP_OK:",
        "  STX $2A",

        "  LDA #$FE",
        "  LDX #$00",
        "B7_HIDE_OAM:",
        "  STA $0200,X",
        "  INX",
        "  BNE B7_HIDE_OAM",

        "  LDA #$10",
        "  STA $F7",
        "  STA $2000",
        "  LDA #$06",
        "  STA $F8",
        "  STA $2001",

        # Populate Nametable 1 ($2400..$27FF) for Vanilla Boss Intro
        "  BIT $2002",
        "  LDA #$24",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDY #$1F",
        "B7_NT1_R:",
        "  LDA B7_NT1_ROWS,Y",
        "  LDX #$20",
        "B7_NT1_C:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_NT1_C",
        "  DEY",
        "  BPL B7_NT1_R",
        "  LDA #$00",
        "  LDX #$40",
        "B7_NT1_A:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_NT1_A",

        # Clear Nametable 0 ($2000..$23BF) with 0x20 (MM2 Royal Blue) & Attrs ($23C0..$23FF) with 0x00
        "  BIT $2002",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDA #$20",
        "  LDX #$00",
        "  LDY #$03",
        "B7_CLS:",
        "  STA $2007",
        "  INX",
        "  BNE B7_CLS",
        "  DEY",
        "  BNE B7_CLS",
        "  LDX #$C0",
        "B7_CLS2:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_CLS2",
        "  LDA #$00",
        "  LDX #$40",
        "B7_CLSA:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_CLSA",

        # Row 3 ($2060), Row 7 ($20E0), Row 25 ($2320) = 0x21 white stripes
        "  BIT $2002",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$60",
        "  STA $2006",
        "  LDA #$21",
        "  LDX #$20",
        "B7_S3:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_S3",

        "  BIT $2002",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$E0",
        "  STA $2006",
        "  LDA #$21",
        "  LDX #$20",
        "B7_S7:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_S7",

        "  BIT $2002",
        "  LDA #$23",
        "  STA $2006",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$21",
        "  LDX #$20",
        "B7_S25:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_S25",

        # Row 5 ($20A0): Header
        "  BIT $2002",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$A0",
        "  STA $2006",
        "  LDX #$00",
        "B7_H1:",
        "  LDA B7_VS_HDR,X",
        "  STA $2007",
        "  INX",
        "  CPX #$20",
        "  BNE B7_H1",

        # Rows 13 & 14 ($21A0, $21C0): full-width 0x2C / 0x2D teal stripe band
        "  BIT $2002",
        "  LDA #$21",
        "  STA $2006",
        "  LDA #$A0",
        "  STA $2006",
        "  LDA #$2C",
        "  LDX #$20",
        "B7_T13:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_T13",
        "  LDA #$2D",
        "  LDX #$20",
        "B7_T14:",
        "  STA $2007",
        "  DEX",
        "  BNE B7_T14",

        # P1 Portrait at row 12, col 4 ($2184) + 6x6 frame at rows 11..16, cols 3..8 ($2163)
        "  LDA #$21",
        "  STA $01",
        "  LDA #$63",
        "  STA $02",
        "  JSR B7_DRAW_FRAME",
        "  LDA #$21",
        "  STA $01",
        "  LDA #$84",
        "  STA $02",
        "  LDX $06E0",
        f"  LDA ${port_base_addr:04X},X",
        "  STA $03",
        f"  JSR ${draw_port_addr:04X}",

        # " VS " centered on row 13 cols 14..17 ($21AE) + blue spacer on row 14 ($21CE)
        "  BIT $2002",
        "  LDA #$21",
        "  STA $2006",
        "  LDA #$AE",
        "  STA $2006",
        "  LDA #$20",
        "  STA $2007",
        "  LDA #$16",
        "  STA $2007",
        "  LDA #$13",
        "  STA $2007",
        "  LDA #$20",
        "  STA $2007",
        "  BIT $2002",
        "  LDA #$21",
        "  STA $2006",
        "  LDA #$CE",
        "  STA $2006",
        "  LDA #$20",
        "  STA $2007",
        "  STA $2007",
        "  STA $2007",
        "  STA $2007",

        # Opponent Portrait at row 12, col 24 ($2198) + 6x6 frame at rows 11..16, cols 23..28 ($2177)
        "  LDA #$21",
        "  STA $01",
        "  LDA #$77",
        "  STA $02",
        "  JSR B7_DRAW_FRAME",
        "  LDA #$21",
        "  STA $01",
        "  LDA #$98",
        "  STA $02",
        "  LDX $2A",
        f"  LDA ${stage_to_f_addr:04X},X",
        "  TAX",
        f"  LDA ${port_base_addr:04X},X",
        "  STA $03",
        f"  JSR ${draw_port_addr:04X}",

        # Per-quadrant attributes for P1 ($23D9) and Opponent ($23DE)
        "  BIT $2002",
        "  LDA #$23",
        "  STA $2006",
        "  LDA #$D9",
        "  STA $2006",
        "  LDX $06E0",
        "  LDA B7_F_QUADS,X",
        "  STA $2007",
        "  BIT $2002",
        "  LDA #$23",
        "  STA $2006",
        "  LDA #$DE",
        "  STA $2006",
        "  LDX $2A",
        f"  LDA ${stage_to_f_addr:04X},X",
        "  TAX",
        "  LDA B7_F_QUADS,X",
        "  STA $2007",

        # P1 Name & Opponent Name (row 18: $2242 & $2253) from local B7_NAMES_TBL
        "  LDA $06E0",
        f"  JSR ${mul12_addr:04X}",
        "  TAX",
        "  BIT $2002",
        "  LDA #$22",
        "  STA $2006",
        "  LDA #$42",
        "  STA $2006",
        "  LDY #$0C",
        "B7_N1:",
        "  LDA B7_NAMES_TBL,X",
        "  STA $2007",
        "  INX",
        "  DEY",
        "  BNE B7_N1",

        "  LDX $2A",
        f"  LDA ${stage_to_f_addr:04X},X",
        f"  JSR ${mul12_addr:04X}",
        "  TAX",
        "  BIT $2002",
        "  LDA #$22",
        "  STA $2006",
        "  LDA #$53",
        "  STA $2006",
        "  LDY #$0C",
        "B7_N2:",
        "  LDA B7_NAMES_TBL,X",
        "  STA $2007",
        "  INX",
        "  DEY",
        "  BNE B7_N2",

        # "PRESS START TO FIGHT" at row 22 ($22C0)
        "  BIT $2002",
        "  LDA #$22",
        "  STA $2006",
        "  LDA #$C0",
        "  STA $2006",
        "  LDX #$00",
        "B7_H3:",
        "  LDA B7_VS_GO,X",
        "  STA $2007",
        "  INX",
        "  CPX #$20",
        "  BNE B7_H3",

        # Copy OAM face overlays for P1 (target X=$20) and Opponent (target X=$C0)
        "  LDA #$00",
        "  STA $04",
        "  LDA #$20",
        "  STA $05",
        "  LDA $06E0",
        "  JSR B7_COPY_OAM",
        "  LDA #$C0",
        "  STA $05",
        "  LDX $2A",
        f"  LDA ${stage_to_f_addr:04X},X",
        "  JSR B7_COPY_OAM",

        "  BIT $2002",
        "  LDA #$00",
        "  STA $2005",
        "  STA $2005",
        "  LDA #$90",
        "  STA $F7",
        "  STA $2000",
        "  LDA #$1E",
        "  STA $F8",
        "  STA $2001",
        "  RTS",

        "B7_DRAW_FRAME:",
        "  BIT $2002",
        "  LDA $01",
        "  STA $2006",
        "  LDA $02",
        "  STA $2006",
        "  LDA #$22",
        "  STA $2007",
        "  LDA #$23",
        "  STA $2007",
        "  STA $2007",
        "  STA $2007",
        "  STA $2007",
        "  LDA #$24",
        "  STA $2007",
        "  LDY #$00",
        "B7_DF_MID:",
        "  LDA $02",
        "  CLC",
        "  ADC #$20",
        "  STA $02",
        "  BCC B7_DF_NC1",
        "  INC $01",
        "B7_DF_NC1:",
        "  BIT $2002",
        "  LDA $01",
        "  STA $2006",
        "  LDA $02",
        "  STA $2006",
        "  LDA #$25",
        "  CPY #$01",
        "  BNE B7_DF_L1",
        "  LDA #$26",
        "B7_DF_L1:",
        "  CPY #$02",
        "  BNE B7_DF_L2",
        "  LDA #$27",
        "B7_DF_L2:",
        "  STA $2007",
        "  BIT $2002",
        "  LDA $01",
        "  STA $2006",
        "  LDA $02",
        "  CLC",
        "  ADC #$05",
        "  STA $2006",
        "  LDA #$2B",
        "  STA $2007",
        "  INY",
        "  CPY #$04",
        "  BNE B7_DF_MID",
        "  LDA $02",
        "  CLC",
        "  ADC #$20",
        "  STA $02",
        "  BCC B7_DF_NC2",
        "  INC $01",
        "B7_DF_NC2:",
        "  BIT $2002",
        "  LDA $01",
        "  STA $2006",
        "  LDA $02",
        "  STA $2006",
        "  LDA #$28",
        "  STA $2007",
        "  LDA #$29",
        "  STA $2007",
        "  STA $2007",
        "  STA $2007",
        "  STA $2007",
        "  LDA #$2A",
        "  STA $2007",
        "  RTS",

        "B7_COPY_OAM:",
        "  TAX",
        "  LDA B7_F_OAM_CNT,X",
        "  BEQ B7_CVO_DONE",
        "  STA $03",
        f"  LDA ${grid_x_addr:04X},X",
        "  STA $06",
        f"  LDA ${grid_y_addr:04X},X",
        "  STA $07",
        "  LDA B7_F_OAM_OFF,X",
        "  TAX",
        "B7_CVO_LOOP:",
        "  LDY $04",
        "  LDA B7_OAM_FACES,X",
        "  SEC",
        "  SBC $07",
        "  CLC",
        "  ADC #$60",
        "  STA $0200,Y",
        "  LDA B7_OAM_FACES+1,X",
        "  STA $0201,Y",
        "  LDA B7_OAM_FACES+2,X",
        "  STA $0202,Y",
        "  LDA B7_OAM_FACES+3,X",
        "  SEC",
        "  SBC $06",
        "  CLC",
        "  ADC $05",
        "  STA $0203,Y",
        "  TYA",
        "  CLC",
        "  ADC #$04",
        "  STA $04",
        "  INX",
        "  INX",
        "  INX",
        "  INX",
        "  DEC $03",
        "  DEC $03",
        "  DEC $03",
        "  DEC $03",
        "  BNE B7_CVO_LOOP",
        "B7_CVO_DONE:",
        "  RTS",

        "B7_NT1_ROWS: .BYTE " + ", ".join(f"${b:02X}" for b in nt1_rows),
        "B7_VS_HDR:   .BYTE " + ", ".join(f"${b:02X}" for b in vs_hdr_bytes),
        "B7_VS_GO:    .BYTE " + ", ".join(f"${b:02X}" for b in vs_go_bytes),
        "B7_F_QUADS:  .BYTE " + ", ".join(
            f"${(f['quads'][0] | (f['quads'][1] << 2) | (f['quads'][2] << 4) | (f['quads'][3] << 6)):02X}"
            for f in FIGHTERS
        ),
        "B7_F_OAM_OFF: .BYTE " + ", ".join(f"${o:02X}" for o in oam_offs),
        "B7_F_OAM_CNT: .BYTE " + ", ".join(f"${c:02X}" for c in oam_cnts),
        "B7_OAM_FACES: .BYTE " + ", ".join(f"${b:02X}" for b in oam_overlays),
        "B7_NAMES_TBL:",
        *["  .BYTE " + ", ".join(f"${b:02X}" for b in names_bytes[i : i + 12]) for i in range(0, len(names_bytes), 12)],
    ]
    for line in b7_lines:
        asm7.emit(line)
    b7_buf = asm7.assemble(16384, 0x8000)
    b7_len = asm7.pc - 0x8A80
    assert 0x8A80 + b7_len <= 0x9000, f"Bank 7 overflow: {b7_len}"
    write_bank(7, 0x8A80, bytes(b7_buf[0x8A80 - 0x8000 : 0x8A80 - 0x8000 + b7_len]))

    # 3c. Bank 7 Demo Attack Animation Engine: split across $B622..$B700 (222B) and $BC13..$BE00 (493B)
    # Fixed 9-byte jump header at $BC13: $BC13=DEMO_UPDATE, $BC16=ATK_END, $BC19=DRAW_16X16
    asm7d2 = Assembler(0xB622)
    b7d2_lines = [
        ".ORG $B622",
        # --- 6: Flash Man (Time Stopper starbursts + rapid shots) ---
        "ATK_FLASH:",
        "  LDA $06E3",
        "  CMP #$38",
        "  BCC AFL_OK",
        "  JMP $BC16",
        "AFL_OK:",
        "  CMP #$18",
        "  BCS AFL_PEL",
        "  LDX #$03",
        "  LDY #$00",
        "AFL_SB:",
        "  LDA FL_Y,X",
        "  STA $02E8,Y",
        "  LDA FL_X,X",
        "  STA $02EB,Y",
        "  LDA $06E3",
        "  AND #$02",
        "  LSR A",
        "  CLC",
        "  ADC #$51",
        "  STA $02E9,Y",
        "  LDA $06E3",
        "  AND #$02",
        "  LSR A",
        "  EOR #$03",
        "  STA $02EA,Y",
        "  INY",
        "  INY",
        "  INY",
        "  INY",
        "  DEX",
        "  BPL AFL_SB",
        "AFL_PEL:",
        "  LDA $06E3",
        "  CMP #$2E",
        "  BCS AFL_DONE",
        "  ASL A",
        "  ASL A",
        "  CLC",
        "  ADC #$30",
        "  CMP #$E4",
        "  BCS AFL_DONE",
        "  STA $02FB",
        "  LDA #$B2",
        "  STA $02F8",
        "  LDA #$40",
        "  STA $02F9",
        "  LDA #$01",
        "  STA $02FA",
        "AFL_DONE:",
        "  RTS",
        "B72_END:",
        "  JMP $BC16",

        # --- 8: Crash Man (16x16 Crash Bomb missile sticks then MM2 Explosion) ---
        "ATK_CRASH:",
        "  LDA $06E3",
        "  CMP #$52",
        "  BCS B72_END",
        "  CMP #$2C",
        "  BCS ACR_STICK",
        "  LDA $06E4",
        "  CLC",
        "  ADC #$04",
        "  STA $06E4",
        "  STA $03",
        "  LDA #$03",
        "  BNE ACR_MIS",
        "ACR_STICK:",
        "  CMP #$40",
        "  BCS ACR_BOOM",
        "  LDA #$D0",
        "  STA $03",
        "  LDA $06E3",
        "  AND #$02",
        "  LSR A",
        "  EOR #$03",
        "ACR_MIS:",
        "  STA $0E",
        "  LDA #$AE",
        "  STA $02",
        "  LDA #$57",
        "  STA $0A",
        "  LDA #$58",
        "  STA $0B",
        "  LDA #$59",
        "  STA $0C",
        "  LDA #$5A",
        "  STA $0D",
        "  JMP $BC1C",
        "ACR_BOOM:",
        "  LDA #$AE",
        "  STA $02",
        "  LDA #$D0",
        "  STA $03",
        "  LDA $06E3",
        "  AND #$04",
        "  LSR A",
        "  LSR A",
        "  ADC #$5B",
        "  STA $0A",
        "  STA $0B",
        "  LDA $06E3",
        "  AND #$02",
        "  LSR A",
        "  EOR #$03",
        "  STA $0C",
        "  JMP $BC19",

        "FL_X:      .BYTE $34, $58, $88, $B8",
        "FL_Y:      .BYTE $AA, $B6, $AC, $B4",
    ]
    for line in b7d2_lines:
        asm7d2.emit(line)
    b7d2_buf = asm7d2.assemble(16384, 0x8000)
    b7d2_len = asm7d2.pc - 0xB622
    assert 0xB622 + b7d2_len <= 0xB700, f"Bank 7 DEMO_UPDATE_2 overflow: {b7d2_len}"
    write_ff_bank(7, 0xB622, bytes(b7d2_buf[0xB622 - 0x8000 : 0xB622 - 0x8000 + b7d2_len]))

    asm7d3 = Assembler(0xB722)
    b7d3_lines = [
        ".ORG $B722",
        "asm7d3_START:",
        # --- 7: Metal Man (16x16 spinning Metal Blade at +4 px/f: $53 TL, $54 TR, $54|$C0 BL, $53|$C0 BR) ---
        "ATK_METAL:",
        "  LDA $06E4",
        "  CLC",
        "  ADC #$04",
        "  STA $06E4",
        "  CMP #$DC",
        "  BCC AMET_OK",
        "  JMP $BC16",
        "AMET_OK:",
        "  STA $03",
        "  LDA #$AE",
        "  STA $02",
        "  LDA $06E3",
        "  AND #$02",
        "  CLC",
        "  ADC #$53",
        "  STA $0A",
        "  ADC #$01",
        "  STA $0B",
        "  STA $0C",
        "  LDA $0A",
        "  STA $0D",
        "  LDA #$03",
        "  STA $0E",
        "  JSR $BC1C",
        "  LDA #$C3",
        "  STA $02FA",
        "  STA $02FE",
        "  RTS",
        "ATK_WILY:",
        "  LDA $06E3",
        "  CMP #$4E",
        "  BCC AWIL_OK",
        "  JMP $BC16",
        "AWIL_OK:",
        "  LDY #$00",
        "  LDX #$00",
        "AWIL_LP:",
        "  LDA $06E3",
        "  SEC",
        "  SBC STAG_12,X",
        "  BCC AWIL_NX",
        "  CMP #$3C",
        "  BCS AWIL_NX",
        "  STA $02",
        "  ASL A",
        "  CLC",
        "  ADC $02",
        "  CLC",
        "  ADC #$30",
        "  CMP #$E4",
        "  BCS AWIL_NX",
        "  STA $02F3,Y",
        "  TXA",
        "  PHA",
        "  LDA $02",
        "  LSR A",
        "  LSR A",
        "  AND #$03",
        "  TAX",
        "  LDA WILY_WY,X",
        "  STA $02F0,Y",
        "  PLA",
        "  TAX",
        "  LDA #$5D",
        "  STA $02F1,Y",
        "  LDA $06E3",
        "  AND #$04",
        "  LSR A",
        "  LSR A",
        "  EOR #$03",
        "  STA $02F2,Y",
        "AWIL_NX:",
        "  INY",
        "  INY",
        "  INY",
        "  INY",
        "  INX",
        "  CPX #$02",
        "  BNE AWIL_LP",
        "  RTS",
        "STAG_12:   .BYTE $00, $0C",
        "WILY_WY:   .BYTE $B2, $AF, $B2, $B5",
    ]
    for line in b7d3_lines:
        asm7d3.emit(line)
    b7d3_buf = asm7d3.assemble(16384, 0x8000)
    b7d3_len = asm7d3.pc - 0xB722
    assert 0xB722 + b7d3_len <= 0xB800, f"Bank 7 DEMO_UPDATE_3 overflow: {b7d3_len}"
    write_ff_bank(7, 0xB722, bytes(b7d3_buf[0xB722 - 0x8000 : 0xB722 - 0x8000 + b7d3_len]))

    asm7d4 = Assembler(0xB822)
    b7d4_lines = [
        ".ORG $B822",
        # --- 4: Bubble Man (16x16 Bubble Lead drops to floor and skims right) ---
        "ATK_BUB:",
        "  LDA $06E3",
        "  CMP #$48",
        "  BCC ABUB_OK",
        "  JMP $BC16",
        "ABUB_OK:",
        "  LDA $06E4",
        "  CLC",
        "  ADC #$03",
        "  STA $06E4",
        "  CMP #$DC",
        "  BCC ABUB_XOK",
        "  JMP $BC16",
        "ABUB_XOK:",
        "  STA $03",
        "  LDA $06E3",
        "  CMP #$08",
        "  BCS ABUB_FLR",
        "  CLC",
        "  ADC #$AC",
        "  BNE ABUB_SY",
        "ABUB_FLR:",
        "  LDA #$B4",
        "ABUB_SY:",
        "  STA $02",
        "  LDA #$4D",
        "  STA $0A",
        "  LDA #$4E",
        "  STA $0B",
        "  STA $0C",
        "  STA $0D",
        "  LDA #$03",
        "  STA $0E",
        "  JSR $BC1C",
        "  LDA #$C3",
        "  STA $02FA",
        "  LDA #$83",
        "  STA $02FE",
        "  RTS",

        # --- 5: Quick Man (3 spinning boomerangs zip right & arc back) ---
        "ATK_QUICK:",
        "  LDA $06E3",
        "  CMP #$48",
        "  BCC AQK_OK",
        "  JMP $BC16",
        "AQK_OK:",
        "  LDY #$00",
        "  LDX #$00",
        "AQK_LP:",
        "  LDA $06E3",
        "  SEC",
        "  SBC STAG_08,X",
        "  BCC AQK_NX",
        "  CMP #$22",
        "  BCS AQK_RET",
        "  ASL A",
        "  ASL A",
        "  CLC",
        "  ADC #$30",
        "  STA $02EB,Y",
        "  LDA #$B0",
        "  STA $02E8,Y",
        "  BNE AQK_SP",
        "AQK_RET:",
        "  SEC",
        "  SBC #$22",
        "  STA $02",
        "  ASL A",
        "  CLC",
        "  ADC $02",
        "  STA $02",
        "  LDA #$B8",
        "  SEC",
        "  SBC $02",
        "  CMP #$28",
        "  BCC AQK_NX",
        "  STA $02EB,Y",
        "  LDA #$B8",
        "  STA $02E8,Y",
        "AQK_SP:",
        "  LDA $06E3",
        "  AND #$02",
        "  LSR A",
        "  CLC",
        "  ADC #$4F",
        "  STA $02E9,Y",
        "  LDA #$03",
        "  STA $02EA,Y",
        "AQK_NX:",
        "  INY",
        "  INY",
        "  INY",
        "  INY",
        "  INX",
        "  CPX #$03",
        "  BNE AQK_LP",
        "  RTS",
        "STAG_14:   .BYTE $00, $0E",
        "STAG_08:   .BYTE $00, $08, $10",
    ]
    for line in b7d4_lines:
        asm7d4.emit(line)
    b7d4_buf = asm7d4.assemble(16384, 0x8000)
    b7d4_len = asm7d4.pc - 0xB822
    assert 0xB822 + b7d4_len <= 0xB900, f"Bank 7 DEMO_UPDATE_4 overflow: {b7d4_len}"
    write_ff_bank(7, 0xB822, bytes(b7d4_buf[0xB822 - 0x8000 : 0xB822 - 0x8000 + b7d4_len]))

    asm7d5 = Assembler(0xB922)
    b7d5_lines = [
        ".ORG $B922",
        # --- 3: Wood Man (4 Leaf Shield leaves orbit then launch) ---
        "ATK_WOOD:",
        "  LDA $06E3",
        "  CMP #$50",
        "  BCC AWOOD_OK",
        "  JMP $BC16",
        "AWOOD_OK:",
        "  CMP #$20",
        "  BCS AWOOD_FLY",
        "  LDA #$1C",
        "  STA $03",
        "  BNE AWOOD_DRW",
        "AWOOD_FLY:",
        "  SEC",
        "  SBC #$20",
        "  ASL A",
        "  ASL A",
        "  CLC",
        "  ADC #$1C",
        "  STA $03",
        "AWOOD_DRW:",
        "  LDY #$00",
        "  LDX #$00",
        "AWOOD_LP:",
        "  LDA $06E3",
        "  LSR A",
        "  LSR A",
        "  CLC",
        "  ADC LEAF_PH,X",
        "  AND #$07",
        "  STA $02",
        "  TXA",
        "  PHA",
        "  LDX $02",
        "  LDA LEAF_DY,X",
        "  CLC",
        "  ADC #$AC",
        "  STA $02F0,Y",
        "  LDA LEAF_DX,X",
        "  CLC",
        "  ADC $03",
        "  STA $02F3,Y",
        "  PLA",
        "  TAX",
        "  LDA #$4C",
        "  STA $02F1,Y",
        "  LDA $06E3",
        "  AND #$04",
        "  BEQ AWOOD_AT",
        "  LDA #$C3",
        "  BNE AWOOD_ST",
        "AWOOD_AT:",
        "  LDA #$03",
        "AWOOD_ST:",
        "  STA $02F2,Y",
        "  INY",
        "  INY",
        "  INY",
        "  INY",
        "  INX",
        "  CPX #$04",
        "  BNE AWOOD_LP",
        "  RTS",
        "LEAF_PH:   .BYTE $00, $02, $04, $06",
        "LEAF_DX:   .BYTE $0C, $08, $00, $F8, $F4, $F8, $00, $08",
        "LEAF_DY:   .BYTE $00, $08, $0C, $08, $00, $F8, $F4, $F8",
        # --- 1: Heat Man (16x16 Atomic Fireball at +3 px/f) ---
        "ATK_HEAT:",
        "  LDA $06E4",
        "  CLC",
        "  ADC #$03",
        "  STA $06E4",
        "  CMP #$DC",
        "  BCC AHEAT_OK",
        "  JMP $BC16",
        "AHEAT_OK:",
        "  STA $03",
        "  LDA #$AE",
        "  STA $02",
        "  LDA $06E3",
        "  AND #$04",
        "  LSR A",
        "  LSR A",
        "  ADC #$42",
        "  STA $0A",
        "  STA $0B",
        "  LDA $06E3",
        "  AND #$04",
        "  LSR A",
        "  LSR A",
        "  EOR #$03",
        "  STA $0C",
        "  JMP $BC19",

        "ATK_AIR:",
        "  LDA $06E4",
        "  CLC",
        "  ADC #$03",
        "  STA $06E4",
        "  CMP #$DC",
        "  BCC AAIR_OK",
        "  JMP $BC16",
        "AAIR_OK:",
        "  STA $03",
        "  LDA #$AE",
        "  STA $02",
        "  LDA $06E3",
        "  AND #$04",
        "  CLC",
        "  ADC #$44",
        "  STA $0A",
        "  ADC #$01",
        "  STA $0B",
        "  ADC #$01",
        "  STA $0C",
        "  ADC #$01",
        "  STA $0D",
        "  LDA #$03",
        "  STA $0E",
        "  JMP $BC1C",
    ]
    for line in b7d5_lines:
        asm7d5.emit(line)
    b7d5_buf = asm7d5.assemble(16384, 0x8000)
    b7d5_len = asm7d5.pc - 0xB922
    assert 0xB922 + b7d5_len <= 0xBA00, f"Bank 7 DEMO_UPDATE_5 overflow: {b7d5_len}"
    write_ff_bank(7, 0xB922, bytes(b7d5_buf[0xB922 - 0x8000 : 0xB922 - 0x8000 + b7d5_len]))

    ovl_flat = bytearray()
    ovl_offs = []
    ovl_cnts = []
    for lst in demo_ovl_lists:
        ovl_offs.append(len(ovl_flat))
        ovl_cnts.append(len(lst) * 4)
        for y, t, a, x in lst:
            ovl_flat.extend([y, t, a, x])

    asm7d = Assembler(0xBC13)
    b7d_lines = [
        ".ORG $BC13",
        "  JMP DEMO_UPDATE_BODY",
        "  JMP ATK_END",
        "  JMP DRAW_16X16",
        "  JMP DRAW_16X16_4T",
        "DEMO_UPDATE_BODY:",
        "  LDA $06E7",
        "  BNE DU_READY",
        "  LDA #$F8",
        "  LDX #$1C",
        "DU_HIDE_ALL:",
        "  STA $02E0,X",
        "  DEX",
        "  DEX",
        "  DEX",
        "  DEX",
        "  BPL DU_HIDE_ALL",
        "  RTS",
        "DU_READY:",
        "  LDA #$F8",
        "  LDX #$1C",
        "DU_CLR_ATK:",
        "  STA $02E0,X",
        "  DEX",
        "  DEX",
        "  DEX",
        "  DEX",
        "  BNE DU_CLR_ATK",
        "  STA $02E0",
        "  LDX $06E0",
        "  LDA OVL_CNT,X",
        "  BEQ DU_NO_OVL",
        "  STA $02",
        "  LDA OVL_OFF,X",
        "  TAX",
        "  LDY #$00",
        "DU_OVL_LP:",
        "  LDA OVL_DATA,X",
        "  STA $02E0,Y",
        "  INX",
        "  INY",
        "  DEC $02",
        "  BNE DU_OVL_LP",
        "DU_NO_OVL:",
        "  LDX $06E0",
        "  LDA $06E2",
        "  BNE DU_FIRING",
        "  DEC $06E1",
        "  BNE DU_IDLE_RTS",
        "  LDA #$01",
        "  STA $06E2",
        "  LDA #$00",
        "  STA $06E3",
        "  STA $06E6",
        "  LDA #$30",
        "  STA $06E4",
        "  LDA #$B2",
        "  STA $06E5",
        "DU_IDLE_RTS:",
        "  RTS",

        "DU_FIRING:",
        "  INC $06E3",
        "  LDA $06E3",
        "  CMP #$12",
        "  BCS DU_NO_MUZ",
        "  CPX #$00",
        "  BNE DU_OTHER_MUZ",
        "  LDA #$AF",
        "  STA $02E4",
        "  LDA #$41",
        "  STA $02E5",
        "  LDA #$03",
        "  STA $02E6",
        "  LDA #$28",
        "  STA $02E7",
        "  BNE DU_NO_MUZ",
        "DU_OTHER_MUZ:",
        "  CMP #$0A",
        "  BCS DU_NO_MUZ",
        "  LDA OVL_CNT,X",
        "  CMP #$05",
        "  BCS DU_NO_MUZ",
        "  LDA #$B0",
        "  STA $02E4",
        "  LDA #$5E",
        "  STA $02E5",
        "  LDA #$03",
        "  STA $02E6",
        "  LDA #$30",
        "  STA $02E7",
        "DU_NO_MUZ:",
        "  LDA ATK_LO,X",
        "  STA $08",
        "  LDA ATK_HI,X",
        "  STA $09",
        "  JMP ($0008)",

        "ATK_END:",
        "  LDA #$00",
        "  STA $06E2",
        "  LDA #$8C",
        "  STA $06E1",
        "  RTS",

        "DRAW_16X16:",
        "  LDA $0C",
        "  PHA",
        "  STA $0E",
        "  LDA $0A",
        "  STA $0C",
        "  LDA $0B",
        "  STA $0D",
        "  PLA",
        "  JSR DRAW_16X16_4T",
        "  LDA $0E",
        "  ORA #$80",
        "  STA $02FA",
        "  STA $02FE",
        "  LDA $0A",
        "  CMP $0B",
        "  BNE D16_DONE",
        "  LDA $0E",
        "  ORA #$40",
        "  STA $02F6",
        "  ORA #$80",
        "  STA $02FE",
        "D16_DONE:",
        "  RTS",

        "DRAW_16X16_4T:",
        "  LDA $02",
        "  STA $02F0",
        "  STA $02F4",
        "  CLC",
        "  ADC #$08",
        "  STA $02F8",
        "  STA $02FC",
        "  LDA $03",
        "  STA $02F3",
        "  STA $02FB",
        "  CLC",
        "  ADC #$08",
        "  STA $02F7",
        "  STA $02FF",
        "  LDA $0A",
        "  STA $02F1",
        "  LDA $0B",
        "  STA $02F5",
        "  LDA $0C",
        "  STA $02F9",
        "  LDA $0D",
        "  STA $02FD",
        "  LDA $0E",
        "  STA $02F2",
        "  STA $02F6",
        "  STA $02FA",
        "  STA $02FE",
        "  RTS",

        "ATK_MM:",
        "  LDA $06E3",
        "  CMP #$42",
        "  BCC AMM_OK",
        "  JMP ATK_END",
        "AMM_OK:",
        "  LDY #$00",
        "  LDX #$00",
        "AMM_LP:",
        "  LDA $06E3",
        "  SEC",
        "  SBC STAG_10,X",
        "  BCC AMM_NX",
        "  CMP #$30",
        "  BCS AMM_NX",
        "  ASL A",
        "  ASL A",
        "  CLC",
        "  ADC #$30",
        "  CMP #$E4",
        "  BCS AMM_NX",
        "  STA $02EB,Y",
        "  LDA #$B2",
        "  STA $02E8,Y",
        "  LDA #$40",
        "  STA $02E9,Y",
        "  LDA #$01",
        "  STA $02EA,Y",
        "AMM_NX:",
        "  INY",
        "  INY",
        "  INY",
        "  INY",
        "  INX",
        "  CPX #$03",
        "  BNE AMM_LP",
        "  RTS",

        "OVL_OFF:   .BYTE " + ", ".join(f"${o:02X}" for o in ovl_offs),
        "OVL_CNT:   .BYTE " + ", ".join(f"${c:02X}" for c in ovl_cnts),
        "OVL_DATA:  .BYTE " + ", ".join(f"${b:02X}" for b in ovl_flat),
        f"ATK_LO:    .BYTE <ATK_MM, <${asm7d5.labels['ATK_HEAT']:04X}, <${asm7d5.labels['ATK_AIR']:04X}, <${asm7d5.labels['ATK_WOOD']:04X}, <${asm7d4.labels['ATK_BUB']:04X}, <${asm7d4.labels['ATK_QUICK']:04X}, <${asm7d2.labels['ATK_FLASH']:04X}, <${asm7d3.labels['ATK_METAL']:04X}, <${asm7d2.labels['ATK_CRASH']:04X}, <${asm7d3.labels['ATK_WILY']:04X}",
        f"ATK_HI:    .BYTE >ATK_MM, >${asm7d5.labels['ATK_HEAT']:04X}, >${asm7d5.labels['ATK_AIR']:04X}, >${asm7d5.labels['ATK_WOOD']:04X}, >${asm7d4.labels['ATK_BUB']:04X}, >${asm7d4.labels['ATK_QUICK']:04X}, >${asm7d2.labels['ATK_FLASH']:04X}, >${asm7d3.labels['ATK_METAL']:04X}, >${asm7d2.labels['ATK_CRASH']:04X}, >${asm7d3.labels['ATK_WILY']:04X}",
        "STAG_10:   .BYTE $00, $0A, $14",
    ]
    for line in b7d_lines:
        asm7d.emit(line)
    b7d_buf = asm7d.assemble(16384, 0x8000)
    b7d_len = asm7d.pc - 0xBC13
    assert 0xBC13 + b7d_len <= 0xBE00, f"Bank 7 DEMO_UPDATE overflow: {b7d_len}"
    write_ff_bank(7, 0xBC13, bytes(b7d_buf[0xBC13 - 0x8000 : 0xBC13 - 0x8000 + b7d_len]))

    # 4. Patch Bank 13 $8015 -> JMP SF2_WORLD_SELECT
    ws_addr = asm.labels["SF2_WORLD_SELECT"]
    write_bank(13, 0x8015, bytes([0x4C, ws_addr & 0xFF, (ws_addr >> 8) & 0xFF]))

    # 5. Patch Bank 14 $8091 -> JSR SF2_BOSS_HOOK
    hook_addr = asm.labels["SF2_BOSS_HOOK"]
    write_bank(14, 0x8091, bytes([0x20, hook_addr & 0xFF, (hook_addr >> 8) & 0xFF] + [0xEA] * 9))

    # 6. Bank 14 Data + Code + Fighter CHR/Palette Tables at $BD24 (free space: $BD24..$BFDF = 700 bytes)
    load_p1_chr_addr = asm.labels["SF2_LOAD_P1_CHR"]
    asm14 = Assembler(0xBD24)
    names_bytes = b"".join(encode_mm2_text(f["name"], 12) for f in FIGHTERS)
    abil_bytes = b"".join(encode_mm2_text(f["ability"], 12) for f in FIGHTERS)
    b14_lines = [
        ".ORG $BD24",
        "NAMES_TBL:",
        *["  .BYTE " + ", ".join(f"${b:02X}" for b in names_bytes[i : i + 12]) for i in range(0, len(names_bytes), 12)],
        "ABILITIES_TBL:",
        *["  .BYTE " + ", ".join(f"${b:02X}" for b in abil_bytes[i : i + 12]) for i in range(0, len(abil_bytes), 12)],
        "  JMP SF2_INIT_F0",
        "  JMP SF2_Q_NAME",
        "  JMP SF2_Q_ABIL",
        "SF2_INIT_F0:",
        "  TXA",
        f"  JSR ${asm.labels['MUL12']:04X}",
        "  TAX",
        "  BIT $2002",
        "  LDA #$22",
        "  STA $2006",
        "  LDA #$91",
        "  STA $2006",
        "  LDY #$0C",
        "INIT_FN:",
        "  LDA NAMES_TBL,X",
        "  STA $2007",
        "  INX",
        "  DEY",
        "  BNE INIT_FN",
        "  LDA $06E0",
        f"  JSR ${asm.labels['MUL12']:04X}",
        "  TAX",
        "  BIT $2002",
        "  LDA #$22",
        "  STA $2006",
        "  LDA #$B1",
        "  STA $2006",
        "  LDY #$0C",
        "INIT_FA:",
        "  LDA ABILITIES_TBL,X",
        "  STA $2007",
        "  INX",
        "  DEY",
        "  BNE INIT_FA",
        "  RTS",
        "SF2_Q_NAME:",
        "  TXA",
        f"  JSR ${asm.labels['MUL12']:04X}",
        "  TAX",
        "  LDY #$00",
        "Q_NM_LP:",
        "  LDA NAMES_TBL,X",
        "  STA $03B8,Y",
        "  INX",
        "  INY",
        "  CPY #$0C",
        "  BNE Q_NM_LP",
        "  LDA #$22",
        "  STA $03B6",
        "  LDA #$91",
        "  STA $03B7",
        "  LDA #$0C",
        "  STA $47",
        "  RTS",
        "SF2_Q_ABIL:",
        "  TXA",
        f"  JSR ${asm.labels['MUL12']:04X}",
        "  TAX",
        "  LDY #$00",
        "Q_AB_LP:",
        "  LDA ABILITIES_TBL,X",
        "  STA $03B8,Y",
        "  INX",
        "  INY",
        "  CPY #$0C",
        "  BNE Q_AB_LP",
        "  LDA #$22",
        "  STA $03B6",
        "  LDA #$B1",
        "  STA $03B7",
        "  LDA #$0C",
        "  STA $47",
        "  RTS",
        "SF2_POST_LOAD:",
        "  JSR $D2ED",
        "  JSR $C4CD",
        f"  JSR ${hook_addr:04X}",
        "  LDX $06E0",
        "  BEQ PL14_DONE",
        "  CPX #$0A",
        "  BCS PL14_DONE",
        "  LDA #$0F",
        "  STA $0366",
        "  LDA F_PAL1,X",
        "  STA $0367",
        "  LDA F_PAL2,X",
        "  STA $0368",
        "  LDA F_PAL3,X",
        "  STA $0369",
        "  TXA",
        "  SEC",
        "  SBC #$01",
        "  ASL A",
        "  STA $00",
        "  ASL A",
        "  CLC",
        "  ADC $00",
        "  TAX",
        "  LDY #$00",
        "PL14_CPY:",
        "  LDA F_CHR_HI,X",
        "  STA $0120,Y",
        "  LDA F_CHR_BK,X",
        "  STA $0126,Y",
        "  INX",
        "  INY",
        "  CPY #$06",
        "  BNE PL14_CPY",
        f"  JMP ${load_p1_chr_addr:04X}",
        "PL14_DONE:",
        "  RTS",
        "F_PAL1: .BYTE $0F, $0F, $0F, $0F, $0F, $0F, $0F, $0F, $0F, $0F",
        "F_PAL2: .BYTE $2C, $28, $30, $15, $30, $15, $30, $30, $16, $16",
        "F_PAL3: .BYTE $11, $15, $11, $28, $19, $27, $12, $15, $28, $30",
        "F_CHR_HI:",
        "  .BYTE $98, $99, $9A, $9B, $9C, $9D",
        "  .BYTE $AB, $AC, $AD, $AA, $AB, $AC",
        "  .BYTE $98, $99, $9A, $9B, $96, $96",
        "  .BYTE $98, $99, $9A, $9B, $9C, $9D",
        "  .BYTE $90, $91, $92, $9E, $9C, $96",
        "  .BYTE $9E, $9F, $96, $97, $9E, $9F",
        "  .BYTE $B0, $B1, $B2, $B3, $AA, $AB",
        "  .BYTE $95, $96, $94, $9E, $9B, $9F",
        "  .BYTE $88, $89, $8A, $8B, $8C, $8D",
        "F_CHR_BK:",
        "  .BYTE $06, $06, $06, $06, $06, $06",
        "  .BYTE $05, $05, $05, $06, $06, $06",
        "  .BYTE $04, $04, $04, $04, $03, $03",
        "  .BYTE $07, $07, $07, $07, $07, $07",
        "  .BYTE $02, $02, $02, $04, $01, $03",
        "  .BYTE $06, $06, $07, $07, $07, $07",
        "  .BYTE $03, $03, $03, $03, $05, $05",
        "  .BYTE $02, $02, $02, $03, $02, $03",
        "  .BYTE $08, $08, $08, $08, $08, $08",
    ]
    for line in b14_lines:
        asm14.emit(line)
    b14_buf = asm14.assemble(16384, 0x8000)
    b14_len = asm14.pc - 0xBD24
    assert 0xBD24 + b14_len <= 0xBFE0, f"Bank 14 overflow: {b14_len}"
    write_bank(14, 0xBD24, bytes(b14_buf[0xBD24 - 0x8000 : 0xBD24 - 0x8000 + b14_len]))

    # Patch Bank 14 $80CF -> JSR SF2_POST_LOAD + NOP NOP NOP (replaces JSR $D2ED; JSR $C4CD)
    post_load_addr = asm14.labels["SF2_POST_LOAD"]
    write_bank(14, 0x80CF, bytes([0x20, post_load_addr & 0xFF, (post_load_addr >> 8) & 0xFF, 0xEA, 0xEA, 0xEA]))

    # 7. Patch Bank 15 $CDF0 & $CDA0 -> JSR SF2_DRAW_P1 (replaces LDY $0400,X)
    draw_p1_addr = asm.labels["SF2_DRAW_P1"]
    jsr_draw_p1 = bytes([0x20, draw_p1_addr & 0xFF, (draw_p1_addr >> 8) & 0xFF])
    write_bank(15, 0xCDF0, jsr_draw_p1)
    write_bank(15, 0xCDA0, jsr_draw_p1)

    patched = bytes(rom)
    ips = make_ips_patch(orig, patched)
    assert apply_ips_patch(orig, ips) == patched

    OUT_ROM.parent.mkdir(parents=True, exist_ok=True)
    OUT_SYM.parent.mkdir(parents=True, exist_ok=True)
    OUT_ROM.write_bytes(patched)
    OUT_IPS.write_bytes(ips)

    syms = {
        "BASE_ROM": "roms/mm2.nes",
        "PATCH_IPS": "play/mm2_sf2.ips",
        "SF2_BOSS_HOOK": hook_addr,
        "SF2_POST_LOAD": post_load_addr,
        "SF2_DRAW_P1": draw_p1_addr,
        "SF2_WORLD_SELECT": ws_addr,
        "DEMO_UPDATE": 0xBC13,
        "STAGE_VAR": 0x2A,
        "CHECKPOINT_VAR": 0xB0,
        "WEAPONS_UNLOCKED": 0x9A,
        "EQUIPPED_WEAPON": 0xA9,
        "P1_FIGHTER": 0x06E0,
    }
    OUT_SYM.write_text(json.dumps(syms, indent=2), encoding="utf-8")

    print(f"Created IPS patch: {OUT_IPS} ({len(ips)} bytes)")
    print(f"Created Patched ROM: {OUT_ROM} ({len(patched)} bytes)")
    print(f"Bank 10 used: {len(b10_data)}/1194 bytes | Bank 15 used: {code_len}/1565 bytes")


if __name__ == "__main__":
    build_patched_rom()
