#!/usr/bin/env python3
"""light_pack.py - show the car's lights on the car picture of the main screen.

    python light_pack.py --app app.bin --out new.bin [--png-dir my_images]
    python light_pack.py --export my_images          # write the images as PNG, to edit them

The factory draws one beam image whenever the lights are on. This patch replaces that branch with
a small routine that picks the image of the current state: position, low beam, high beam,
flash-to-pass, front fog, tail lamps, rear fog, turn signals. The images come from drawing.py
(every pixel is computed there) or from your own PNGs. fast_flash.py makes a flash of the high beams
appear at once; --no-fast-flash leaves it out.
"""
import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
sys.path.insert(0, HERE)
from thumb import Asm, EQ, NE, bl_bytes  # noqa: E402
import images as I  # noqa: E402
import drawing  # noqa: E402
import fast_flash  # noqa: E402
import guard_band  # noqa: E402

BASE = 0x5000
CAVE = (0x0F1000, 0x0F2000)            # code   } 0xEF filler in both factory images
IMAGES = (0x0E4000, 0x0EC000)          # images }

# front image: [mode][front fog]; modes in the order the code numbers them
FRONT = (("pos", "pos_fog"), ("low", "low_fog"), ("high", "high_fog"),
         ("flash_pos", "flash_pos_fog"), ("flash", "flash"))
GROUPS = dict(front=("pos", "pos_fog", "low", "low_fog", "high", "high_fog", "flash", "flash_pos",
                     "flash_pos_fog"),
              rear=("tail", "tail_fog"), turn_l=("turn_l",), turn_r=("turn_r",))

VERSIONS = {
    "14.12": dict(part="CS7T-14C026-CD", site=0x1AFBA, on_fn=0x388BC, on=0x400076B6,
                  switch=0x4000726F, blk=0x40007312, left=0x400076F1, right=0x400076F2,
                  blit=0x40194, period=None),
    "15.07": dict(part="CS7T-14C026-CG", site=0x1B0D4, on_fn=0x38618, on=0x400076CA,
                  switch=0x4000727F, blk=0x40007322, left=0x40007708, right=0x40007709,
                  blit=0x3FF0C, period=0x87412),
}


class Refused(Exception):
    pass


def rd(d, at, n):
    return bytes(d[at - BASE:at - BASE + n])


def expect(d, at, want, what):
    if rd(d, at, len(want)) != want:
        raise Refused(f"{what} @0x{at:06X}: expected {want.hex()}, found {rd(d, at, len(want)).hex()}")


