"""
Builds a genuine, playable NROM-256 iNES ROM (play/mm2_sf2.nes)
using extracted Mega Man 2 sprites from roms/mm2.nes and 6502 assembly.
"""

from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from asm6502 import Assembler

MM2_PATH = ROOT / "roms" / "mm2.nes"
OUT_ROM = ROOT / "play" / "mm2_sf2.nes"
OUT_SYM = ROOT / "build" / "mm2_sf2.sym.json"

# Minimal crisp 8x8 1bpp font bitmaps (expanded to 2bpp NES tiles)
FONT_8X8 = {
    " ": [0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00],
    "!": [0x18, 0x18, 0x18, 0x18, 0x18, 0x00, 0x18, 0x00],
    "-": [0x00, 0x00, 0x00, 0x7E, 0x00, 0x00, 0x00, 0x00],
    ".": [0x00, 0x00, 0x00, 0x00, 0x00, 0x18, 0x18, 0x00],
    ":": [0x00, 0x18, 0x18, 0x00, 0x18, 0x18, 0x00, 0x00],
    "/": [0x06, 0x0C, 0x18, 0x30, 0x60, 0xC0, 0x80, 0x00],
    "0": [0x3C, 0x66, 0x6E, 0x76, 0x66, 0x66, 0x3C, 0x00],
    "1": [0x18, 0x38, 0x18, 0x18, 0x18, 0x18, 0x7E, 0x00],
    "2": [0x3C, 0x66, 0x06, 0x1C, 0x30, 0x60, 0x7E, 0x00],
    "3": [0x3C, 0x66, 0x06, 0x1C, 0x06, 0x66, 0x3C, 0x00],
    "4": [0x0C, 0x1C, 0x3C, 0x6C, 0x7E, 0x0C, 0x0C, 0x00],
    "5": [0x7E, 0x60, 0x7C, 0x06, 0x06, 0x66, 0x3C, 0x00],
    "6": [0x3C, 0x60, 0x7C, 0x66, 0x66, 0x66, 0x3C, 0x00],
    "7": [0x7E, 0x66, 0x0C, 0x18, 0x18, 0x18, 0x18, 0x00],
    "8": [0x3C, 0x66, 0x66, 0x3C, 0x66, 0x66, 0x3C, 0x00],
    "9": [0x3C, 0x66, 0x66, 0x3E, 0x06, 0x66, 0x3C, 0x00],
    "A": [0x18, 0x3C, 0x66, 0x66, 0x7E, 0x66, 0x66, 0x00],
    "B": [0x7C, 0x66, 0x66, 0x7C, 0x66, 0x66, 0x7C, 0x00],
    "C": [0x3C, 0x66, 0x60, 0x60, 0x60, 0x66, 0x3C, 0x00],
    "D": [0x78, 0x6C, 0x66, 0x66, 0x66, 0x6C, 0x78, 0x00],
    "E": [0x7E, 0x60, 0x60, 0x78, 0x60, 0x60, 0x7E, 0x00],
    "F": [0x7E, 0x60, 0x60, 0x78, 0x60, 0x60, 0x60, 0x00],
    "G": [0x3C, 0x66, 0x60, 0x6E, 0x66, 0x66, 0x3E, 0x00],
    "H": [0x66, 0x66, 0x66, 0x7E, 0x66, 0x66, 0x66, 0x00],
    "I": [0x3C, 0x18, 0x18, 0x18, 0x18, 0x18, 0x3C, 0x00],
    "J": [0x1E, 0x0C, 0x0C, 0x0C, 0x6C, 0x6C, 0x38, 0x00],
    "K": [0x66, 0x6C, 0x78, 0x70, 0x78, 0x6C, 0x66, 0x00],
    "L": [0x60, 0x60, 0x60, 0x60, 0x60, 0x60, 0x7E, 0x00],
    "M": [0x63, 0x77, 0x7F, 0x6B, 0x63, 0x63, 0x63, 0x00],
    "N": [0x66, 0x76, 0x7E, 0x7E, 0x6E, 0x66, 0x66, 0x00],
    "O": [0x3C, 0x66, 0x66, 0x66, 0x66, 0x66, 0x3C, 0x00],
    "P": [0x7C, 0x66, 0x66, 0x7C, 0x60, 0x60, 0x60, 0x00],
    "Q": [0x3C, 0x66, 0x66, 0x66, 0x6A, 0x6C, 0x36, 0x00],
    "R": [0x7C, 0x66, 0x66, 0x7C, 0x6C, 0x66, 0x66, 0x00],
    "S": [0x3C, 0x66, 0x60, 0x3C, 0x06, 0x66, 0x3C, 0x00],
    "T": [0x7E, 0x18, 0x18, 0x18, 0x18, 0x18, 0x18, 0x00],
    "U": [0x66, 0x66, 0x66, 0x66, 0x66, 0x66, 0x3C, 0x00],
    "V": [0x66, 0x66, 0x66, 0x66, 0x66, 0x3C, 0x18, 0x00],
    "W": [0x63, 0x63, 0x63, 0x6B, 0x7F, 0x77, 0x63, 0x00],
    "X": [0x66, 0x66, 0x3C, 0x18, 0x3C, 0x66, 0x66, 0x00],
    "Y": [0x66, 0x66, 0x66, 0x3C, 0x18, 0x18, 0x18, 0x00],
    "Z": [0x7E, 0x06, 0x0C, 0x18, 0x30, 0x60, 0x7E, 0x00],
    ">": [0x60, 0x30, 0x18, 0x0C, 0x18, 0x30, 0x60, 0x00],
}


