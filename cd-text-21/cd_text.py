#!/usr/bin/env python3
"""cd_text.py - longer CD / MP3 track text on the cluster's CD screen (title, artist, album,
file name, folder): up to 21 characters instead of 14.

Where the stock 14 comes from (15.07):

  1. The head unit's `0x4C1` text message `[field][text]\\0` goes through the media dispatcher
     (field table 0x8F620) to one handler per field (0x0C title, 0x08 album, 0x27 file name,
     0x28 artist, 0x0B folder). Each copies at most 15 characters into a fixed 16-byte slot of
     the CD structure (0x40009E68 + 0x2A / 0x3A / 0x4A / 0x5A / 0x6A, packed back to back).
  2. 0x640D8 picks the two screen lines (title + artist, album when there is no artist; file name
     + folder for discs without tags), cleans them (0x3A098) and fits them into a pixel budget
     (0x6407E) in two more 16-byte buffers; 0x64512 copies those to the screen model
     0x400019B0 / 0x400019C0 (16 bytes each, packed between other fields).
  3. The screen itself is described in the GRAPHICS image: the text tokens of the two lines are
     `06 0E F2 00 00 01 00 00 <ptr>` (string, at most 0x0E = 14 characters, from 0x400019B0 /
     0x400019C0). The formatter's string routine (0x3AB02: address from +8, length from +1)
     copies exactly that many characters (0x3AAD8) - this is what cuts "Example song title" to "Example song t".
     The same screen has text tokens of 24 and 30 characters elsewhere, so the box is not the limit.

The patch keeps every stock buffer and stock path as it is and adds longer copies next to them:

  HANDLERS  the five field entries of the table 0x8F620 point to one cave: call the factory
            handler (stock slot filled as before), then copy up to MAXC characters into our own
            slot.
  LINES     the renderer's `bl 0x64512` (0x15682) goes to a cave that calls the factory routine
            first, then builds the two lines again from our slots with the factory cleaner and
            the factory pixel fitter into two buffers of our own. A slot of ours is used only
            if the stock slot holds exactly 15 characters and they are the first 15 of ours -
            when the stock code clears or rewrites its slot, ours falls out by itself.
  FORMAT    the formatter's call of its string-token routine (`bl 0x3AB02` at 0x3AE92) goes to a
            cave: for a one-element string token of length 14 that points to 0x400019B0 /
            0x400019C0 it jumps straight into the factory copy (0x3AAD8) with our line and
            length MAXC, but only if the stock line is a non-empty prefix of ours
            (so the other path that fills the same screen model, 0x6453C, is never shadowed by
            a stale line). Every other token is untouched, the 8-character mini token on 0x400019B0
            included.

  TITLE     (on by default, --no-file-title = off) the tag branch of the factory line builder
            0x640D8 (`str r0,[sp,#4]; cmp r4,#0` at 0x6411A) calls a cave: when the title is
            empty it takes the file-name slot (+0x4A) for the first line instead. An MP3 with an
            artist tag but no title tag makes the radio send `0C ""` and the file name in `0x27`;
            the factory then draws an empty first line under the artist, while the radio's own
            screen shows the file name. Now the cluster shows it too. LINES applies the same
            rule to our lines, so FORMAT keeps matching the stock line.

Memory: the 160 bytes 0x4000B038..0x4000B0D7, taken from the bottom of the stack guard band by
moving its lower bound (three literal words: .bss memset end 0x54E0, guard painter start 0x54E4,
guard checker bound 0x152FC). Startup then zeroes our area with .bss on every reset, and the checker still covers
0x4000B0D8..0x4000B7EF (1816 B) below the stack.

The pixel fitter's budget (162 px, 98 px in the narrow layout) still applies, so a line of wide
letters stops earlier than MAXC.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
from thumb import Asm, EQ, NE, LO, bl_bytes  # noqa: E402

BASE = 0x5000
MAXC_DEFAULT = 21
STOCK_MAXC = 15                 # the handlers' limit (`cmp r0,#0xf`)
TOKEN_LEN = 14                  # the graphics token's limit
FIELDS = (0x0C, 0x08, 0x27, 0x28, 0x0B)   # slot order: +0x2A, +0x3A, +0x4A, +0x5A, +0x6A

VERSIONS = {
    "15.07": dict(
        part="CS7T-14C026-CG",
        cd=0x40009E68,                     # CD structure; slots at +0x2A + 16*i, mode at +0x17
        ftab=0x8F620,                      # [00 field 00 00][handler] x 7, then zero
        handlers={0x0B: 0x63EF5, 0x0C: 0x63F21, 0x28: 0x63E6F, 0x08: 0x63E9D, 0x27: 0x63EC9},
        lines_call=0x15682, lines_fn=0x64512, title_at=0x6411A,
        fmt_at=0x3AE92, fmt_str=0x3AB02, fmt_copy=0x3AAD8,
        clean=0x3A098, fit=0x6407E, strlen=0x75550,
        ui1=0x400019B0, ui2=0x400019C0,
        zone_lits=(0x54E0, 0x54E4, 0x152FC), zone_old=0x4000B038, guard_top=0x4000B7F0,
        cave=0x0F5400, cave_fill=0xEF,
        clear1=0x6400C, clear2=0x64034, cd_lit=0x640CC, builder=0x640D8, fit_call=0x6414C,
    ),
    # 14.12 (factory CD, and modified images that leave this code alone). Every
    # address found by a masked signature of the 15.07 body, one hit each: the CD module and the
    # line builder +0x2D8, the formatter +0x288, strlen -0x5D8; the renderer call site and the
    # field table entries' layout are the same. The screen model lines sit 8 B lower and the CD
    # structure 0x20 B lower; the band starts at 0x4000B008, our slots keep 0x4000B038 (one
    # memory map for both versions).
    "14.12": dict(
        part="CS7T-14C026-CD",
        cd=0x40009E48,
        ftab=0x8EF78,
        handlers={0x0B: 0x641CD, 0x0C: 0x641F9, 0x28: 0x64147, 0x08: 0x64175, 0x27: 0x641A1},
        lines_call=0x15682, lines_fn=0x647EA, title_at=0x643F2,
        fmt_at=0x3B11A, fmt_str=0x3AD8A, fmt_copy=0x3AD60,
        clean=0x3A320, fit=0x64356, strlen=0x74F78,
        ui1=0x400019A8, ui2=0x400019B8,
        zone_lits=(0x54E0, 0x54E4, 0x152FC), zone_old=0x4000B008, guard_top=0x4000B7F0,
        zone=0x4000B038,
        cave=0x0F5400, cave_fill=0xEF,
        clear1=0x642E4, clear2=0x6430C, cd_lit=0x643A4, builder=0x643B0, fit_call=0x64424,
    ),
}
SLOT = 22                       # bytes per slot of ours (MAXC <= 21 + NUL)
ZONE_SIZE = 0xA0
OFF_NEW1 = 5 * SLOT             # 0x6E
OFF_NEW2 = OFF_NEW1 + SLOT      # 0x84 .. 0x9A
CAVE_MAX = 0x200


class Refused(Exception):
    pass


def u32(d, at):
    return struct.unpack(">I", d[at - BASE:at - BASE + 4])[0]


def expect(d, at, want, what):
    got = bytes(d[at - BASE:at - BASE + len(want)])
    if got != want:
        raise Refused(f"{what} @0x{at:06X}: expected {want.hex()}, found {got.hex()}")


def cave(at, V, zone, maxc, ftab=0, file_title=True):
    a = Asm(at)
    for name, addr in (("STRLEN", V["strlen"]), ("CLEAN", V["clean"]), ("FIT", V["fit"]),
                       ("LINES", V["lines_fn"])):
        a.labels[name] = addr

    # ---- HANDLERS: r0 = dispatcher mode, r1 = message [field][text]\0 -------------------
    a.label("H")
    a.push([4, 5, 6], lr=True)
    a.mov_rr(4, 1)
    a.ldrb(2, 1, 0)
    a.ldr_pc(3, "L_FTAB")
    a.movs_i(5, 0)
    a.label("H_FIND")
    a.ldrb_r(6, 3, 5)
    a.cmp_rr(6, 2)
    a.bcc(EQ, "H_CALL")
    a.adds_i(5, 1)
    a.cmp_i(5, len(FIELDS))
    a.bcc(LO, "H_FIND")
    a.b("H_OUT")                          # not one of ours (cannot happen: only ours point here)
    a.label("H_CALL")
    a.lsls(6, 5, 2)
    a.adds_i(3, 8)                        # handler words follow the 5 field bytes (+3 pad)
    a.adds_rrr(3, 3, 6)
    a.ldr(6, 3, 0)
    a.mov_rr(1, 4)
    a.bl("CALL_R6")                       # factory handler: stock slot as before
    a.ldr_pc(0, "L_EXT")
    a.movs_i(6, SLOT)
    a.muls(6, 5)
    a.adds_rrr(0, 0, 6)                   # our slot i
    a.movs_i(2, 0)
    a.label("H_COPY")
    a.adds_rrr(3, 4, 2)
    a.ldrb(3, 3, 1)
    a.cmp_i(3, 0)
    a.bcc(EQ, "H_END")
    a.strb_r(3, 0, 2)
    a.adds_i(2, 1)
    a.cmp_i(2, maxc)
    a.bcc(LO, "H_COPY")
    a.label("H_END")
    a.movs_i(3, 0)
    a.strb_r(3, 0, 2)
    a.label("H_OUT")
    a.pop([4, 5, 6])
    a.pop([3])
    a.bx(3)
    a.label("CALL_R6")
    a.bx(6)

    # ---- PICK: r0 = slot index -> r0 = text to use (ours or the stock slot) -------------
    a.label("PICK")
    a.push([4, 5, 6], lr=True)
    a.ldr_pc(4, "L_STOCK0")
    a.lsls(1, 0, 4)
    a.adds_rrr(4, 4, 1)                   # r4 = stock slot
    a.ldr_pc(5, "L_EXT")
    a.movs_i(1, SLOT)
    a.muls(1, 0)
    a.adds_rrr(5, 5, 1)                   # r5 = our slot
    a.mov_rr(0, 4)
    a.bl("STRLEN")
    a.cmp_i(0, STOCK_MAXC)
    a.bcc(NE, "P_STOCK")                  # shorter: nothing was cut, the stock text is complete
    a.mov_rr(0, 5)
    a.bl("CLEAN")                         # the factory cleaner, as the stock path did on its slot
    a.movs_i(1, 0)
    a.label("P_CMP")
    a.ldrb_r(2, 4, 1)
    a.ldrb_r(3, 5, 1)
    a.cmp_rr(2, 3)
    a.bcc(NE, "P_STOCK")
    a.adds_i(1, 1)
    a.cmp_i(1, STOCK_MAXC)
    a.bcc(LO, "P_CMP")
    a.mov_rr(0, 5)
    a.b("P_OUT")
    a.label("P_STOCK")
    a.mov_rr(0, 4)
    a.label("P_OUT")
    a.pop([4, 5, 6])
    a.pop([3])
    a.bx(3)

    # ---- LINE: r0 = slot index, r1 = destination -----------------------------------------
    a.label("LINE")
    a.push([4, 5, 6], lr=True)
    a.mov_rr(6, 1)
    a.bl("PICK")
    a.mov_rr(4, 0)
    a.bl("STRLEN")
    a.mov_rr(2, 0)
    a.cmp_i(2, maxc)
    a.bcc(LO, "L_FITOK")
    a.movs_i(2, maxc)
    a.label("L_FITOK")
    a.mov_rr(1, 6)
    a.mov_rr(0, 4)
    a.bl("FIT")                           # factory pixel fitter -> destination
    a.pop([4, 5, 6])
    a.pop([3])
    a.bx(3)

    # ---- LINES: replaces `bl 0x64512` in the CD renderer (r0, r1, r2 = its arguments) -------
    a.label("LN")
    a.push([4, 5, 6, 7], lr=True)
    a.bl("LINES")                         # the factory lines, stock buffers filled as before
    a.ldr_pc(4, "L_CD")
    a.adds_i(4, 0x2A)                     # r4 = stock slot 0
    a.mov_rr(0, 4)
    a.adds_i(0, 0x30)
    a.bl("STRLEN")                        # artist (slot 3)
    a.mov_rr(5, 0)
    a.mov_rr(0, 4)
    a.adds_i(0, 0x10)
    a.bl("STRLEN")                        # album (slot 1)
    a.mov_rr(6, 0)
    a.mov_rr(0, 4)
    a.bl("STRLEN")                        # title (slot 0)
    a.orrs(0, 5)
    a.orrs(0, 6)                          # r0 = any tag text at all
    a.subs_i(4, 0x2A)
    a.ldrb(1, 4, 0x17)                    # the factory's display mode
    a.cmp_i(1, 1)
    a.bcc(EQ, "LN_TAGS")
    a.cmp_i(1, 2)
    a.bcc(NE, "LN_FILE")
    a.cmp_i(0, 0)
    a.bcc(EQ, "LN_FILE")
    a.label("LN_TAGS")
    a.movs_i(7, 3)                        # second line: artist ...
    a.cmp_i(5, 0)
    a.bcc(NE, "LN_GO1")
    a.movs_i(7, 1)                        # ... or album when there is no artist
    a.label("LN_GO1")
    if file_title:                        # first line: title, the file name when it is empty
        a.mov_rr(0, 4)                    # (the same rule as TITLE in the factory routine)
        a.adds_i(0, 0x2A)
        a.bl("STRLEN")
        a.cmp_i(0, 0)
        a.bcc(EQ, "LN_FT")
    a.movs_i(0, 0)                        # first line: title
    a.b("LN_DRAW")
    if file_title:
        a.label("LN_FT")
        a.movs_i(0, 2)                    # first line: file name
        a.b("LN_DRAW")
    a.label("LN_FILE")
    a.movs_i(7, 4)                        # folder
    a.movs_i(0, 2)                        # file name
    a.label("LN_DRAW")
    a.ldr_pc(1, "L_NEW1")
    a.bl("LINE")
    a.mov_rr(0, 7)
    a.ldr_pc(1, "L_NEW2")
    a.bl("LINE")
    a.pop([4, 5, 6, 7])
    a.pop([3])
    a.bx(3)

    # ---- FORMAT: replaces `bl 0x3AB02` at 0x3AE92 (r0 = text token, r1 = its kind) ----------
    # Token: [0] type 6 = string, [1] max length, [4..5] element count, [8..11] string address.
    # Ours: a one-element string token of the stock length 14 on one of the two lines, and the
    # stock line a non-empty prefix of our longer one -> copy ours with length MAXC (tail call
    # into the factory copy 0x3AAD8). Anything else -> the factory 0x3AB02, as before. No `bl`
    # here: lr still holds the formatter's return address for whichever routine we jump to.
    a.label("F")
    a.push([4, 5])
    a.ldrb(2, 0, 0)
    a.cmp_i(2, 6)
    a.bcc(NE, "F_STOCK")
    a.ldrb(2, 0, 1)
    a.cmp_i(2, TOKEN_LEN)
    a.bcc(NE, "F_STOCK")
    a.ldrh(2, 0, 4)
    a.cmp_i(2, 1)
    a.bcc(NE, "F_STOCK")
    a.ldr(4, 0, 8)                        # the stock line
    a.ldr_pc(2, "L_UI1")
    a.ldr_pc(3, "L_NEW1")
    a.cmp_rr(4, 2)
    a.bcc(EQ, "F_CHK")
    a.adds_i(2, 0x10)
    a.ldr_pc(3, "L_NEW2")
    a.cmp_rr(4, 2)
    a.bcc(NE, "F_STOCK")
    a.label("F_CHK")
    a.movs_i(5, 0)
    a.label("F_P")
    a.ldrb_r(2, 4, 5)
    a.cmp_i(2, 0)
    a.bcc(EQ, "F_END")
    a.ldrb_r(1, 3, 5)
    a.cmp_rr(1, 2)
    a.bcc(NE, "F_STOCK1")
    a.adds_i(5, 1)
    a.cmp_i(5, 16)
    a.bcc(LO, "F_P")
    a.b("F_STOCK1")
    a.label("F_END")
    a.cmp_i(5, 0)
    a.bcc(EQ, "F_STOCK1")
    a.mov_rr(0, 3)
    a.movs_i(1, maxc)
    a.pop([4, 5])
    a.ldr_pc(2, "L_COPY")
    a.bx(2)
    a.label("F_STOCK1")
    a.movs_i(1, 6)                        # the kind we were called with (type 6, checked above)
    a.label("F_STOCK")
    a.pop([4, 5])
    a.ldr_pc(2, "L_FMT")
    a.bx(2)

    # ---- TITLE: replaces `str r0,[sp,#4]; cmp r4,#0` at 0x6411A, the tag branch of the
    # factory line builder 0x640D8 (r7 = title slot, r0 = its length, r4 = artist length).
    # An empty title (a file without a title tag: the radio sends `0C ""`, its own screen shows
    # the file name) -> the first line is the file name slot (+0x4A, 0x20 above the title),
    # as the factory file-name layout would draw it. Returns with the flags of `cmp r4,#0`.
    if file_title:
        a.label("T")
        a.push([], lr=True)
        a.cmp_i(0, 0)
        a.bcc(NE, "T_HAVE")
        a.adds_i(7, 0x20)
        a.mov_rr(0, 7)
        a.bl("STRLEN")
        a.label("T_HAVE")
        a.add_rd_sp(1, 8)                 # the caller's [sp,#4] (our lr is on top)
        a.str(0, 1, 0)
        a.cmp_i(4, 0)
        a.pop([3])
        a.bx(3)

    a.align4()
    a.label("L_FTAB")
    a.word(ftab)                          # FTAB below (second pass)
    a.label("L_EXT")
    a.word(zone)
    a.label("L_STOCK0")
    a.word(V["cd"] + 0x2A)
    a.label("L_CD")
    a.word(V["cd"])
    a.label("L_NEW1")
    a.word(zone + OFF_NEW1)
    a.label("L_NEW2")
    a.word(zone + OFF_NEW2)
    a.label("L_UI1")
    a.word(V["ui1"])
    a.label("L_COPY")
    a.word(V["fmt_copy"] | 1)
    a.label("L_FMT")
    a.word(V["fmt_str"] | 1)
    a.label("FTAB")
    a.blob(bytes(FIELDS) + b"\x00" * 3)
    for f in FIELDS:
        a.word(V["handlers"][f])
    return a


def build_cave(at, V, zone, maxc, file_title=True):
    a = cave(at, V, zone, maxc, file_title=file_title)
    a.size()
    a = cave(at, V, zone, maxc, ftab=a.labels["FTAB"], file_title=file_title)
    code = a.assemble()
    return code, {k: a.labels[k] for k in ("H", "LN", "F", "FTAB", "T") if k in a.labels}


def patch(data, version, maxc=MAXC_DEFAULT, move_bound=True, file_title=True, zone_at=None):
    """zone_at: our 160 B at this SRAM address, placed by the caller in an image whose own mods
    already moved the guard band's bound (no zone literal checks, no bound move here)."""
    if version not in VERSIONS:
        raise Refused(f"cd-text: version {version} not supported")
    if not STOCK_MAXC < maxc <= SLOT - 1:
        raise Refused(f"cd-text: maxc must be {STOCK_MAXC + 1}..{SLOT - 1}")
    V = VERSIONS[version]
    d = bytearray(data)
    if V["part"].encode() not in d:
        raise Refused(f"cd-text: part number {V['part']} not in the image")
    cd = V["cd"]

    # -- the field table and the five factory handlers (each: `cmp r0,#0xf` and its slot)
    entries = {}
    for i in range(8):
        e = V["ftab"] + 8 * i
        if u32(d, e + 4) == 0:
            break
        if d[e - BASE] or d[e + 2 - BASE] or d[e + 3 - BASE]:
            raise Refused(f"field table entry @0x{e:06X} is not [00 field 00 00]")
        entries[d[e + 1 - BASE]] = e
    if u32(d, V["ftab"] + 8 * 7 + 4) != 0 or len(entries) != 7:
        raise Refused("field table does not have the expected 7 entries")
    for f in FIELDS:
        if f not in entries or u32(d, entries[f] + 4) != V["handlers"][f]:
            raise Refused(f"field 0x{f:02X} is not handled by the factory handler")
    slot_of = {0x0C: (0x20, "70a2"), 0x08: (0x20, "74a2"), 0x27: (0x40, "70a2"),
               0x28: (0x40, "74a2"), 0x0B: (0x60, "70a2")}
    for f, (add, store) in slot_of.items():
        h = V["handlers"][f] & ~1
        expect(d, h, bytes.fromhex("b410"), f"handler 0x{f:02X} prologue")
        expect(d, h + 6, bytes.fromhex("3308e005181c34" + f"{add:02x}" + store), f"handler 0x{f:02X} store")
        expect(d, h + 0x1E, bytes.fromhex("280fd3f3"), f"handler 0x{f:02X} 15-character limit")
    # the slots: +0x2A..+0x79 cleared as 5 x 16 B by the factory reset routine
    expect(d, V["clear1"], bytes.fromhex("482f2110302a"), "slot clear +0x2A")
    expect(d, V["clear2"], bytes.fromhex("48252110306a"), "slot clear +0x6A")
    if u32(d, V["cd_lit"]) != cd:
        raise Refused("CD structure literal")
    # -- the lines routine and its only call site
    expect(d, V["lines_call"], bl_bytes(V["lines_call"], V["lines_fn"]), "renderer: bl lines")
    expect(d, V["lines_fn"], bytes.fromhex("b5701c061c0d1c14") + bl_bytes(V["lines_fn"] + 8, V["builder"]),
           "lines routine")
    expect(d, V["lines_call"] - 0xA, bytes.fromhex("4a1ba9053a681c103010"), "renderer: line buffers")
    expect(d, V["fit"], bytes.fromhex("b5c0b4381c051c0c1c16"), "pixel fitter")
    expect(d, V["clean"], bytes.fromhex("b5701c041c20"), "text cleaner")
    expect(d, V["title_at"] - 0xE, bytes.fromhex("d005 2902 d10a 1c21 4329 4301 d006"
                                                 "9001 2c00 d001 9e02 e010 1c2c e00e".replace(" ", "")),
           "line builder: tag branch (title / artist / album)")
    expect(d, V["fit_call"], bytes.fromhex("49cc9a01313c1c38") + bl_bytes(V["fit_call"] + 8, V["fit"]), "fitter call line 1")
    # -- the formatter
    F = V["fmt_at"]
    expect(d, F - 4, bytes.fromhex("1c291c20") + bl_bytes(F, V["fmt_str"]), "formatter: string token call")
    expect(d, V["fmt_str"], bytes.fromhex("b4704c16"), "string token routine")
    expect(d, V["fmt_str"] + 0x32, bytes.fromhex("688378462907"), "string token: address +8, length +1")
    expect(d, V["fmt_str"] + 0x48, bytes.fromhex("18d01c31bc70e7c2"), "string token: tail into the copy")
    expect(d, V["fmt_copy"], bytes.fromhex("b5301c041c0de008"), "formatter copy routine")
    # -- the guard band literals
    for at in (V["zone_lits"] if zone_at is None else ()):
        if u32(d, at) != V["zone_old"]:
            raise Refused(f"guard band literal @0x{at:06X} is 0x{u32(d, at):08X}")
    for v in ((V["zone_old"],) if zone_at is None else ()):
        n = d.count(struct.pack(">I", v))
        if n != len(V["zone_lits"]):
            raise Refused(f"0x{v:08X} occurs {n} times, expected {len(V['zone_lits'])}")
    zone = V.get("zone", V["zone_old"]) if zone_at is None else zone_at
    if zone_at is not None:
        move_bound = False
    new_low = zone + ZONE_SIZE
    if zone_at is None and new_low >= V["guard_top"] - 0x400:     # zone_at: the caller's band
        raise Refused("guard band would get too thin")

    at = V["cave"]
    code, lab = build_cave(at, V, zone, maxc, file_title)
    if len(code) > CAVE_MAX:
        raise Refused(f"cave {len(code)} B > {CAVE_MAX}")
    expect(d, at, bytes([V["cave_fill"]]) * CAVE_MAX, "cd-text cave")
    d[at - BASE:at - BASE + len(code)] = code
    for f in FIELDS:
        e = entries[f] + 4
        d[e - BASE:e + 4 - BASE] = struct.pack(">I", lab["H"] | 1)
    d[V["lines_call"] - BASE:V["lines_call"] - BASE + 4] = bl_bytes(V["lines_call"], lab["LN"])
    d[F - BASE:F - BASE + 4] = bl_bytes(F, lab["F"])
    if file_title:
        T = V["title_at"]
        d[T - BASE:T - BASE + 4] = bl_bytes(T, lab["T"])
    if move_bound:
        for lit in V["zone_lits"]:
            d[lit - BASE:lit - BASE + 4] = struct.pack(">I", new_low)
    return bytes(d), dict(cave=(at, len(code)), sram=[(zone, ZONE_SIZE)], labels=lab,
                          new1=zone + OFF_NEW1, new2=zone + OFF_NEW2, ext=zone, maxc=maxc,
                          file_title=file_title)


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Longer CD / MP3 text on the CD screen")
    ap.add_argument("--app", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", choices=tuple(VERSIONS), default="15.07")
    ap.add_argument("--maxc", type=int, default=MAXC_DEFAULT)
    ap.add_argument("--no-file-title", action="store_true",
                    help="an empty title stays empty (factory), not the file name")
    a = ap.parse_args()
    try:
        out, rep = patch(open(a.app, "rb").read(), a.version, a.maxc, file_title=not a.no_file_title)
    except Refused as e:
        sys.exit(f"REFUSED: {e}")
    open(a.out, "wb").write(out)
    print(f"cave 0x{rep['cave'][0]:06X} ({rep['cave'][1]} B), SRAM 0x{rep['sram'][0][0]:08X}"
          f"+{rep['sram'][0][1]}, {rep['maxc']} characters")


if __name__ == "__main__":
    main()