def code(at, V, pos, desc, fast=None):
    """on: lights on; switch 1 = position, 2 = low; blk +0 front fog, +1 high beam, +5 rear fog.
    fast: (version, colour header, colours, front size) adds fast_flash.py. The front image is then
    chosen by a subroutine, FSEL, that the fast path calls too."""
    a = Asm(at)
    a.labels["BLIT"] = V["blit"]

    def image(xy):                       # blit(r0, x, y)
        a.movs_i(1, xy[0])
        a.movs_i(2, xy[1])
        a.bl("BLIT")

    a.label("LIGHTS")
    a.push([4, 5, 6], lr=True)
    if fast:
        a.bl("FSEL")
        a.cmp_i(0, 0)
        a.bcc(EQ, "TURN")
        image(pos["front"])
        a.ldr_pc(4, "L_BLK")
        a.ldr_pc(5, "L_ON")
        a.ldrb(5, 5, 0)
        a.b("DRAWN")
        a.label("FSEL")                  # r0 = front image or 0
        a.push([4, 5, 6], lr=True)
        a.ldr_pc(3, "L_BLK")
        a.bl("HB")                       # r1 = high beam, or a flash that was not drawn yet
    a.ldr_pc(4, "L_BLK")
    a.ldr_pc(5, "L_ON")
    a.ldrb(5, 5, 0)                      # r5 = lights on
    if not fast:
        a.ldrb(1, 4, 1)                  # r1 = high beam
    a.movs_i(6, 4)                       # r6 = mode: 4 = flash with the lights off
    a.cmp_i(5, 0)
    a.bcc(NE, "ON")
    a.cmp_i(1, 1)
    # lights off, no flash: nothing in front or at the rear
    a.bcc(NE, "F_NONE" if fast else "TURN")
    a.b("FRONT")
    a.label("ON")
    a.ldr_pc(0, "L_SW")
    a.ldrb(0, 0, 0)
    a.cmp_i(0, 1)
    a.bcc(EQ, "POSITION")
    a.movs_i(6, 1)                       # low, or high beam on low
    a.cmp_i(1, 1)
    a.bcc(NE, "FRONT")
    a.movs_i(6, 2)
    a.b("FRONT")
    a.label("POSITION")
    a.movs_i(6, 0)                       # position, or flash on position
    a.cmp_i(1, 1)
    a.bcc(NE, "FRONT")
    a.movs_i(6, 3)
    a.label("FRONT")
    a.lsls(6, 6, 1)
    a.ldrb(0, 4, 0)
    a.cmp_i(0, 1)
    a.bcc(NE, "NOFOG")
    a.adds_i(6, 1)
    a.label("NOFOG")
    a.lsls(6, 6, 2)
    a.ldr_pc(0, "L_TAB")
    a.adds_rrr(0, 0, 6)
    a.ldr(0, 0, 0)
    if fast:
        a.pop([4, 5, 6], pc=True)
        a.label("F_NONE")
        a.movs_i(0, 0)
        a.pop([4, 5, 6], pc=True)
        a.label("DRAWN")
    else:
        image(pos["front"])
    a.cmp_i(5, 0)
    a.bcc(EQ, "TURN")                    # a flash with the lights off leaves the rear dark
    a.ldrb(1, 4, 5)
    a.ldr_pc(0, "L_TAIL")
    a.cmp_i(1, 1)
    a.bcc(NE, "REAR")
    a.ldr_pc(0, "L_TAILF")
    a.label("REAR")
    image(pos["rear"])
    a.label("TURN")
    for side in ("left", "right"):
        a.ldr_pc(0, f"L_{side}")
        a.ldrb(0, 0, 0)
        a.cmp_i(0, 1)
        a.bcc(NE, f"NO_{side}")
        a.ldr_pc(0, f"L_IMG_{side}")
        image(pos["turn_" + side[0]])
        a.label(f"NO_{side}")
    if fast:
        a.bl("SAVEHASH")
    a.pop([4, 5, 6], pc=True)
    a.align4()
    tab = [desc[n] for pair in FRONT for n in pair]
    for name, v in (("L_BLK", V["blk"]), ("L_ON", V["on"]), ("L_SW", V["switch"]),
                    ("L_TAIL", desc["tail"]), ("L_TAILF", desc["tail_fog"]),
                    ("L_left", V["left"]), ("L_right", V["right"]),
                    ("L_IMG_left", desc["turn_l"]), ("L_IMG_right", desc["turn_r"])):
        a.label(name)
        a.word(v)
    a.label("L_TAB")
    a.word(a.labels.get("TAB", 0))       # second pass
    a.label("TAB")
    for w in tab:
        a.word(w)
    if fast:
        ver, header, colours, size = fast
        fast_flash.emit(a, fast_flash.VERSIONS[ver], V, header, colours, pos["front"], size)
    return a


def assemble(at, V, pos, desc, fast=None):
    a = code(at, V, pos, desc, fast)
    a.size()
    tab = a.labels["TAB"]
    out = bytearray(a.assemble())
    o = a.labels["L_TAB"] - at
    out[o:o + 4] = struct.pack(">I", tab)
    return bytes(out), dict(a.labels)


def fast_sites(d, ver):
    """The four places fast_flash.py hooks: {address: label}, checked against the factory bytes."""
    F = fast_flash.VERSIONS[ver]
    M, S, B = F["map_site"], F["frame_site"], F["hb_site"]
    try:
        expect(d, M - 10, bytes.fromhex("2800d00768812900d004") + bl_bytes(M, F["map_fn"])
               + bytes.fromhex("28009003"), "image decoder: colour table")
        expect(d, S - 4, bl_bytes(S - 4, F["frame_pump"]) + bl_bytes(S, F["frame_next"])
               + bytes.fromhex("2800"), "frame loop")
        expect(d, B - 2, bytes.fromhex("88b1074a0fd2707a"), "high-beam bit in the CAN decoder")
        c = F["set_colour"] + 4
        lit = ((c + 4) & ~3) + 4 * d[c + 1 - BASE]
        expect(d, lit, struct.pack(">I", F["gfx"]), "graphics context")
    except Refused as e:
        raise Refused(f"{e} (--no-fast-flash builds the light pack without this)")
    return {M: "MAPC", S - 4: "HOOK_START", S: "HOOK_END", B: "LATCH_HB"}


def png_dir_images(path, ims):
    """Replace each image by NAME.png from `path` (same size, alpha < 128 = transparent)."""
    from PIL import Image
    out = dict(ims)
    for name, im in ims.items():
        p = os.path.join(path, name + ".png")
        if not os.path.exists(p):
            continue
        g = Image.open(p).convert("RGBA")
        if g.size != (im.w, im.h):
            raise Refused(f"{p}: {g.size[0]} x {g.size[1]}, wanted {im.w} x {im.h}")
        px = g.load()
        out[name] = I.Img.from_rgb([[None if px[x, y][3] < 128 else px[x, y][:3]
                                     for x in range(im.w)] for y in range(im.h)])
    return out