def make_2bpp_tile(rows_8: list[int], color_idx: int = 3) -> bytes:
    p0 = bytes(rows_8) if (color_idx & 1) else bytes(8)
    p1 = bytes(rows_8) if (color_idx & 2) else bytes(8)
    return p0 + p1


def build_chr_bank(mm2_bytes: bytes) -> bytearray:
    """Build 8KB CHR-ROM:
    - $0000-$0FFF (256 tiles): Real Mega Man 2 sprites from mm2.nes
    - $1000-$1FFF (256 tiles): ASCII font + SF2 HUD & Arena tiles
    """
    prg = mm2_bytes[16:]
    chr_rom = bytearray(8192)

    # Pattern table 0: 144 Mega Man tiles (B0:$9000) + 96 common tiles (B9:$8000) = 240 tiles
    mm_tiles = prg[0 * 16384 + 0x1000 : 0 * 16384 + 0x1000 + 144 * 16]
    common_tiles = prg[9 * 16384 + 0x0000 : 9 * 16384 + 0x0000 + 96 * 16]
    chr_rom[0 : len(mm_tiles)] = mm_tiles
    chr_rom[144 * 16 : 144 * 16 + len(common_tiles)] = common_tiles

    # Pattern table 1 (offset 4096): ASCII mapped directly by ASCII code (0x20..0x5F)
    pt1 = 4096
    for ch, bitmap in FONT_8X8.items():
        code = ord(ch)
        tile = make_2bpp_tile(bitmap, color_idx=3)
        chr_rom[pt1 + code * 16 : pt1 + (code + 1) * 16] = tile

    # Custom UI tiles at 0x80..0x85 in PT1:
    # 0x80 = solid HP bar full (color 2), 0x81 = empty HP bar (color 1)
    chr_rom[pt1 + 0x80 * 16 : pt1 + 0x81 * 16] = make_2bpp_tile([0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00], 2)
    chr_rom[pt1 + 0x81 * 16 : pt1 + 0x82 * 16] = make_2bpp_tile([0xFF, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xFF], 1)
    # 0x82 = Arena brick floor
    chr_rom[pt1 + 0x82 * 16 : pt1 + 0x83 * 16] = make_2bpp_tile([0xFF, 0x81, 0x81, 0xFF, 0xFF, 0x18, 0x18, 0xFF], 2)
    # 0x83 = Border box
    chr_rom[pt1 + 0x83 * 16 : pt1 + 0x84 * 16] = make_2bpp_tile([0xFF, 0xC3, 0xA5, 0x99, 0x99, 0xA5, 0xC3, 0xFF], 1)

    return chr_rom


