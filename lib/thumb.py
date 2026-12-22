"""thumb.py - a small, strict THUMB-1 (ARMv4T) assembler for big-endian cave code.

Written for these mods; it has no dependency on any other project. It covers exactly the
instruction subset the patches here need, and it refuses anything that does not fit its field
instead of letting an overflow spill silently into the neighbouring bits.

Usage:
    a = Asm(0xF1000)
    a.push([4], lr=True)
    a.ldr_pc(0, "L_lit")
    a.bl("L_factory")           # labels may point outside the cave: a.labels["L_factory"] = 0x1234
    a.pop([4], pc=True)
    a.align4()
    a.label("L_lit"); a.word(0x40001234)
    code = a.assemble()

Output is big-endian (the MAC7116 runs BE). `align4` pads with 0x00.
"""
import struct

EQ, NE, HS, LO, MI, PL, VS, VC, HI, LS, GE, LT, GT, LE = range(14)


class AsmError(ValueError):
    pass


def _int(name, v):
    if isinstance(v, bool) or not isinstance(v, int):
        raise AsmError(f"{name}={v!r} is not an integer")
    return v


def _field(mnem, name, v, bits):
    _int(f"{mnem}: {name}", v)
    if not 0 <= v < (1 << bits):
        raise AsmError(f"{mnem}: {name}={v} does not fit in {bits} bits")
    return v


def _scaled(mnem, off, step, maximum):
    _int(f"{mnem}: offset", off)
    if off % step:
        raise AsmError(f"{mnem}: offset {off} is not a multiple of {step}")
    if not 0 <= off <= maximum:
        raise AsmError(f"{mnem}: offset {off} outside 0..{maximum}")
    return off // step


def _low(mnem, r):
    return _field(mnem, "register", r, 3)


def _reglist(mnem, regs, extra):
    mask = 0
    for r in regs:
        _low(mnem, r)
        if mask & (1 << r):
            raise AsmError(f"{mnem}: r{r} listed twice")
        mask |= 1 << r
    if not mask and not extra:
        raise AsmError(f"{mnem}: empty register list")
    return mask