def export(path):
    from PIL import Image
    os.makedirs(path, exist_ok=True)
    for name, im in drawing.images()[0].items():
        g = Image.new("RGBA", (im.w, im.h), (0, 0, 0, 0))
        for y, row in enumerate(im.rgba()):
            for x, c in enumerate(row):
                if c is not None:
                    g.putpixel((x, y), c + (255,))
        g.save(os.path.join(path, name + ".png"))


def patch(data, version, png_dir=None, fast=True):
    if version not in VERSIONS:
        raise Refused(f"light pack: version {version} not supported")
    V = VERSIONS[version]
    d = bytearray(data)
    if V["part"].encode() not in d:
        raise Refused(f"light pack: part number {V['part']} not in the image")
    S = V["site"]
    # bl lights_on / cmp r0,#0 / beq / movs r2,#4 / ldr r0,=beams / movs r1,#0x32 / bl blit
    expect(d, S, bl_bytes(S, V["on_fn"]) + bytes.fromhex("2800d0f02204"),
           "car picture: factory lights-on branch (already changed by another light pack?)")
    expect(d, S + 12, bytes.fromhex("2132") + bl_bytes(S + 14, V["blit"]), "car picture: beam blit")

    ims, pos = drawing.images()
    if png_dir:
        ims = png_dir_images(png_dir, ims)
    names = [n for g in GROUPS.values() for n in g]
    extra = None
    if fast:
        sites = fast_sites(d, version)
        blob, desc, header, colours = I.pack_shared({n: ims[n] for n in names}, IMAGES[0])
        if colours > fast_flash.MAX_COLOURS:
            raise Refused(f"{colours} colours over all images, the fast flash has room for "
                          f"{fast_flash.MAX_COLOURS}: use fewer, or --no-fast-flash")
        extra = (version, header, colours, (ims["flash"].w, ims["flash"].h))
        try:
            guard_band.raise_to(d, version, guard_band.LIGHT_PACK_END)
        except ValueError as e:
            raise Refused(f"{e} (--no-fast-flash needs no RAM)")
    else:
        blob, desc = b"", {}
        for name in names:
            b, desc[name] = I.pack_image(ims[name], IMAGES[0] + len(blob))
            blob += b
    c, lab = assemble(CAVE[0], V, pos, desc, extra)
    for (lo, hi), b, what in ((IMAGES, blob, "images"), (CAVE, c, "code")):
        if lo + len(b) > hi:
            raise Refused(f"light pack {what}: {len(b)} B do not fit 0x{lo:06X}..0x{hi:06X}")
        expect(d, lo, b"\xEF" * len(b), f"light pack {what} area")
        d[lo - BASE:lo - BASE + len(b)] = b
    d[S - BASE:S - BASE + 18] = bl_bytes(S, CAVE[0]) + bytes.fromhex("46c0") * 7
    if fast:
        for at, label in sites.items():
            d[at - BASE:at - BASE + 4] = bl_bytes(at, lab[label])
    if V["period"]:
        # 15.07 rebuilds the car panel every 3000 ms; 0 = on every pass, as 14.12 does
        P = V["period"]
        expect(d, P - 4, bytes.fromhex("019000f00bb8"), "car panel record: 400 x 240, period 3000")
        d[P - BASE:P - BASE + 2] = b"\0\0"
    return bytes(d), dict(code=(CAVE[0], len(c)), images=(IMAGES[0], len(blob)), fast=fast, labels=lab)


def main():
    ap = argparse.ArgumentParser(description="Light pack on the car picture")
    ap.add_argument("--app")
    ap.add_argument("--out")
    ap.add_argument("--version", choices=tuple(VERSIONS), default="15.07")
    ap.add_argument("--png-dir", help="your own images, NAME.png as written by --export")
    ap.add_argument("--no-fast-flash", action="store_true", help="the plain light pack")
    ap.add_argument("--export", metavar="DIR", help="write the images as PNG and stop")
    a = ap.parse_args()
    if a.export:
        export(a.export)
        return
    if not a.app or not a.out:
        ap.error("--app and --out are required (or --export DIR)")
    try:
        out, rep = patch(open(a.app, "rb").read(), a.version, a.png_dir, not a.no_fast_flash)
    except (Refused, I.PackError) as e:
        sys.exit(f"REFUSED: {e}")
    open(a.out, "wb").write(out)
    print(f"code 0x{rep['code'][0]:06X} + {rep['code'][1]} B, images 0x{rep['images'][0]:06X} + "
          f"{rep['images'][1]} B. Not flashable yet: use build.py.")


if __name__ == "__main__":
    main()