def build_prg_rom() -> tuple[bytearray, dict[str, int]]:
    asm = Assembler(0x8000)

    # Zero-page variables
    ZP_VARS = {
        "NMI_READY": 0x00,
        "FRAME_CNT": 0x01,
        "GAME_STATE": 0x02,   # 0=Title, 1=CharSel, 2=VS, 3=Battle, 4=Victory
        "PAD1": 0x03,
        "PAD1_PREV": 0x04,
        "PAD1_TRIG": 0x05,
        "P1_CHAR": 0x06,      # 0..8
        "CPU_CHAR": 0x07,     # 0..8
        "STATE_TIMER": 0x08,
        "P1_X": 0x09,
        "P1_Y": 0x0A,
        "P1_VY": 0x0B,
        "P1_FACING": 0x0C,    # 0=right, 1=left
        "P1_HP": 0x0D,        # 0..28
        "CPU_X": 0x0E,
        "CPU_Y": 0x0F,
        "CPU_VY": 0x10,
        "CPU_FACING": 0x11,
        "CPU_HP": 0x12,       # 0..28
        "P1_PROJ_ACT": 0x13,
        "P1_PROJ_X": 0x14,
        "P1_PROJ_Y": 0x15,
        "P1_PROJ_DIR": 0x16,
        "CPU_PROJ_ACT": 0x17,
        "CPU_PROJ_X": 0x18,
        "CPU_PROJ_Y": 0x19,
        "CPU_PROJ_DIR": 0x1A,
        "ROUND_TIMER": 0x1B,  # 99 down to 0
        "SEC_FRAMES": 0x1C,
        "WINNER": 0x1D,       # 1=P1, 2=CPU
        "PTR_LO": 0x1E,
        "PTR_HI": 0x1F,
        "SCREEN_DIRTY": 0x20,
        "TMP0": 0x21,
        "TMP1": 0x22,
    }

    lines = [
        ".ORG $8000",
        "RESET:",
        "  SEI",
        "  CLD",
        "  LDX #$40",
        "  STX $4017",       # disable APU frame IRQ
        "  LDX #$FF",
        "  TXS",
        "  INX",
        "  STX $2000",       # disable NMI
        "  STX $2001",       # disable rendering
        "  STX $4010",
        "VBLANK1:",
        "  BIT $2002",
        "  BPL VBLANK1",
        "CLR_RAM:",
        "  LDA #$00",
        "  STA $0000,X",
        "  STA $0100,X",
        "  STA $0300,X",
        "  STA $0400,X",
        "  LDA #$FE",
        "  STA $0200,X",     # hide OAM sprites
        "  INX",
        "  BNE CLR_RAM",
        "VBLANK2:",
        "  BIT $2002",
        "  BPL VBLANK2",

        # Load palettes
        "  JSR LOAD_PALETTES",
        "  LDA #$00",
        "  STA $02",         # GAME_STATE = 0 (Title)
        "  LDA #$01",
        "  STA $20",         # SCREEN_DIRTY = 1
        "  JSR RENDER_SCREEN",
        "  LDA #$90",        # NMI on, BG PT1 ($1000), Sprite PT0 ($0000)
        "  STA $2000",
        "  LDA #$1E",        # Show BG + Sprites
        "  STA $2001",

        "MAIN_LOOP:",
        "  LDA $00",         # wait for NMI
        "  BEQ MAIN_LOOP",
        "  LDA #$00",
        "  STA $00",
        "  INC $01",         # FRAME_CNT++
        "  JSR READ_PAD1",

        "  LDA $20",
        "  BEQ NO_DIRTY",
        "  LDA #$00",
        "  STA $20",
        "  JSR RENDER_SCREEN",
        "NO_DIRTY:",

        "  LDA $02",
        "  CMP #$00",
        "  BEQ DO_TITLE",
        "  CMP #$01",
        "  BEQ DO_CHARSEL",
        "  CMP #$02",
        "  BEQ DO_VS",
        "  CMP #$03",
        "  BEQ DO_BATTLE",
        "  JMP DO_VICTORY",

        # --- STATE 0: TITLE ---
        "DO_TITLE:",
        "  LDA $05",         # PAD1_TRIG
        "  AND #$10",        # START
        "  BEQ TITLE_DONE",
        "  LDA #$01",
        "  STA $02",         # -> CharSel
        "  STA $20",
        "TITLE_DONE:",
        "  JSR HIDE_SPRITES",
        "  JMP MAIN_LOOP",

        # --- STATE 1: CHAR SELECT ---
        "DO_CHARSEL:",
        "  LDA $05",
        "  AND #$01",        # RIGHT
        "  BEQ CS_NO_R",
        "  INC $06",
        "  LDA $06",
        "  CMP #$09",
        "  BCC CS_NO_R",
        "  LDA #$00",
        "  STA $06",
        "CS_NO_R:",
        "  LDA $05",
        "  AND #$02",        # LEFT
        "  BEQ CS_NO_L",
        "  DEC $06",
        "  BPL CS_NO_L",
        "  LDA #$08",
        "  STA $06",
        "CS_NO_L:",
        "  LDA $05",
        "  AND #$90",        # START or A
        "  BEQ CS_DRAW",
        # Pick CPU opponent = (P1_CHAR + 1) % 9
        "  LDA $06",
        "  CLC",
        "  ADC #$01",
        "  CMP #$09",
        "  BCC CS_CPU_OK",
        "  LDA #$00",
        "CS_CPU_OK:",
        "  STA $07",
        "  LDA #$5A",        # 90 frames VS screen
        "  STA $08",
        "  LDA #$02",
        "  STA $02",         # -> VS Screen
        "  STA $20",
        "  JMP MAIN_LOOP",
        "CS_DRAW:",
        # Draw cursor sprite at selected fighter
        "  JSR DRAW_CS_CURSOR",
        "  JMP MAIN_LOOP",

        # --- STATE 2: VS SCREEN ---
        "DO_VS:",
        "  JSR HIDE_SPRITES",
        "  LDA $05",
        "  AND #$90",        # START or A skips VS
        "  BNE VS_GO_BATTLE",
        "  DEC $08",
        "  BNE VS_DONE",
        "VS_GO_BATTLE:",
        "  JSR INIT_BATTLE",
        "  LDA #$03",
        "  STA $02",
        "  STA $20",
        "VS_DONE:",
        "  JMP MAIN_LOOP",

        # --- STATE 3: BATTLE ---
        "DO_BATTLE:",
        "  JSR UPDATE_P1",
        "  JSR UPDATE_CPU",
        "  JSR UPDATE_PROJS",
        "  JSR UPDATE_TIMER",
        "  JSR DRAW_FIGHTERS",
        # Check KO
        "  LDA $0D",         # P1_HP
        "  BEQ CPU_WINS",
        "  LDA $12",         # CPU_HP
        "  BEQ P1_WINS",
        "  JMP MAIN_LOOP",
        "P1_WINS:",
        "  LDA #$01",
        "  STA $1D",
        "  JMP GO_VICTORY",
        "CPU_WINS:",
        "  LDA #$02",
        "  STA $1D",
        "GO_VICTORY:",
        "  LDA #$04",
        "  STA $02",
        "  STA $20",
        "  JMP MAIN_LOOP",

        # --- STATE 4: VICTORY ---
        "DO_VICTORY:",
        "  JSR HIDE_SPRITES",
        "  LDA $05",
        "  AND #$10",        # START
        "  BEQ VIC_DONE",
        "  LDA #$01",
        "  STA $02",         # back to CharSel
        "  STA $20",
        "VIC_DONE:",
        "  JMP MAIN_LOOP",

        # === SUBROUTINES ===
        "READ_PAD1:",
        "  LDA $03",
        "  STA $04",
        "  LDA #$01",
        "  STA $4016",
        "  LDA #$00",
        "  STA $4016",
        "  LDX #$08",
        "RP_LOOP:",
        "  LDA $4016",
        "  LSR A",
        "  ROL $03",
        "  DEX",
        "  BNE RP_LOOP",
        "  LDA $04",
        "  EOR #$FF",
        "  AND $03",
        "  STA $05",
        "  RTS",

        "HIDE_SPRITES:",
        "  LDX #$00",
        "  LDA #$FE",
        "HS_LOOP:",
        "  STA $0200,X",
        "  INX",
        "  INX",
        "  INX",
        "  INX",
        "  BNE HS_LOOP",
        "  RTS",

        "DRAW_CS_CURSOR:",
        "  JSR HIDE_SPRITES",
        "  LDA #$48",        # Y
        "  STA $0200",
        "  LDA #$10",        # Mega Man helmet tile from MM2 CHR!
        "  STA $0201",
        "  LDA #$00",
        "  STA $0202",
        "  LDA $06",         # P1_CHAR * 24 + 24
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  ASL A",
        "  CLC",
        "  ADC #$24",
        "  STA $0203",
        "  RTS",

        "INIT_BATTLE:",
        "  LDA #$38",
        "  STA $09",         # P1_X = 56
        "  LDA #$B0",
        "  STA $0A",         # P1_Y = 176 (floor)
        "  LDA #$00",
        "  STA $0B",         # P1_VY = 0
        "  STA $0C",         # P1_FACING = right
        "  STA $13",         # P1_PROJ_ACT = 0
        "  STA $17",         # CPU_PROJ_ACT = 0
        "  LDA #$1C",        # 28 HP
        "  STA $0D",
        "  STA $12",
        "  LDA #$B8",
        "  STA $0E",         # CPU_X = 184
        "  LDA #$B0",
        "  STA $0F",         # CPU_Y = 176
        "  LDA #$00",
        "  STA $10",
        "  LDA #$01",
        "  STA $11",         # CPU_FACING = left
        "  LDA #$63",        # 99s
        "  STA $1B",
        "  LDA #$3C",
        "  STA $1C",
        "  RTS",

        "UPDATE_P1:",
        "  LDA $03",
        "  AND #$01",        # RIGHT
        "  BEQ P1_NO_R",
        "  LDA $09",
        "  CMP #$DC",
        "  BCS P1_NO_R",
        "  INC $09",
        "  INC $09",
        "  LDA #$00",
        "  STA $0C",
        "P1_NO_R:",
        "  LDA $03",
        "  AND #$02",        # LEFT
        "  BEQ P1_NO_L",
        "  LDA $09",
        "  CMP #$14",
        "  BCC P1_NO_L",
        "  DEC $09",
        "  DEC $09",
        "  LDA #$01",
        "  STA $0C",
        "P1_NO_L:",
        # Jump (A = $80)
        "  LDA $05",
        "  AND #$80",
        "  BEQ P1_PHYS",
        "  LDA $0A",
        "  CMP #$B0",
        "  BNE P1_PHYS",
        "  LDA #$FA",        # -6 velocity
        "  STA $0B",
        "P1_PHYS:",
        "  LDA $0A",
        "  CLC",
        "  ADC $0B",
        "  STA $0A",
        "  CMP #$B0",
        "  BCC P1_AIR",
        "  LDA #$B0",
        "  STA $0A",
        "  LDA #$00",
        "  STA $0B",
        "  JMP P1_SHOOT",
        "P1_AIR:",
        "  LDA $01",
        "  AND #$03",
        "  BNE P1_SHOOT",
        "  INC $0B",
        "P1_SHOOT:",
        "  LDA $05",
        "  AND #$40",        # B button = shoot
        "  BEQ P1_DONE",
        "  LDA $13",
        "  BNE P1_DONE",
        "  LDA #$01",
        "  STA $13",
        "  LDA $09",
        "  STA $14",
        "  LDA $0A",
        "  STA $15",
        "  LDA $0C",
        "  STA $16",
        "P1_DONE:",
        "  RTS",

        "UPDATE_CPU:",
        # Simple Robot Master AI: walk toward/away & shoot periodically
        "  LDA $01",
        "  AND #$3F",
        "  BNE CPU_MOVE",
        "  LDA $17",
        "  BNE CPU_MOVE",
        "  LDA #$01",
        "  STA $17",
        "  LDA $0E",
        "  STA $18",
        "  LDA $0F",
        "  STA $19",
        "  LDA #$01",
        "  STA $1A",
        "CPU_MOVE:",
        "  LDA $01",
        "  AND #$01",
        "  BEQ CPU_DONE",
        "  LDA $0E",
        "  CMP $09",
        "  BCC CPU_GO_R",
        "  CMP #$90",
        "  BCC CPU_DONE",
        "  DEC $0E",
        "  RTS",
        "CPU_GO_R:",
        "  CMP #$D8",
        "  BCS CPU_DONE",
        "  INC $0E",
        "CPU_DONE:",
        "  RTS",

        "UPDATE_PROJS:",
        "  LDA $13",
        "  BEQ UP_CPU_P",
        "  LDA $16",
        "  BNE P1P_LEFT",
        "  LDA $14",
        "  CLC",
        "  ADC #$04",
        "  STA $14",
        "  CMP #$F0",
        "  BCC P1P_HIT",
        "  LDA #$00",
        "  STA $13",
        "  JMP UP_CPU_P",
        "P1P_LEFT:",
        "  LDA $14",
        "  SEC",
        "  SBC #$04",
        "  STA $14",
        "  CMP #$08",
        "  BCS P1P_HIT",
        "  LDA #$00",
        "  STA $13",
        "  JMP UP_CPU_P",
        "P1P_HIT:",
        # Check X distance to CPU_X
        "  LDA $14",
        "  SEC",
        "  SBC $0E",
        "  BPL P1P_POS",
        "  EOR #$FF",
        "  CLC",
        "  ADC #$01",
        "P1P_POS:",
        "  CMP #$0C",
        "  BCS UP_CPU_P",
        "  LDA #$00",
        "  STA $13",
        "  LDA $12",
        "  BEQ UP_CPU_P",
        "  SEC",
        "  SBC #$04",
        "  BPL CPU_HP_OK",
        "  LDA #$00",
        "CPU_HP_OK:",
        "  STA $12",

        "UP_CPU_P:",
        "  LDA $17",
        "  BEQ UP_DONE",
        "  LDA $18",
        "  SEC",
        "  SBC #$03",
        "  STA $18",
        "  CMP #$08",
        "  BCS CPUP_HIT",
        "  LDA #$00",
        "  STA $17",
        "  RTS",
        "CPUP_HIT:",
        "  LDA $18",
        "  SEC",
        "  SBC $09",
        "  BPL CPUP_POS",
        "  EOR #$FF",
        "  CLC",
        "  ADC #$01",
        "CPUP_POS:",
        "  CMP #$0C",
        "  BCS UP_DONE",
        "  LDA #$00",
        "  STA $17",
        "  LDA $0D",
        "  BEQ UP_DONE",
        "  SEC",
        "  SBC #$02",
        "  BPL P1_HP_OK",
        "  LDA #$00",
        "P1_HP_OK:",
        "  STA $0D",
        "UP_DONE:",
        "  RTS",

        "UPDATE_TIMER:",
        "  DEC $1C",
        "  BNE UT_DONE",
        "  LDA #$3C",
        "  STA $1C",
        "  LDA $1B",
        "  BEQ UT_DONE",
        "  DEC $1B",
        "UT_DONE:",
        "  RTS",

        "DRAW_FIGHTERS:",
        "  JSR HIDE_SPRITES",
        # P1 2x2 meta-sprite (Mega Man tiles 0x00, 0x01, 0x04, 0x05 from mm2.nes!)
        "  LDA $0A",
        "  STA $0200",
        "  LDA #$00",
        "  STA $0201",
        "  LDA #$00",
        "  STA $0202",
        "  LDA $09",
        "  STA $0203",

        "  LDA $0A",
        "  CLC",
        "  ADC #$08",
        "  STA $0204",
        "  LDA #$04",
        "  STA $0205",
        "  LDA #$00",
        "  STA $0206",
        "  LDA $09",
        "  STA $0207",

        # CPU fighter (palette 1)
        "  LDA $0F",
        "  STA $0208",
        "  LDA #$00",
        "  STA $0209",
        "  LDA #$41",        # flip H + palette 1
        "  STA $020A",
        "  LDA $0E",
        "  STA $020B",

        "  LDA $0F",
        "  CLC",
        "  ADC #$08",
        "  STA $020C",
        "  LDA #$04",
        "  STA $020D",
        "  LDA #$41",
        "  STA $020E",
        "  LDA $0E",
        "  STA $020F",

        # P1 Projectile
        "  LDA $13",
        "  BEQ DF_CPUP",
        "  LDA $15",
        "  STA $0210",
        "  LDA #$90",
        "  STA $0211",
        "  LDA #$02",
        "  STA $0212",
        "  LDA $14",
        "  STA $0213",
        "DF_CPUP:",
        "  LDA $17",
        "  BEQ DF_DONE",
        "  LDA $19",
        "  STA $0214",
        "  LDA #$90",
        "  STA $0215",
        "  LDA #$03",
        "  STA $0216",
        "  LDA $18",
        "  STA $0217",
        "DF_DONE:",
        "  RTS",

        "LOAD_PALETTES:",
        "  BIT $2002",
        "  LDA #$3F",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDX #$00",
        "LP_LOOP:",
        "  LDA PAL_DATA,X",
        "  STA $2007",
        "  INX",
        "  CPX #$20",
        "  BNE LP_LOOP",
        "  RTS",

        "RENDER_SCREEN:",
        "  LDA #$00",
        "  STA $2001",       # rendering off during nametable upload
        "  BIT $2002",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        # Clear nametable ($2000..$23BF = 960 bytes)
        "  LDA #$20",        # space
        "  LDX #$00",
        "  LDY #$04",
        "CLS_LOOP:",
        "  STA $2007",
        "  INX",
        "  BNE CLS_LOOP",
        "  DEY",
        "  BNE CLS_LOOP",

        "  LDA $02",
        "  CMP #$00",
        "  BEQ RS_TITLE",
        "  CMP #$01",
        "  BEQ RS_CHARSEL",
        "  CMP #$02",
        "  BEQ RS_VS",
        "  CMP #$03",
        "  BEQ RS_BATTLE",
        "  JMP RS_VICTORY",

        "RS_TITLE:",
        "  LDX #$00",
        "  LDA #$21",
        "  STA $2006",
        "  LDA #$08",
        "  STA $2006",
        "RST_1:",
        "  LDA STR_TITLE1,X",
        "  BEQ RST_2_SET",
        "  STA $2007",
        "  INX",
        "  BNE RST_1",
        "RST_2_SET:",
        "  LDX #$00",
        "  LDA #$21",
        "  STA $2006",
        "  LDA #$46",
        "  STA $2006",
        "RST_2:",
        "  LDA STR_TITLE2,X",
        "  BEQ RST_3_SET",
        "  STA $2007",
        "  INX",
        "  BNE RST_2",
        "RST_3_SET:",
        "  LDX #$00",
        "  LDA #$22",
        "  STA $2006",
        "  LDA #$0A",
        "  STA $2006",
        "RST_3:",
        "  LDA STR_START,X",
        "  BEQ RST_END",
        "  STA $2007",
        "  INX",
        "  BNE RST_3",
        "RST_END:",
        "  JMP RS_DONE",

        "RS_CHARSEL:",
        "  LDX #$00",
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$88",
        "  STA $2006",
        "RSCS_1:",
        "  LDA STR_CHARSEL,X",
        "  BEQ RSCS_END",
        "  STA $2007",
        "  INX",
        "  BNE RSCS_1",
        "RSCS_END:",
        "  JMP RS_DONE",

        "RS_VS:",
        "  LDX #$00",
        "  LDA #$21",
        "  STA $2006",
        "  LDA #$AC",
        "  STA $2006",
        "RSVS_1:",
        "  LDA STR_VS,X",
        "  BEQ RSVS_END",
        "  STA $2007",
        "  INX",
        "  BNE RSVS_1",
        "RSVS_END:",
        "  JMP RS_DONE",

        "RS_BATTLE:",
        # Draw SF2 Health Bars at row 2 ($2042..$205D)
        "  LDA #$20",
        "  STA $2006",
        "  LDA #$42",
        "  STA $2006",
        "  LDX #$0C",
        "  LDA #$80",
        "RSB_HP1:",
        "  STA $2007",
        "  DEX",
        "  BNE RSB_HP1",
        "  LDA #$4B",        # 'K'
        "  STA $2007",
        "  LDA #$4F",        # 'O'
        "  STA $2007",
        "  LDX #$0C",
        "  LDA #$80",
        "RSB_HP2:",
        "  STA $2007",
        "  DEX",
        "  BNE RSB_HP2",
        # Draw Arena Floor at row 24 ($2300..$231F)
        "  LDA #$23",
        "  STA $2006",
        "  LDA #$00",
        "  STA $2006",
        "  LDX #$20",
        "  LDA #$82",
        "RSB_FL:",
        "  STA $2007",
        "  DEX",
        "  BNE RSB_FL",
        "  JMP RS_DONE",

        "RS_VICTORY:",
        "  LDX #$00",
        "  LDA #$21",
        "  STA $2006",
        "  LDA #$8B",
        "  STA $2006",
        "RSV_1:",
        "  LDA STR_WIN,X",
        "  BEQ RS_DONE",
        "  STA $2007",
        "  INX",
        "  BNE RSV_1",

        "RS_DONE:",
        "  LDA #$00",
        "  STA $2005",
        "  STA $2005",
        "  LDA #$1E",
        "  STA $2001",
        "  RTS",

        # === NMI HANDLER ===
        "NMI:",
        "  PHA",
        "  TXA",
        "  PHA",
        "  TYA",
        "  PHA",
        "  LDA #$00",
        "  STA $2003",
        "  LDA #$02",
        "  STA $4014",       # OAM DMA $0200 -> PPU
        "  LDA #$01",
        "  STA $00",         # NMI_READY = 1
        "  PLA",
        "  TAY",
        "  PLA",
        "  TAX",
        "  PLA",
        "  RTI",

        "IRQ:",
        "  RTI",

        # === DATA ===
        "PAL_DATA:",
        "  .BYTE $0F, $11, $21, $30, $0F, $16, $27, $30, $0F, $19, $29, $30, $0F, $00, $10, $30",
        "  .BYTE $0F, $2C, $11, $30, $0F, $16, $27, $30, $0F, $28, $38, $30, $0F, $21, $31, $30",

        'STR_TITLE1: .ASCII "MEGA FIGHTER II"',
        "  .BYTE $00",
        'STR_TITLE2: .ASCII "THE WORLD WARRIORS"',
        "  .BYTE $00",
        'STR_START: .ASCII "PRESS START"',
        "  .BYTE $00",
        'STR_CHARSEL: .ASCII "PLAYER SELECT"',
        "  .BYTE $00",
        'STR_VS: .ASCII "P1  VS  CPU"',
        "  .BYTE $00",
        'STR_WIN: .ASCII "YOU WIN!"',
        "  .BYTE $00",

        ".ORG $FFFA",
        ".WORD NMI",
        ".WORD RESET",
        ".WORD IRQ",
    ]

    for line in lines:
        asm.emit(line)

    prg = asm.assemble(32768, 0x8000)
    syms = {**ZP_VARS, **{k: v for k, v in asm.labels.items()}}
    return prg, syms


def main():
    mm2_bytes = MM2_PATH.read_bytes()
    chr_rom = build_chr_bank(mm2_bytes)
    prg_rom, syms = build_prg_rom()

    # iNES Header: NROM-256 (2x16KB PRG, 1x8KB CHR, Mapper 0, Horizontal mirroring)
    header = bytes([
        0x4E, 0x45, 0x53, 0x1A,  # "NES\x1a"
        0x02,                    # 2 * 16KB PRG
        0x01,                    # 1 * 8KB CHR
        0x00,                    # Mapper 0, Horizontal
        0x00,                    # Mapper 0
        0, 0, 0, 0, 0, 0, 0, 0
    ])

    OUT_ROM.parent.mkdir(parents=True, exist_ok=True)
    OUT_SYM.parent.mkdir(parents=True, exist_ok=True)
    OUT_ROM.write_bytes(header + prg_rom + chr_rom)
    OUT_SYM.write_text(json.dumps(syms, indent=2), encoding="utf-8")

    print(f"Built iNES ROM: {OUT_ROM} ({OUT_ROM.stat().st_size} bytes)")
    print(f"Wrote symbols:  {OUT_SYM}")


if __name__ == "__main__":
    main()