class Asm:
    def __init__(self, base):
        _int("base", base)
        if base < 0 or base % 2:
            raise AsmError(f"base {base:#x} must be non-negative and even")
        self.base = base
        self.items = []
        self.labels = {}        # public: callers may add external targets before assemble()
        self._own = set()

    # -- raw data -------------------------------------------------------------------------
    def label(self, name):
        self.items.append(("label", name))

    def _i(self, half):
        _field("_i", "halfword", half, 16)
        self.items.append(("i", half))

    def align4(self):
        self.items.append(("align", 4))

    def word(self, v):
        _field("word", "value", v, 32)
        self.items.append(("word", v))

    def blob(self, b):
        if not isinstance(b, (bytes, bytearray)):
            raise AsmError("blob: expected bytes")
        self.items.append(("blob", bytes(b)))

    # -- stack ----------------------------------------------------------------------------
    def push(self, regs, lr=False):
        self._i(0xB400 | (0x100 if lr else 0) | _reglist("push", regs, lr))

    def pop(self, regs, pc=False):
        self._i(0xBC00 | (0x100 if pc else 0) | _reglist("pop", regs, pc))

    def sub_sp(self, imm):
        self._i(0xB080 | _scaled("sub sp", imm, 4, 508))

    def add_sp(self, imm):
        self._i(0xB000 | _scaled("add sp", imm, 4, 508))

    def add_rd_sp(self, rd, imm=0):
        self._i(0xA800 | (_low("add rd,sp", rd) << 8) | _scaled("add rd,sp", imm, 4, 1020))

    # -- loads / stores -------------------------------------------------------------------
    def ldr_pc(self, rt, lbl):
        _low("ldr pc", rt)
        self.items.append(("ldrpc", rt, lbl))

    def _mem(self, base, mnem, rt, rn, off, step, maximum):
        self._i(base | (_scaled(mnem, off, step, maximum) << 6) | (_low(mnem, rn) << 3)
                | _low(mnem, rt))

    def ldrb(self, rt, rn, off=0):
        self._mem(0x7800, "ldrb", rt, rn, off, 1, 31)

    def strb(self, rt, rn, off=0):
        self._mem(0x7000, "strb", rt, rn, off, 1, 31)

    def ldrh(self, rt, rn, off=0):
        self._mem(0x8800, "ldrh", rt, rn, off, 2, 62)

    def strh(self, rt, rn, off=0):
        self._mem(0x8000, "strh", rt, rn, off, 2, 62)

    def ldr(self, rt, rn, off=0):
        self._mem(0x6800, "ldr", rt, rn, off, 4, 124)

    def str(self, rt, rn, off=0):
        self._mem(0x6000, "str", rt, rn, off, 4, 124)

    def _rrr(self, base, mnem, rd, rn, rm):
        self._i(base | (_low(mnem, rm) << 6) | (_low(mnem, rn) << 3) | _low(mnem, rd))

    def ldrb_r(self, rt, rn, rm):
        self._rrr(0x5C00, "ldrb", rt, rn, rm)

    def strb_r(self, rt, rn, rm):
        self._rrr(0x5400, "strb", rt, rn, rm)

    # -- arithmetic -----------------------------------------------------------------------
    def _imm8(self, base, mnem, rd, imm):
        self._i(base | (_low(mnem, rd) << 8) | _field(mnem, "imm8", imm, 8))

    def movs_i(self, rd, imm):
        self._imm8(0x2000, "movs", rd, imm)

    def cmp_i(self, rn, imm):
        self._imm8(0x2800, "cmp", rn, imm)

    def adds_i(self, rd, imm):
        self._imm8(0x3000, "adds", rd, imm)

    def subs_i(self, rd, imm):
        self._imm8(0x3800, "subs", rd, imm)

    def mov_rr(self, rd, rn):                   # adds rd, rn, #0 (low registers, sets flags)
        self._i(0x1C00 | (_low("mov", rn) << 3) | _low("mov", rd))

    def adds_rrr(self, rd, rn, rm):
        self._rrr(0x1800, "adds", rd, rn, rm)

    def subs_rrr(self, rd, rn, rm):
        self._rrr(0x1A00, "subs", rd, rn, rm)

    def _alu(self, base, mnem, rd, rm):
        self._i(base | (_low(mnem, rm) << 3) | _low(mnem, rd))

    def ands(self, rd, rm):
        self._alu(0x4000, "ands", rd, rm)

    def orrs(self, rd, rm):
        self._alu(0x4300, "orrs", rd, rm)

    def bics(self, rd, rm):
        self._alu(0x4380, "bics", rd, rm)

    def muls(self, rd, rm):
        self._alu(0x4340, "muls", rd, rm)

    def cmp_rr(self, rn, rm):
        self._alu(0x4280, "cmp", rn, rm)

    def lsls(self, rd, rm, imm):
        self._i(0x0000 | (_field("lsls", "imm5", imm, 5) << 6) | (_low("lsls", rm) << 3)
                | _low("lsls", rd))

    def lsrs(self, rd, rm, imm):
        if _int("lsrs: imm", imm) == 0:
            raise AsmError("lsrs #0 encodes a shift by 32; not accepted")
        self._i(0x0800 | (_field("lsrs", "imm5", imm, 5) << 6) | (_low("lsrs", rm) << 3)
                | _low("lsrs", rd))

    def mov_high(self, rd, rm):
        _field("mov", "rd", rd, 4)
        _field("mov", "rm", rm, 4)
        if rd < 8 and rm < 8:
            raise AsmError("mov_high with two low registers is UNPREDICTABLE on ARMv4T")
        self._i(0x4600 | ((rd >> 3) << 7) | (rm << 3) | (rd & 7))

    def bx(self, rm):
        self._i(0x4700 | (_field("bx", "rm", rm, 4) << 3))

    # -- branches -------------------------------------------------------------------------
    def b(self, lbl):
        self.items.append(("b", lbl))

    def bcc(self, cond, lbl):
        _field("bcc", "cond", cond, 4)
        if cond > LE:
            raise AsmError("bcc: condition 14/15 is not a branch")
        self.items.append(("bcc", cond, lbl))

    def bl(self, lbl):
        self.items.append(("bl", lbl))

    # -- assembly -------------------------------------------------------------------------
    def _addr(self, lbl):
        if isinstance(lbl, int):
            return lbl
        if lbl not in self.labels:
            raise AsmError(f"unknown label {lbl!r}")
        return self.labels[lbl]

    def _layout(self):
        for n in self._own:
            self.labels.pop(n, None)
        own, pc = set(), self.base
        for it in self.items:
            k = it[0]
            if k == "label":
                if it[1] in self.labels:
                    raise AsmError(f"label {it[1]!r} defined twice")
                self.labels[it[1]] = pc
                own.add(it[1])
            elif k in ("i", "ldrpc", "b", "bcc"):
                pc += 2
            elif k in ("bl", "word"):
                pc += 4
            elif k == "blob":
                pc += len(it[1])
            elif k == "align":
                pc = (pc + 3) & ~3
        self._own = own
        return pc

    def size(self):
        return self._layout() - self.base

    def assemble(self):
        self._layout()
        out, pc = bytearray(), self.base
        for it in self.items:
            k = it[0]
            if k == "label":
                continue
            if k in ("i", "ldrpc", "b", "bcc", "bl") and pc % 2:
                raise AsmError(f"instruction at odd address {pc:#x}")
            if k == "i":
                out += struct.pack(">H", it[1])
                pc += 2
            elif k == "ldrpc":
                imm = self._addr(it[2]) - ((pc + 4) & ~3)
                if imm % 4 or not 0 <= imm <= 1020:
                    raise AsmError(f"literal {it[2]!r} out of ldr pc range ({imm})")
                out += struct.pack(">H", 0x4800 | (it[1] << 8) | (imm >> 2))
                pc += 2
            elif k in ("b", "bcc"):
                off = self._addr(it[-1]) - (pc + 4)
                if off % 2:
                    raise AsmError(f"branch to odd address {it[-1]!r}")
                off >>= 1
                if k == "b":
                    if not -1024 <= off < 1024:
                        raise AsmError(f"b {it[-1]!r} out of range")
                    out += struct.pack(">H", 0xE000 | (off & 0x7FF))
                else:
                    if not -128 <= off < 128:
                        raise AsmError(f"b<cond> {it[-1]!r} out of range")
                    out += struct.pack(">H", 0xD000 | (it[1] << 8) | (off & 0xFF))
                pc += 2
            elif k == "bl":
                off = self._addr(it[1]) - (pc + 4)
                if off % 2 or not -(1 << 22) <= off < (1 << 22):
                    raise AsmError(f"bl {it[1]!r} out of range")
                v = (off >> 1) & 0x3FFFFF
                out += struct.pack(">HH", 0xF000 | (v >> 11), 0xF800 | (v & 0x7FF))
                pc += 4
            elif k == "word":
                out += struct.pack(">I", it[1])
                pc += 4
            elif k == "blob":
                out += it[1]
                pc += len(it[1])
            elif k == "align":
                while pc % 4:
                    out.append(0)
                    pc += 1
        return bytes(out)


def bl_bytes(at, target):
    """The 4 bytes of `bl target` placed at address `at`."""
    a = Asm(at)
    a.bl(target)
    return a.assemble()
