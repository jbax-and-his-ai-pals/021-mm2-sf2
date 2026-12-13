"""
Verification tests for the patched Mega Man 2 ROM (play/mm2_sf2.nes)
and IPS patch (play/mm2_sf2.ips).
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src" / "nes"))

from patch_mm2 import apply_ips_patch

BASE_ROM = ROOT / "roms" / "mm2.nes"
PATCHED_ROM = ROOT / "play" / "mm2_sf2.nes"
IPS_PATH = ROOT / "play" / "mm2_sf2.ips"
SYM_PATH = ROOT / "build" / "mm2_sf2.sym.json"


class Mini6502HookRunner:
    """Minimal 6502 executor to verify the Bank 15 SF2_BOSS_HOOK subroutine."""

    def __init__(self, rom_bytes: bytes):
        self.prg = rom_bytes[16:]
        self.ram = bytearray(2048)
        self.a = 0
        self.x = 0
        self.y = 0
        self.p = 0
        self.pc = 0

    def read(self, addr: int) -> int:
        if addr < 0x2000:
            return self.ram[addr & 0x7FF]
        if addr >= 0xC000:
            return self.prg[15 * 16384 + (addr - 0xC000)]
        if addr >= 0x8000:
            return self.prg[10 * 16384 + (addr - 0x8000)]
        return 0

    def write(self, addr: int, val: int):
        if addr < 0x2000:
            self.ram[addr & 0x7FF] = val & 0xFF

    def set_zn(self, v: int) -> int:
        v &= 0xFF
        self.p = (self.p & ~0x82) | (0x02 if v == 0 else 0) | (0x80 if (v & 0x80) else 0)
        return v

    def call_rts(self, start_pc: int, max_steps: int = 200):
        self.pc = start_pc
        for _ in range(max_steps):
            op = self.read(self.pc)
            self.pc += 1
            if op == 0x60:  # RTS
                return
            elif op == 0x20:  # JSR (stub $C000 bankswitch)
                lo = self.read(self.pc); hi = self.read(self.pc + 1); self.pc += 2
                _ = lo | (hi << 8)
            elif op == 0xA9:  # LDA imm
                self.a = self.set_zn(self.read(self.pc)); self.pc += 1
            elif op == 0xA5:  # LDA zp
                self.a = self.set_zn(self.read(self.read(self.pc))); self.pc += 1
            elif op == 0xBD:  # LDA abs,X
                lo = self.read(self.pc); hi = self.read(self.pc + 1); self.pc += 2
                self.a = self.set_zn(self.read((lo | (hi << 8)) + self.x))
            elif op == 0xA2:  # LDX imm
                self.x = self.set_zn(self.read(self.pc)); self.pc += 1
            elif op == 0xAE:  # LDX abs
                lo = self.read(self.pc); hi = self.read(self.pc + 1); self.pc += 2
                self.x = self.set_zn(self.read(lo | (hi << 8)))
            elif op == 0x85:  # STA zp
                self.write(self.read(self.pc), self.a); self.pc += 1
            elif op == 0x86:  # STX zp
                self.write(self.read(self.pc), self.x); self.pc += 1
            elif op == 0xC9:  # CMP imm
                v = self.read(self.pc); self.pc += 1
                self.p = (self.p & ~1) | (1 if self.a >= v else 0)
                self.set_zn(self.a - v)
            elif op == 0xE0:  # CPX imm
                v = self.read(self.pc); self.pc += 1
                self.p = (self.p & ~1) | (1 if self.x >= v else 0)
                self.set_zn(self.x - v)
            elif op == 0xB0:  # BCS
                off = self.read(self.pc); self.pc += 1
                if self.p & 1:
                    self.pc += off - (256 if off >= 0x80 else 0)
            elif op == 0x90:  # BCC
                off = self.read(self.pc); self.pc += 1
                if not (self.p & 1):
                    self.pc += off - (256 if off >= 0x80 else 0)
            else:
                raise NotImplementedError(f"Opcode 0x{op:02X} at 0x{self.pc - 1:04X}")
        raise RuntimeError("Hook did not RTS")


class TestPatchedMM2Rom(unittest.TestCase):
    def test_ips_patch_round_trip(self):
        orig = BASE_ROM.read_bytes()
        patched = PATCHED_ROM.read_bytes()
        ips = IPS_PATH.read_bytes()

        self.assertEqual(len(patched), 262160)
        self.assertEqual(patched[:4], b"NES\x1a")
        self.assertEqual(patched[4], 16)  # 16 PRG banks
        self.assertTrue(ips.startswith(b"PATCH"))
        self.assertTrue(ips.endswith(b"EOF"))
        self.assertEqual(apply_ips_patch(orig, ips), patched)

    def test_title_screen_and_world_select_hook(self):
        patched = PATCHED_ROM.read_bytes()
        syms = json.loads(SYM_PATH.read_text(encoding="utf-8"))
        bank13 = patched[16 + 13 * 16384 : 16 + 14 * 16384]
        self.assertIn(b"SF2@PLAY", bank13)
        self.assertIn(b"TOURNEY@", bank13)
        self.assertIn(b"WORLD@WARRIORS", bank13)
        # Bank 13 $8015 must JMP SF2_WORLD_SELECT
        ws = syms["SF2_WORLD_SELECT"]
        self.assertEqual(bank13[0x0015 : 0x0018], bytes([0x4C, ws & 0xFF, (ws >> 8) & 0xFF]))

    def test_sf2_boss_hook_single_ability(self):
        patched = PATCHED_ROM.read_bytes()
        syms = json.loads(SYM_PATH.read_text(encoding="utf-8"))
        cpu = Mini6502HookRunner(patched)

        expected_masks = [0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x01]
        expected_weaps = [0, 1, 2, 3, 4, 5, 6, 7, 8, 1]

        for stage in range(8):
            for fighter in range(10):
                cpu.ram[syms["STAGE_VAR"]] = stage
                cpu.ram[syms["P1_FIGHTER"]] = fighter
                cpu.ram[syms["CHECKPOINT_VAR"]] = 0
                cpu.ram[syms["WEAPONS_UNLOCKED"]] = 0xFF
                cpu.ram[syms["EQUIPPED_WEAPON"]] = 0
                cpu.call_rts(syms["SF2_BOSS_HOOK"])

                self.assertEqual(cpu.ram[syms["CHECKPOINT_VAR"]], 2)
                self.assertEqual(cpu.ram[syms["WEAPONS_UNLOCKED"]], expected_masks[fighter])
                self.assertEqual(cpu.ram[syms["EQUIPPED_WEAPON"]], expected_weaps[fighter])

        # Verify Wily stage (8) preserves checkpoint 3
        cpu.ram[syms["STAGE_VAR"]] = 8
        cpu.call_rts(syms["SF2_BOSS_HOOK"])
        self.assertEqual(cpu.ram[syms["CHECKPOINT_VAR"]], 3)

    def test_sf2_post_load_and_draw_p1_character_swap(self):
        patched = PATCHED_ROM.read_bytes()
        syms = json.loads(SYM_PATH.read_text(encoding="utf-8"))
        prg = patched[16:]

        # Verify Bank 14 $80CF and Bank 15 $CDF0/$CDA0 hooks are wired
        b14 = prg[14 * 16384 : 15 * 16384]
        pl = syms["SF2_POST_LOAD"]
        self.assertEqual(b14[0x00CF : 0x00D5], bytes([0x20, pl & 0xFF, (pl >> 8) & 0xFF, 0xEA, 0xEA, 0xEA]))

        b15 = prg[15 * 16384 : 16 * 16384]
        dp = syms["SF2_DRAW_P1"]
        jsr_dp = bytes([0x20, dp & 0xFF, (dp >> 8) & 0xFF])
        self.assertEqual(b15[0x0DF0 : 0x0DF3], jsr_dp)
        self.assertEqual(b15[0x0DA0 : 0x0DA3], jsr_dp)

        # Simulate SF2_POST_LOAD + SF2_DRAW_P1 for all 10 fighters
        ram = bytearray(2048)
        chr_ram = bytearray(8192)
        ppu_addr = [0]
        ppu_latch = [0]
        bank = [14]

        def r(addr):
            if addr < 0x2000: return ram[addr & 0x7FF]
            if addr == 0x2002: ppu_latch[0] = 0; return 0x80
            if addr >= 0xC000: return prg[15 * 16384 + (addr - 0xC000)]
            if addr >= 0x8000: return prg[bank[0] * 16384 + (addr - 0x8000)]
            return 0

        def w(addr, val):
            val &= 0xFF
            if addr < 0x2000: ram[addr & 0x7FF] = val
            elif addr == 0x2006:
                if ppu_latch[0] == 0: ppu_addr[0] = (val << 8) | (ppu_addr[0] & 0xFF); ppu_latch[0] = 1
                else: ppu_addr[0] = (ppu_addr[0] & 0xFF00) | val; ppu_latch[0] = 0
            elif addr == 0x2007:
                chr_ram[ppu_addr[0] & 0x1FFF] = val
                ppu_addr[0] = (ppu_addr[0] + 1) & 0x3FFF

        def run_call(start_pc):
            sp = [0xFD]
            a = x = y = p = 0
            def zn(v):
                nonlocal p
                v &= 0xFF
                p = (p & ~0x82) | (2 if v == 0 else 0) | (0x80 if v & 0x80 else 0)
                return v
            def push(v): ram[0x100 + sp[0]] = v & 0xFF; sp[0] = (sp[0] - 1) & 0xFF
            def pop(): sp[0] = (sp[0] + 1) & 0xFF; return ram[0x100 + sp[0]]
            push(0xFF); push(0xFE)
            pc = start_pc
            for _ in range(50000):
                if pc == 0xFFFF: return
                if pc == 0xC000: bank[0] = a; lo = pop(); hi = pop(); pc = ((hi << 8) | lo) + 1; continue
                if pc in (0xD2ED, 0xC4CD): lo = pop(); hi = pop(); pc = ((hi << 8) | lo) + 1; continue
                op = r(pc); pc += 1
                if op == 0x60: lo = pop(); hi = pop(); pc = ((hi << 8) | lo) + 1
                elif op == 0x20: lo = r(pc); hi = r(pc+1); pc += 2; push((pc-1)>>8); push((pc-1)&0xFF); pc = (hi<<8)|lo
                elif op == 0x4C: lo = r(pc); hi = r(pc+1); pc = (hi<<8)|lo
                elif op == 0x48: push(a)
                elif op == 0x68: a = zn(pop())
                elif op == 0x18: p &= ~1
                elif op == 0x38: p |= 1
                elif op == 0xA9: a = zn(r(pc)); pc += 1
                elif op == 0xA5: a = zn(r(r(pc))); pc += 1
                elif op == 0xAD: lo=r(pc); hi=r(pc+1); pc+=2; a=zn(r((hi<<8)|lo))
                elif op == 0xBD: lo=r(pc); hi=r(pc+1); pc+=2; a=zn(r(((hi<<8)|lo)+x))
                elif op == 0xB9: lo=r(pc); hi=r(pc+1); pc+=2; a=zn(r(((hi<<8)|lo)+y))
                elif op == 0xB1: zp=r(pc); pc+=1; ptr=r(zp)|(r(zp+1)<<8); a=zn(r((ptr+y)&0xFFFF))
                elif op == 0xA2: x = zn(r(pc)); pc += 1
                elif op == 0xA6: x = zn(r(r(pc))); pc += 1
                elif op == 0xA6: x = zn(r(r(pc))); pc += 1
                elif op == 0xAE: lo=r(pc); hi=r(pc+1); pc+=2; x=zn(r((hi<<8)|lo))
                elif op == 0xA0: y = zn(r(pc)); pc += 1
                elif op == 0xA4: y = zn(r(r(pc))); pc += 1
                elif op == 0xBC: lo=r(pc); hi=r(pc+1); pc+=2; y=zn(r(((hi<<8)|lo)+x))
                elif op == 0x85: w(r(pc), a); pc += 1
                elif op == 0x86: w(r(pc), x); pc += 1
                elif op == 0x8D: lo=r(pc); hi=r(pc+1); pc+=2; w((hi<<8)|lo, a)
                elif op == 0x9D: lo=r(pc); hi=r(pc+1); pc+=2; w(((hi<<8)|lo)+x, a)
                elif op == 0x99: lo=r(pc); hi=r(pc+1); pc+=2; w(((hi<<8)|lo)+y, a)
                elif op == 0xAA: x = zn(a)
                elif op == 0xA8: y = zn(a)
                elif op == 0x8A: a = zn(x)
                elif op == 0xE8: x = zn(x + 1)
                elif op == 0xC8: y = zn(y + 1)
                elif op == 0x88: y = zn(y - 1)
                elif op == 0xCA: x = zn(x - 1)
                elif op == 0xE6: zp=r(pc); pc+=1; w(zp, zn(r(zp)+1))
                elif op == 0xC6: zp=r(pc); pc+=1; w(zp, zn(r(zp)-1))
                elif op == 0xFE: lo=r(pc); hi=r(pc+1); pc+=2; addr=((hi<<8)|lo)+x; w(addr, zn(r(addr)+1))
                elif op == 0xDD: lo=r(pc); hi=r(pc+1); pc+=2; v=r(((hi<<8)|lo)+x); p=(p&~1)|(1 if a>=v else 0); zn(a-v)
                elif op == 0x29: a = zn(a & r(pc)); pc += 1
                elif op == 0x49: a = zn(a ^ r(pc)); pc += 1
                elif op == 0x45: zp=r(pc); pc+=1; a = zn(a ^ r(zp))
                elif op == 0x0A: p=(p&~1)|(1 if a&0x80 else 0); a=zn(a<<1)
                elif op == 0x2C: lo=r(pc); hi=r(pc+1); pc+=2; r((hi<<8)|lo)
                elif op == 0x24: zp=r(pc); pc+=1; v=r(zp); p=(p&~0xC2)|(v&0xC0)|(2 if (a&v)==0 else 0)
                elif op == 0x5E: lo=r(pc); hi=r(pc+1); pc+=2; addr=((hi<<8)|lo)+x; v=r(addr); p=(p&~1)|(v&1); w(addr, zn(v>>1))
                elif op == 0x65: zp=r(pc); pc+=1; res=a+r(zp)+(p&1); p=(p&~1)|(1 if res>255 else 0); a=zn(res)
                elif op == 0x69: v=r(pc); pc+=1; res=a+v+(p&1); p=(p&~1)|(1 if res>255 else 0); a=zn(res)
                elif op == 0x7D: lo=r(pc); hi=r(pc+1); pc+=2; v=r(((hi<<8)|lo)+x); res=a+v+(p&1); p=(p&~1)|(1 if res>255 else 0); a=zn(res)
                elif op == 0xE5: zp=r(pc); pc+=1; res=a-r(zp)-(1-(p&1)); p=(p&~1)|(1 if res>=0 else 0); a=zn(res)
                elif op == 0xE9: v=r(pc); pc+=1; res=a-v-(1-(p&1)); p=(p&~1)|(1 if res>=0 else 0); a=zn(res)
                elif op == 0xFD: lo=r(pc); hi=r(pc+1); pc+=2; v=r(((hi<<8)|lo)+x); res=a-v-(1-(p&1)); p=(p&~1)|(1 if res>=0 else 0); a=zn(res)
                elif op == 0xC5: v=r(r(pc)); pc+=1; p=(p&~1)|(1 if a>=v else 0); zn(a-v)
                elif op == 0x20: lo=r(pc); hi=r(pc+1); ret=pc+1; push((ret>>8)&0xFF); push(ret&0xFF); pc=(hi<<8)|lo
                elif op == 0xC6: addr=r(pc); pc+=1; ram[addr]=(ram[addr]-1)&0xFF; zn(ram[addr])
                elif op == 0xC9: v=r(pc); pc+=1; p=(p&~1)|(1 if a>=v else 0); zn(a-v)
                elif op == 0xE0: v=r(pc); pc+=1; p=(p&~1)|(1 if x>=v else 0); zn(x-v)
                elif op == 0xC0: v=r(pc); pc+=1; p=(p&~1)|(1 if y>=v else 0); zn(y-v)
                elif op in (0xF0, 0xD0, 0x90, 0xB0, 0x30):
                    off = r(pc); pc += 1
                    if off >= 128: off -= 256
                    if {0xF0: p&2, 0xD0: not(p&2), 0x90: not(p&1), 0xB0: p&1, 0x30: p&0x80}[op]: pc += off
                else:
                    raise NotImplementedError(f"Opcode 0x{op:02X} at 0x{pc-1:04X}")
            raise RuntimeError("Timeout")

        for fighter in range(10):
            ram[:] = bytearray(2048)
            chr_ram[:] = bytearray(8192)
            bank[0] = 14
            ram[syms["P1_FIGHTER"]] = fighter
            run_call(pl)
            self.assertEqual(bank[0], 14)

            nonzero_chr = sum(1 for b in chr_ram[:1536] if b != 0)
            if fighter == 0:
                self.assertEqual(nonzero_chr, 0)
            else:
                self.assertGreater(nonzero_chr, 500)
                self.assertEqual(ram[0x0366], 0x0F)

            bank[0] = 10
            ram[0x2B] = 0
            ram[0x0420] = 0xC0
            ram[0x0400] = 0x00
            ram[0x0460] = 0x80
            ram[0x04A0] = 0x80
            ram[0x06] = 0x00
            run_call(0xCDE7)
            oam_cnt = ram[0x06] // 4
            self.assertGreaterEqual(oam_cnt, 2)
            if fighter > 0:
                for i in range(oam_cnt):
                    tile = ram[0x200 + i * 4 + 1]
                    attr = ram[0x200 + i * 4 + 2]
                    self.assertTrue(tile < 0x60 or tile == 0x8F)
                    self.assertEqual(attr & 0x03, 0)

    def test_player_select_scanline_oam_and_custom_portraits(self):
        from patch_mm2 import FIGHTERS, build_vanilla_oam_overlays, build_5x2_attrs
        patched = PATCHED_ROM.read_bytes()
        prg = patched[16:]

        # 1. Verify <= 8 OAM sprites on every scanline 0..239
        oam, _, _ = build_vanilla_oam_overlays(prg)
        for sl in range(240):
            cnt = sum(1 for i in range(0, len(oam), 4) if oam[i] <= sl < oam[i] + 8)
            self.assertLessEqual(cnt, 8, f"Scanline {sl} has {cnt} sprites")

        # 2. Verify per-quadrant attributes (Metal, Crash, Wily, Mega Man)
        attrs = build_5x2_attrs()
        def get_quads(row, col):
            ar0, ac0 = row // 2, col // 2
            def cell(r, c):
                b = attrs[(r // 2) * 8 + (c // 2)]
                shift = ((r & 1) * 2 + (c & 1)) * 2
                return (b >> shift) & 3
            return (cell(ar0, ac0), cell(ar0, ac0 + 1), cell(ar0 + 1, ac0), cell(ar0 + 1, ac0 + 1))

        for f in FIGHTERS:
            self.assertEqual(get_quads(*f["rc"]), f["quads"], f["name"])

        # 3. Verify Mega Man ($AAAF..$ABAE) and Dr. Wily ($ABAF..$ACAE) custom CHR in Bank 11
        b11 = prg[11 * 16384 : 12 * 16384]
        mm_chr = b11[0x2AAF : 0x2BAF]
        wily_chr = b11[0x2BAF : 0x2CAF]
        self.assertGreater(sum(1 for b in mm_chr if b != 0), 100)
        self.assertGreater(sum(1 for b in wily_chr if b != 0), 100)

        # 4. Verify VS_EXIT in Bank 15 chains into Bank 13 $847E + JMP $80EA
        b15 = prg[15 * 16384 : 16 * 16384]
        vs_exit_seq = bytes([0xA9, 0x0D, 0x20, 0x00, 0xC0, 0x20, 0x7E, 0x84, 0x4C, 0xEA, 0x80])
        self.assertIn(vs_exit_seq, b15)

    def test_charsel_no_midframe_ppu_disable_and_portraits(self):
        from patch_mm2 import DR_WILY_PORTRAIT, build_vanilla_oam_overlays
        patched = PATCHED_ROM.read_bytes()
        prg = patched[16:]
        b15 = prg[15 * 16384 : 16 * 16384]

        # 1. Regression: CS_LOOP must NEVER write $06 to $2001 (A9 06 8D 01 20) after SF2_WORLD_SELECT init
        ws_off = json.loads(SYM_PATH.read_text(encoding="utf-8"))["SF2_WORLD_SELECT"] - 0xC000
        cs_slice = b15[ws_off + 0x100 : 0x3900]
        self.assertNotIn(bytes([0xA9, 0x06, 0x8D, 0x01, 0x20]), cs_slice)

        # 2. Mega Man portrait: no white (1) pixels on rows 28..30, symmetric eye catchlights
        b11 = prg[11 * 16384 : 12 * 16384]
        mm_chr = b11[0x2AAF : 0x2BAF]
        mm_grid = [[0] * 32 for _ in range(32)]
        for idx in range(16):
            tr, tc = divmod(idx, 4)
            tb = mm_chr[idx * 16 : (idx + 1) * 16]
            for r in range(8):
                for c in range(8):
                    mm_grid[tr * 8 + r][tc * 8 + c] = ((tb[r] >> (7 - c)) & 1) | (((tb[r + 8] >> (7 - c)) & 1) << 1)
        for r in range(28, 31):
            self.assertNotIn(1, mm_grid[r], f"Leftover white box pixel on Mega Man row {r}")
        self.assertEqual(mm_grid[17][10], 1)
        self.assertEqual(mm_grid[17][19], 1)

        # 3. Dr. Wily: 6 OAM sprites ($30..$35) spanning >=14px of white hair
        oam, offs, cnts = build_vanilla_oam_overlays(prg)
        self.assertEqual(cnts[9], 24)  # 6 sprites * 4 bytes
        wily_ys = [oam[offs[9] + i * 4] for i in range(6)]
        self.assertGreaterEqual(max(wily_ys[:4]) + 8 - min(wily_ys[:4]), 14)
        woam_chr = b11[0x2D0F : 0x2D6F]
        for tid in (0, 1, 4, 5):
            self.assertGreater(sum(woam_chr[tid * 16 : (tid + 1) * 16]), 0)

        # 4. Mega Man 4 SP0 OAM face sprites + 55 total portrait OAM sprites
        self.assertEqual(cnts[0], 16)
        self.assertEqual(len(oam), 55 * 4)

        # 5. Demo fighter sprites & authentic MM2 projectile tiles
        from patch_mm2 import build_demo_fighter_sprites, build_demo_oam_and_floor_tiles
        bg_chrs, ovl_tiles, ovl_lists = build_demo_fighter_sprites(prg)
        self.assertEqual(len(bg_chrs), 10)
        self.assertEqual(len(ovl_tiles), 240)
        self.assertEqual(len(ovl_lists[8]), 4)  # Crash Man 4 SP0 overlays
        self.assertEqual(len(ovl_lists[2]), 4)  # Air Man 1 SP0 + 3 SP1 overlays
        self.assertEqual(len(ovl_lists[3]), 1)  # Wood Man 1 SP0 eye overlay
        proj_tiles, _ = build_demo_oam_and_floor_tiles(prg)
        self.assertEqual(len(proj_tiles), 496)
        b0_chr = prg[0 * 16384 + 0x1000 : 0 * 16384 + 0x2000]
        b5 = prg[5 * 16384 : 6 * 16384]
        self.assertEqual(proj_tiles[0x00 * 16 : 0x01 * 16], b0_chr[0x69 * 16 : 0x6A * 16])  # $40
        self.assertEqual(proj_tiles[0x04 * 16 : 0x05 * 16], b5[0x1900 : 0x1910])              # $44
        self.assertEqual(proj_tiles[0x0C * 16 : 0x0D * 16], b5[0x1C00 : 0x1C10])              # $4C
        self.assertEqual(proj_tiles[0x13 * 16 : 0x14 * 16], b5[0x18C0 : 0x18D0])              # $53
        self.assertEqual(proj_tiles[0x17 * 16 : 0x18 * 16], b5[0x1B00 : 0x1B10])              # $57
        self.assertEqual(proj_tiles[0x1B * 16 : 0x1C * 16], b0_chr[0x83 * 16 : 0x84 * 16])  # $5B

    def test_demo_update_all_10_fighters(self):
        patched = PATCHED_ROM.read_bytes()
        syms = json.loads(SYM_PATH.read_text(encoding="utf-8"))
        prg = patched[16:]
        demo_pc = syms["DEMO_UPDATE"]

        ram = bytearray(2048)
        def r(addr):
            if addr < 0x2000: return ram[addr & 0x7FF]
            if addr >= 0xC000: return prg[15 * 16384 + (addr - 0xC000)]
            if addr >= 0x8000: return prg[7 * 16384 + (addr - 0x8000)]
            return 0
        def w(addr, val):
            if addr < 0x2000: ram[addr & 0x7FF] = val & 0xFF

        def run_demo():
            sp = [0xFD]
            a = x = y = p = 0
            def zn(v):
                nonlocal p
                v &= 0xFF
                p = (p & ~0x82) | (2 if v == 0 else 0) | (0x80 if v & 0x80 else 0)
                return v
            def push(v): ram[0x100 + sp[0]] = v & 0xFF; sp[0] = (sp[0] - 1) & 0xFF
            def pop(): sp[0] = (sp[0] + 1) & 0xFF; return ram[0x100 + sp[0]]
            push(0xFF); push(0xFE)
            pc = demo_pc
            for _ in range(5000):
                if pc == 0xFFFF: return
                op = r(pc); pc += 1
                if op == 0x60: lo = pop(); hi = pop(); pc = ((hi << 8) | lo) + 1
                elif op == 0x4C: lo = r(pc); hi = r(pc+1); pc = (hi<<8)|lo
                elif op == 0x6C:
                    lo = r(pc); hi = r(pc+1); ptr = (hi<<8)|lo
                    pc = r(ptr) | (r(ptr+1)<<8)
                elif op == 0x48: push(a)
                elif op == 0x68: a = zn(pop())
                elif op == 0x18: p &= ~1
                elif op == 0x38: p |= 1
                elif op == 0xA9: a = zn(r(pc)); pc += 1
                elif op == 0xA5: a = zn(r(r(pc))); pc += 1
                elif op == 0xAD: lo=r(pc); hi=r(pc+1); pc+=2; a=zn(r((hi<<8)|lo))
                elif op == 0xBD: lo=r(pc); hi=r(pc+1); pc+=2; a=zn(r(((hi<<8)|lo)+x))
                elif op == 0xB9: lo=r(pc); hi=r(pc+1); pc+=2; a=zn(r(((hi<<8)|lo)+y))
                elif op == 0xA2: x = zn(r(pc)); pc += 1
                elif op == 0xA6: x = zn(r(r(pc))); pc += 1
                elif op == 0xAE: lo=r(pc); hi=r(pc+1); pc+=2; x=zn(r((hi<<8)|lo))
                elif op == 0xA0: y = zn(r(pc)); pc += 1
                elif op == 0x85: w(r(pc), a); pc += 1
                elif op == 0x8D: lo=r(pc); hi=r(pc+1); pc+=2; w((hi<<8)|lo, a)
                elif op == 0x9D: lo=r(pc); hi=r(pc+1); pc+=2; w(((hi<<8)|lo)+x, a)
                elif op == 0x99: lo=r(pc); hi=r(pc+1); pc+=2; w(((hi<<8)|lo)+y, a)
                elif op == 0xAA: x = zn(a)
                elif op == 0xA8: y = zn(a)
                elif op == 0x8A: a = zn(x)
                elif op == 0x98: a = zn(y)
                elif op == 0xE8: x = zn(x + 1)
                elif op == 0xC8: y = zn(y + 1)
                elif op == 0x88: y = zn(y - 1)
                elif op == 0xCA: x = zn(x - 1)
                elif op == 0xEE: lo=r(pc); hi=r(pc+1); pc+=2; addr=(hi<<8)|lo; w(addr, zn(r(addr)+1))
                elif op == 0xCE: lo=r(pc); hi=r(pc+1); pc+=2; addr=(hi<<8)|lo; w(addr, zn(r(addr)-1))
                elif op == 0x29: a = zn(a & r(pc)); pc += 1
                elif op == 0x09: a = zn(a | r(pc)); pc += 1
                elif op == 0x49: a = zn(a ^ r(pc)); pc += 1
                elif op == 0x0A: p=(p&~1)|(1 if a&0x80 else 0); a=zn(a<<1)
                elif op == 0x4A: p=(p&~1)|(a&1); a=zn(a>>1)
                elif op == 0x65: zp=r(pc); pc+=1; res=a+r(zp)+(p&1); p=(p&~1)|(1 if res>255 else 0); a=zn(res)
                elif op == 0x69: v=r(pc); pc+=1; res=a+v+(p&1); p=(p&~1)|(1 if res>255 else 0); a=zn(res)
                elif op == 0x7D: lo=r(pc); hi=r(pc+1); pc+=2; v=r(((hi<<8)|lo)+x); res=a+v+(p&1); p=(p&~1)|(1 if res>255 else 0); a=zn(res)
                elif op == 0xE5: zp=r(pc); pc+=1; res=a-r(zp)-(1-(p&1)); p=(p&~1)|(1 if res>=0 else 0); a=zn(res)
                elif op == 0xE9: v=r(pc); pc+=1; res=a-v-(1-(p&1)); p=(p&~1)|(1 if res>=0 else 0); a=zn(res)
                elif op == 0xFD: lo=r(pc); hi=r(pc+1); pc+=2; v=r(((hi<<8)|lo)+x); res=a-v-(1-(p&1)); p=(p&~1)|(1 if res>=0 else 0); a=zn(res)
                elif op == 0xBD: lo=r(pc); hi=r(pc+1); pc+=2; a=zn(r(((hi<<8)|lo)+x))
                elif op == 0xC5: v=r(r(pc)); pc+=1; p=(p&~1)|(1 if a>=v else 0); zn(a-v)
                elif op == 0x20: lo=r(pc); hi=r(pc+1); ret=pc+1; push((ret>>8)&0xFF); push(ret&0xFF); pc=(hi<<8)|lo
                elif op == 0xC6: addr=r(pc); pc+=1; ram[addr]=(ram[addr]-1)&0xFF; zn(ram[addr])
                elif op == 0xC9: v=r(pc); pc+=1; p=(p&~1)|(1 if a>=v else 0); zn(a-v)
                elif op == 0xE0: v=r(pc); pc+=1; p=(p&~1)|(1 if x>=v else 0); zn(x-v)
                elif op == 0xC0: v=r(pc); pc+=1; p=(p&~1)|(1 if y>=v else 0); zn(y-v)
                elif op in (0xF0, 0xD0, 0x90, 0xB0, 0x10):
                    off = r(pc); pc += 1
                    if off >= 128: off -= 256
                    if {0xF0: p&2, 0xD0: not(p&2), 0x90: not(p&1), 0xB0: p&1, 0x10: not(p&0x80)}[op]: pc += off
                else:
                    raise NotImplementedError(f"Opcode 0x{op:02X} at 0x{pc-1:04X}")
            raise RuntimeError("Timeout")

        for fighter in range(10):
            ram[:] = bytearray(2048)
            ram[0x06E0] = fighter
            ram[0x06E7] = 1  # ready
            ram[0x06E2] = 0  # idle
            ram[0x06E1] = 2  # fire in 2 frames
            saw_attack = False
            returned_idle = False
            for _ in range(150):
                run_demo()
                self.assertEqual(ram[0x0300], 0, "DEMO_UPDATE clobbered $0300")
                if ram[0x06E2] == 1:
                    saw_attack = True
                    for slot in range(56, 64):
                        sy = ram[0x0200 + slot * 4]
                        sx = ram[0x0200 + slot * 4 + 3]
                        if sy != 0xF8:
                            self.assertTrue(160 <= sy <= 196, f"Fighter {fighter} slot {slot} Y={sy}")
                            self.assertTrue(12 <= sx <= 236, f"Fighter {fighter} slot {slot} X={sx}")
                elif saw_attack and ram[0x06E2] == 0:
                    returned_idle = True
            self.assertTrue(saw_attack, f"Fighter {fighter} never fired")
            self.assertTrue(returned_idle, f"Fighter {fighter} never returned to idle")


if __name__ == "__main__":
    unittest.main()
