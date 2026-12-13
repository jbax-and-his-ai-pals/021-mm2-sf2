"""
Minimal, exact two-pass 6502 Assembler for building NES ROMs.
Supports all official 6502 opcodes and addressing modes, labels,
byte/word directives, ASCII strings, and expressions (+, -, <, >).
"""

from __future__ import annotations
import re


# Opcode table: mnemonic -> {mode: (opcode, size)}
OPCODES: dict[str, dict[str, tuple[int, int]]] = {
    "ADC": {"imm": (0x69, 2), "zp": (0x65, 2), "zpx": (0x75, 2), "abs": (0x6D, 3), "absx": (0x7D, 3), "absy": (0x79, 3), "indx": (0x61, 2), "indy": (0x71, 2)},
    "AND": {"imm": (0x29, 2), "zp": (0x25, 2), "zpx": (0x35, 2), "abs": (0x2D, 3), "absx": (0x3D, 3), "absy": (0x39, 3), "indx": (0x21, 2), "indy": (0x31, 2)},
    "ASL": {"acc": (0x0A, 1), "imp": (0x0A, 1), "zp": (0x06, 2), "zpx": (0x16, 2), "abs": (0x0E, 3), "absx": (0x1E, 3)},
    "BCC": {"rel": (0x90, 2)},
    "BCS": {"rel": (0xB0, 2)},
    "BEQ": {"rel": (0xF0, 2)},
    "BIT": {"zp": (0x24, 2), "abs": (0x2C, 3)},
    "BMI": {"rel": (0x30, 2)},
    "BNE": {"rel": (0xD0, 2)},
    "BPL": {"rel": (0x10, 2)},
    "BRK": {"imp": (0x00, 1)},
    "BVC": {"rel": (0x50, 2)},
    "BVS": {"rel": (0x70, 2)},
    "CLC": {"imp": (0x18, 1)},
    "CLD": {"imp": (0xD8, 1)},
    "CLI": {"imp": (0x58, 1)},
    "CLV": {"imp": (0xB8, 1)},
    "CMP": {"imm": (0xC9, 2), "zp": (0xC5, 2), "zpx": (0xD5, 2), "abs": (0xCD, 3), "absx": (0xDD, 3), "absy": (0xD9, 3), "indx": (0xC1, 2), "indy": (0xD1, 2)},
    "CPX": {"imm": (0xE0, 2), "zp": (0xE4, 2), "abs": (0xEC, 3)},
    "CPY": {"imm": (0xC0, 2), "zp": (0xC4, 2), "abs": (0xCC, 3)},
    "DEC": {"zp": (0xC6, 2), "zpx": (0xD6, 2), "abs": (0xCE, 3), "absx": (0xDE, 3)},
    "DEX": {"imp": (0xCA, 1)},
    "DEY": {"imp": (0x88, 1)},
    "EOR": {"imm": (0x49, 2), "zp": (0x45, 2), "zpx": (0x55, 2), "abs": (0x4D, 3), "absx": (0x5D, 3), "absy": (0x59, 3), "indx": (0x41, 2), "indy": (0x51, 2)},
    "INC": {"zp": (0xE6, 2), "zpx": (0xF6, 2), "abs": (0xEE, 3), "absx": (0xFE, 3)},
    "INX": {"imp": (0xE8, 1)},
    "INY": {"imp": (0xC8, 1)},
    "JMP": {"abs": (0x4C, 3), "ind": (0x6C, 3)},
    "JSR": {"abs": (0x20, 3)},
    "LDA": {"imm": (0xA9, 2), "zp": (0xA5, 2), "zpx": (0xB5, 2), "abs": (0xAD, 3), "absx": (0xBD, 3), "absy": (0xB9, 3), "indx": (0xA1, 2), "indy": (0xB1, 2)},
    "LDX": {"imm": (0xA2, 2), "zp": (0xA6, 2), "zpy": (0xB6, 2), "abs": (0xAE, 3), "absy": (0xBE, 3)},
    "LDY": {"imm": (0xA0, 2), "zp": (0xA4, 2), "zpx": (0xB4, 2), "abs": (0xAC, 3), "absx": (0xBC, 3)},
    "LSR": {"acc": (0x4A, 1), "imp": (0x4A, 1), "zp": (0x46, 2), "zpx": (0x56, 2), "abs": (0x4E, 3), "absx": (0x5E, 3)},
    "NOP": {"imp": (0xEA, 1)},
    "ORA": {"imm": (0x09, 2), "zp": (0x05, 2), "zpx": (0x15, 2), "abs": (0x0D, 3), "absx": (0x1D, 3), "absy": (0x19, 3), "indx": (0x01, 2), "indy": (0x11, 2)},
    "PHA": {"imp": (0x48, 1)},
    "PHP": {"imp": (0x08, 1)},
    "PLA": {"imp": (0x68, 1)},
    "PLP": {"imp": (0x28, 1)},
    "ROL": {"acc": (0x2A, 1), "imp": (0x2A, 1), "zp": (0x26, 2), "zpx": (0x36, 2), "abs": (0x2E, 3), "absx": (0x3E, 3)},
    "ROR": {"acc": (0x6A, 1), "imp": (0x6A, 1), "zp": (0x66, 2), "zpx": (0x76, 2), "abs": (0x6E, 3), "absx": (0x7E, 3)},
    "RTI": {"imp": (0x40, 1)},
    "RTS": {"imp": (0x60, 1)},
    "SBC": {"imm": (0xE9, 2), "zp": (0xE5, 2), "zpx": (0xF5, 2), "abs": (0xED, 3), "absx": (0xFD, 3), "absy": (0xF9, 3), "indx": (0xE1, 2), "indy": (0xF1, 2)},
    "SEC": {"imp": (0x38, 1)},
    "SED": {"imp": (0xF8, 1)},
    "SEI": {"imp": (0x78, 1)},
    "STA": {"zp": (0x85, 2), "zpx": (0x95, 2), "abs": (0x8D, 3), "absx": (0x9D, 3), "absy": (0x99, 3), "indx": (0x81, 2), "indy": (0x91, 2)},
    "STX": {"zp": (0x86, 2), "zpy": (0x96, 2), "abs": (0x8E, 3)},
    "STY": {"zp": (0x84, 2), "zpx": (0x94, 2), "abs": (0x8C, 3)},
    "TAX": {"imp": (0xAA, 1)},
    "TAY": {"imp": (0xA8, 1)},
    "TSX": {"imp": (0xBA, 1)},
    "TXA": {"imp": (0x8A, 1)},
    "TXS": {"imp": (0x9A, 1)},
    "TYA": {"imp": (0x98, 1)},
}


