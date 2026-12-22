#!/usr/bin/env python3
"""add_theme.py - add one row to Settings > Colour themes, with day and night colours.

    python add_theme.py --app app.bin --theme onyx/theme.json --out new.bin

Works on the factory 14.12 (CS7T-14C026-CD) and 15.07 (CS7T-14C026-CG) application and on images
that already have more themes: the new row always goes to the END of the list and the existing
rows keep their place. Run it again on its own output to add another theme.

How it works (details in README.md):
  TABLES   two 1 KB palettes = the image's own Dark theme (day / night) + the colours of theme.json
  MAP      clut_select(mode) goes to a cave for modes >= 2: our mode loads our day or night
           table, any other mode goes on to whatever handled it before
  HANDLER  OK on a row: select that mode, then set the radio dot of every row
  SCREEN   a copy of the Colour themes screen descriptor with one more row
  DOT      the new row's radio dot is the unused top byte of a palette entry (244 and up): the
           table itself carries the 1, so the dot is right after every palette load, with no
           extra RAM
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
from thumb import Asm, EQ, NE, HI, LS, bl_bytes  # noqa: E402

BASE = 0x5000
AREA = (0x0F2000, 0x0F5000)            # 0xEF filler in both factory images
MARKS = range(244, 255)                # palette entries whose top byte can be a radio dot
NOP = bytes.fromhex("46c0")

VERSIONS = {
    "14.12": dict(part="CS7T-14C026-CD", clut_select=0x3EB66, clut_copy=0x3EB46, clut_load=0x3EAEE,
                  is_day=0x48198, service_lut=0x83108, clut_shadow=0x40001414, site=0x4BE84,
                  setter=0x49522, pools=(0x4C080, 0x4CB14)),
    "15.07": dict(part="CS7T-14C026-CG", clut_select=0x3E8DE, clut_copy=0x3E8BE, clut_load=0x3E866,
                  is_day=0x47F78, service_lut=0x8378C, clut_shadow=0x4000141C, site=0x4BC84,
                  setter=0x49322, pools=(0x4BE80, 0x4C914)),
}


class Refused(Exception):
    pass


def rd(d, at, n):
    return bytes(d[at - BASE:at - BASE + n])


def u32(d, at):
    return struct.unpack(">I", rd(d, at, 4))[0]


def expect(d, at, want, what):
    if rd(d, at, len(want)) != want:
        raise Refused(f"{what} @0x{at:06X}: expected {want.hex()}, found {rd(d, at, len(want)).hex()}")


def literal(d, at):
    """The word loaded by the `ldr rX,[pc,#n]` at `at`."""
    h = struct.unpack(">H", rd(d, at, 2))[0]
    if h & 0xF800 != 0x4800:
        raise Refused(f"no ldr [pc] at 0x{at:06X}")
    return u32(d, ((at + 4) & ~3) + 4 * (h & 0xFF))


def bl_target(d, at):
    h1, h2 = struct.unpack(">HH", rd(d, at, 4))
    if h1 & 0xF800 != 0xF000 or h2 & 0xF800 != 0xF800:
        raise Refused(f"no bl at 0x{at:06X}")
    off = ((h1 & 0x7FF) << 12) | ((h2 & 0x7FF) << 1)
    return at + 4 + (off - (1 << 23) if off & (1 << 22) else off)


def load_theme(path):
    with open(path, encoding="utf-8") as f:
        t = json.load(f)
    name = t["name"].encode("latin-1")
    if not 0 < len(name) < 20:
        raise Refused("theme name: 1..19 characters")
    out = {"name": name}
    for k in ("day", "night"):
        out[k] = {int(i): tuple(bytes.fromhex(c)) for i, c in t[k].items()}
        if any(not 0 < i < 255 or len(c) != 3 for i, c in out[k].items()):
            raise Refused(f"{k}: entries 1..254, colours RRGGBB")
    return out


def table(base, colours, mark):
    """Palette entry in flash: [pad][B][G][R]."""
    t = bytearray(base)
    for i, (r, g, b) in colours.items():
        t[4 * i + 1:4 * i + 4] = bytes((b, g, r))
    t[4 * mark] = 1
    return bytes(t)


def code(at, V, mode, day, night, before):
    """before: the routine that handled modes >= 2 so far, None = the factory (service palette)."""
    a = Asm(at)
    a.labels.update(SELECT=V["clut_select"], COPY=V["clut_copy"], LOAD=V["clut_load"],
                    IS_DAY=V["is_day"], SETTER=V["setter"])
    if before is not None:
        a.labels["BEFORE"] = before

    a.label("MAP")                       # r0 = mode >= 2
    a.push([4], lr=True)
    a.cmp_i(0, mode)
    a.bcc(NE, "M_OTHER")
    a.bl("IS_DAY")
    a.cmp_i(0, 1)
    a.bcc(EQ, "M_DAY")
    a.ldr_pc(0, "L_NIGHT")
    a.b("M_LOAD")
    a.label("M_DAY")
    a.ldr_pc(0, "L_DAY")
    a.b("M_LOAD")
    a.label("M_OTHER")
    if before is not None:
        a.bl("BEFORE")
        a.pop([4], pc=True)
    else:
        a.ldr_pc(0, "L_SERVICE")
    a.label("M_LOAD")
    a.bl("COPY")
    a.bl("LOAD")
    a.pop([4], pc=True)

    a.label("OK")                        # r0 = 1: row already selected ; r4 = the row
    a.push([4, 5], lr=True)
    a.cmp_i(0, 1)
    a.bcc(EQ, "O_OUT")
    a.cmp_i(4, mode)
    a.bcc(HI, "O_OUT")
    a.mov_rr(0, 4)
    a.bl("SELECT")
    a.movs_i(5, 0)
    a.label("O_ROW")
    a.movs_i(2, 0)
    a.cmp_rr(5, 4)
    a.bcc(NE, "O_SET")
    a.movs_i(2, 1)
    a.label("O_SET")
    a.mov_rr(1, 5)
    a.movs_i(0, 0)
    a.bl("SETTER")                       # radio dot of row r5 = r2
    a.adds_i(5, 1)
    a.cmp_i(5, mode)
    a.bcc(LS, "O_ROW")
    a.label("O_OUT")
    a.pop([4, 5], pc=True)

    a.align4()
    a.label("L_DAY")
    a.word(day)
    a.label("L_NIGHT")
    a.word(night)
    if before is None:
        a.label("L_SERVICE")
        a.word(V["service_lut"])
    return a


def find_room(d, size, area):
    lo, hi = area
    at = lo
    while at + size <= hi:
        if rd(d, at, size) == b"\xEF" * size:
            return at
        at += 16
    raise Refused(f"no {size} B of free filler in 0x{lo:06X}..0x{hi:06X}")


def patch(data, version, theme, area=AREA):
    if version not in VERSIONS:
        raise Refused(f"themes: version {version} not supported")
    V = VERSIONS[version]
    d = bytearray(data)
    if V["part"].encode() not in d:
        raise Refused(f"themes: part number {V['part']} not in the image")
    C0, site = V["clut_select"], V["site"]
    CS = C0 + 0x12

    # -- the pieces that are the same in every image
    for o in (0x2C, 0x4E):
        expect(d, C0 + o, bl_bytes(C0 + o, V["is_day"]) + bytes.fromhex("2801d103"),
               "clut_select: day / night choice of a factory theme")
    expect(d, V["setter"], bytes.fromhex("4b4e00803b10"), "radio setter")
    if literal(d, V["clut_load"] + 0x0C) != V["clut_shadow"]:
        raise Refused("clut_load: another shadow palette address")
    dark = [rd(d, literal(d, C0 + o), 0x400) for o in (0x34, 0x3C)]
    blau = [rd(d, literal(d, C0 + o), 0x400) for o in (0x56, 0x5E)]

    # -- the screen as it is now (factory: 2 rows)
    desc = u32(d, V["pools"][0]) - 0x34
    if u32(d, V["pools"][1]) != desc + 0x34 or u32(d, desc + 0x50) != desc:
        raise Refused("Colour themes screen descriptor not recognised")
    expect(d, desc, bytes.fromhex("006b0007"), "Colour themes screen descriptor")
    rows = struct.unpack(">H", rd(d, desc + 0x3C, 2))[0]
    if not 2 <= rows <= 12:
        raise Refused(f"Colour themes screen has {rows} rows")
    radios = [u32(d, desc + 0x7C + 0x48 * i + 0x40) for i in range(rows)]

    # -- modes >= 2: factory code, or a `bl` to an earlier theme mod
    if rd(d, CS, 4) == bytes.fromhex("2802d109"):
        if literal(d, CS + 4) != V["service_lut"]:
            raise Refused("clut_select: mode 2 loads another table")
        expect(d, CS + 6, bl_bytes(CS + 6, V["clut_copy"]) + bl_bytes(CS + 10, V["clut_load"])
               + bytes.fromhex("2002"), "clut_select: mode 2")
        expect(d, site, bytes.fromhex("2c00d0112c01d11e"), "Colour themes OK handler")
        if rows != 2:
            raise Refused(f"factory clut_select but {rows} rows")
        before = None
    else:
        expect(d, CS, NOP * 2 + bytes.fromhex("1c06"), "clut_select: an earlier theme mod")
        expect(d, CS + 10, bytes.fromhex("7026706ee003"), "clut_select: an earlier theme mod")
        before = bl_target(d, CS + 6)
        bl_target(d, site)
        expect(d, site + 4, NOP + bytes.fromhex("e01e"), "OK handler: an earlier theme mod")

    mark = next((m for m in MARKS if V["clut_shadow"] + 4 * m not in radios), None)
    if mark is None:
        raise Refused("no palette entry left for a radio dot")
    if any(t[4 * mark] for t in dark + blau) or rd(d, V["service_lut"] + 4 * mark, 1) != b"\0":
        raise Refused(f"palette entry {mark}: the top byte is used")

    # -- the block: tables | code | name | descriptor
    mode, n = rows, rows + 1
    name = theme["name"] + b"\0"
    name += b"\0" * (-len(name) % 4)
    size_code = code(BASE, V, mode, 0, 0, before).size()
    size = 0x800 + size_code + len(name) + 0x7C + 0x48 * n
    at = find_room(d, size, area)
    day, night, code_at = at, at + 0x400, at + 0x800
    a = code(code_at, V, mode, day, night, before)
    c = a.assemble()
    name_at = code_at + len(c)
    new = name_at + len(name)
    hdr = bytearray(rd(d, desc, 0x7C))
    hdr[0x3C:0x40] = struct.pack(">HH", n, min(n, 6))      # rows, visible rows
    hdr[0x50:0x54] = struct.pack(">I", new)
    row = bytearray(rd(d, desc + 0x7C, 0x48))
    row[4:0x30] = struct.pack(">I", name_at) * 11          # one name for all 11 languages
    row[0x40:0x44] = struct.pack(">I", V["clut_shadow"] + 4 * mark)
    blob = (table(dark[0], theme["day"], mark) + table(dark[1], theme["night"], mark) + c + name
            + bytes(hdr) + rd(d, desc + 0x7C, 0x48 * rows) + bytes(row))
    assert len(blob) == size

    def write(where, b):
        d[where - BASE:where - BASE + len(b)] = b
    write(at, blob)
    write(CS, NOP * 2 + bytes.fromhex("1c06") + bl_bytes(CS + 6, a.labels["MAP"])
          + bytes.fromhex("7026706ee003"))
    write(site, bl_bytes(site, a.labels["OK"]) + NOP + bytes.fromhex("e01e"))
    for p in V["pools"]:
        write(p, struct.pack(">I", new + 0x34))
    return bytes(d), dict(area=(at, size), row=mode, rows=n, mark=mark, day=day, night=night, desc=new)


def main():
    ap = argparse.ArgumentParser(description="Add a colour theme to the Convers+ theme list")
    ap.add_argument("--app", required=True)
    ap.add_argument("--theme", required=True, help="a theme.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", choices=tuple(VERSIONS), default="15.07")
    a = ap.parse_args()
    try:
        out, rep = patch(open(a.app, "rb").read(), a.version, load_theme(a.theme))
    except Refused as e:
        sys.exit(f"REFUSED: {e}")
    open(a.out, "wb").write(out)
    print(f"row {rep['row'] + 1} of {rep['rows']}, 0x{rep['area'][0]:06X} + {rep['area'][1]} B. "
          "Not flashable yet: use build.py, it balances the flash self-test and writes a VBF.")


if __name__ == "__main__":
    main()