class Assembler:
    def __init__(self, org: int = 0x8000):
        self.org = org
        self.pc = org
        self.labels: dict[str, int] = {}
        self.ops: list[tuple] = []

    def label(self, name: str):
        self.labels[name] = self.pc

    def org_set(self, addr: int):
        self.pc = addr

    def _eval(self, expr: str | int, pass_num: int) -> int:
        if isinstance(expr, int):
            return expr
        s = expr.strip()
        if s.startswith("<"):
            return self._eval(s[1:], pass_num) & 0xFF
        if s.startswith(">"):
            return (self._eval(s[1:], pass_num) >> 8) & 0xFF
        # Replace $hex
        s = re.sub(r"\$([0-9A-Fa-f]+)", r"0x\1", s)
        # Replace %bin
        s = re.sub(r"%([01]+)", r"0b\1", s)
        # Replace labels
        tokens = re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", s)
        env = {}
        for tok in tokens:
            if tok.startswith("0x") or tok.startswith("0b"):
                continue
            if tok in self.labels:
                env[tok] = self.labels[tok]
            elif pass_num == 1:
                env[tok] = 0x8000  # placeholder during pass 1
            else:
                raise KeyError(f"Undefined label: {tok}")
        return int(eval(s, {"__builtins__": {}}, env))

    def emit(self, line: str):
        """Parse and queue one assembly instruction or directive."""
        line = line.split(";")[0].strip()
        if not line:
            return
        if line.endswith(":"):
            self.label(line[:-1].strip())
            return
        if ":" in line and not line.strip().startswith("."):
            lbl, rest = line.split(":", 1)
            self.label(lbl.strip())
            line = rest.strip()
            if not line:
                return

        parts = line.split(None, 1)
        mnem = parts[0].upper()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if mnem == ".ORG":
            addr = int(arg.replace("$", "0x"), 16) if "$" in arg else int(arg, 0)
            self.ops.append(("ORG", addr))
            self.pc = addr
            return
        if mnem == ".BYTE":
            items = [x.strip() for x in arg.split(",")]
            self.ops.append(("BYTE", items))
            self.pc += len(items)
            return
        if mnem == ".WORD":
            items = [x.strip() for x in arg.split(",")]
            self.ops.append(("WORD", items))
            self.pc += len(items) * 2
            return
        if mnem == ".ASCII":
            txt = arg.strip()
            if (txt.startswith('"') and txt.endswith('"')) or (txt.startswith("'") and txt.endswith("'")):
                txt = txt[1:-1]
            data = txt.encode("ascii")
            self.ops.append(("RAW", data))
            self.pc += len(data)
            return

        if mnem not in OPCODES:
            raise ValueError(f"Unknown mnemonic: {mnem} in '{line}'")

        modes = OPCODES[mnem]
        mode, expr = self._detect_mode(mnem, arg, modes)
        _, size = modes[mode]
        self.ops.append(("INS", mnem, mode, expr, self.pc))
        self.pc += size

    def _detect_mode(self, mnem: str, arg: str, modes: dict) -> tuple[str, str]:
        if not arg:
            return ("imp" if "imp" in modes else "acc"), ""
        if arg.upper() == "A" and "acc" in modes:
            return "acc", ""
        if arg.startswith("#"):
            return "imm", arg[1:].strip()
        if "rel" in modes:
            return "rel", arg
        m = re.match(r"^\((.+),\s*[Xx]\)$", arg)
        if m:
            return "indx", m.group(1).strip()
        m = re.match(r"^\((.+)\),\s*[Yy]$", arg)
        if m:
            return "indy", m.group(1).strip()
        m = re.match(r"^\((.+)\)$", arg)
        if m and "ind" in modes:
            return "ind", m.group(1).strip()
        m = re.match(r"^(.+),\s*[Xx]$", arg)
        if m:
            inner = m.group(1).strip()
            if "zpx" in modes and self._is_zp_expr(inner):
                return "zpx", inner
            return "absx", inner
        m = re.match(r"^(.+),\s*[Yy]$", arg)
        if m:
            inner = m.group(1).strip()
            if "zpy" in modes and self._is_zp_expr(inner):
                return "zpy", inner
            return "absy", inner
        if "zp" in modes and self._is_zp_expr(arg):
            return "zp", arg
        return "abs", arg

    def _is_zp_expr(self, expr: str) -> bool:
        s = expr.strip()
        if s.startswith("<"):
            return True
        if s.startswith("$") and len(s) <= 3 and all(c in "0123456789abcdefABCDEF" for c in s[1:]):
            return True
        if s.startswith("0x") and len(s) <= 4:
            return True
        if s.isdigit() and int(s) < 256:
            return True
        if s in self.labels and self.labels[s] < 256:
            return True
        return False

    def assemble(self, prg_size: int = 32768, base_addr: int = 0x8000) -> bytearray:
        buf = bytearray([0xFF] * prg_size)
        for op in self.ops:
            kind = op[0]
            if kind == "ORG":
                self.pc = op[1]
            elif kind == "BYTE":
                for item in op[1]:
                    val = self._eval(item, 2) & 0xFF
                    buf[self.pc - base_addr] = val
                    self.pc += 1
            elif kind == "WORD":
                for item in op[1]:
                    val = self._eval(item, 2) & 0xFFFF
                    buf[self.pc - base_addr] = val & 0xFF
                    buf[self.pc - base_addr + 1] = (val >> 8) & 0xFF
                    self.pc += 2
            elif kind == "RAW":
                data = op[1]
                buf[self.pc - base_addr : self.pc - base_addr + len(data)] = data
                self.pc += len(data)
            elif kind == "INS":
                _, mnem, mode, expr, pc = op
                opcode, size = OPCODES[mnem][mode]
                idx = pc - base_addr
                buf[idx] = opcode
                if size == 2:
                    if mode == "rel":
                        target = self._eval(expr, 2)
                        delta = target - (pc + 2)
                        if not (-128 <= delta <= 127):
                            raise ValueError(f"Branch out of range at 0x{pc:04X}: {expr} ({delta})")
                        buf[idx + 1] = delta & 0xFF
                    else:
                        buf[idx + 1] = self._eval(expr, 2) & 0xFF
                elif size == 3:
                    val = self._eval(expr, 2) & 0xFFFF
                    buf[idx + 1] = val & 0xFF
                    buf[idx + 2] = (val >> 8) & 0xFF
                self.pc = pc + size
        return buf
