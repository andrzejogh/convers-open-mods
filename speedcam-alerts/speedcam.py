#!/usr/bin/env python3
"""speedcam.py - a speed-camera warning in the cluster's navigation box (15.07; 14.12 below).

The head unit sends turn-by-turn guidance to the cluster as media records `0x22`
(`[22][flags][dist lo][dist hi][mul][n][attr type]...`). The record
handler 0x68EA2 copies it into the navigation store (0x4000A251, the first pair at 0x4000A2B6),
and the screen routine draws the box in the right-hand column: the manoeuvre image from a drawer
table and the distance with its bar below it.

Two things decide what a manoeuvre type `t` draws:

  GATE    0x68906 checks the type (0x68A40..0x68A4E): `t - 0x15 < 0x0B` (0x15..0x1F) and
          `t > 0x25` (except 0x30) are invalid, the box is hidden (bits 0x01 / 0x20 of the flags
          halfword 0x4000A2B0 cleared). Valid: 0x01..0x14, 0x20..0x25, 0x30.
  DRAWER  0x68EDC calls the word at 0xD3140 + (t - 3) * 4 with no bounds check. Entries 17..28
          (types 0x14..0x1F) are 0x68F03, a bare `bx lr`.

The patch takes two of the invalid types: CAM (default 0x1C) for a speed camera and SEC
(default 0x1D) for the start of an average speed section:

  GATE    the two instructions `adds r3,r1,#0; subs r3,#0x15` at 0x68A40 become `bl` to a cave
          that computes the same r3, but r3 = 0x0B when r1 is CAM or SEC, so the next
          `cmp r3,#0xb; blo invalid` lets them through (0x68906 pushed lr, so the bl's lr is
          free).
  DRAWER  the words for CAM and SEC in the drawer table point to cave drawers that draw their
          image with the factory image routine 0x68F04 at the factory place (0x14E, 0x24), like
          the factory drawer 0x69368 does for its single image.
  IMAGE   58 x 80 images (the size of the factory manoeuvre images), RLE with their own colour
          map (lib/images.py, matched to the active palette by the factory decoder). Every
          pixel is drawn by the functions below; own PNGs can replace them.

A stock cluster that gets a CAM or SEC record hides the box (the gate), so the radio side can
send them to any cluster: nothing wrong is ever drawn. A type above 0x25 must never be used: the stock
drawer dispatch has no bounds check.

The distance under the image and its bar come from the record, drawn by the factory code as for
every manoeuvre.

The addresses above are 15.07. 14.12 (factory CD, and modified images that leave this code alone) has the same
code at +0x178 and the drawer table at 0xD2904; see VERSIONS.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
from thumb import Asm, EQ, NE, bl_bytes  # noqa: E402
import images as lightpack  # noqa: E402

BASE = 0x5000
CAM_DEFAULT = 0x1C
SEC_DEFAULT = 0x1D                      # the start of an average speed section
SECIN_DEFAULT = 0x1E                    # inside a section (the reminder)
CAM_RANGE = range(0x15, 0x20)          # invalid in the stock gate, `bx lr` in the drawer table
IMG_W, IMG_H = 58, 80                   # the factory manoeuvre images (e.g. 0x30053830)

VERSIONS = {
    "15.07": dict(
        part="CS7T-14C026-CG",
        gate=0x68A40,                   # adds r3,r1,#0 ; subs r3,#0x15 ; cmp r3,#0xb ; blo ; cmp r1,#0x25
        gate_fn=0x68906,                # push {r4-r7,lr}
        dtab=0xD3140,                   # drawer table, word (t - 3)
        dnone=0x68F03,                  # `bx lr` drawer
        dispatch=0x68EDC,
        blit=0x68F04,                   # (desc, x, y)
        drawer_tail=0x69000,            # pop {r4} ; pop {r3} ; bx r3
        sample=0x69368,                 # factory single-image drawer
        x=0x14E, y=0x24,
        cave=0x0F5600, cave_end=0x0F6000, cave_fill=0xEF,
        img=0x0EC000, img_end=0x0ED000,         # the images: 0xEF linker fill, no other patch here
    ),
    # 14.12: the navigation code and the drawer table are the 15.07 ones moved by +0x178 (code) and
    # -0x83C (table), byte for byte the same in the factory CD image and in common modified ones
    # (he did not touch them). The two areas are 0xEF linker fill in both.
    "14.12": dict(
        part="CS7T-14C026-CD",
        gate=0x68BB8,
        gate_fn=0x68A7E,
        dtab=0xD2904,                   # literal at 0x69460, loaded by the dispatch
        dnone=0x6907B,
        dispatch=0x69054,
        blit=0x6907C,
        drawer_tail=0x69178,
        sample=0x694E0,
        x=0x14E, y=0x24,
        cave=0x0F5600, cave_end=0x0F6000, cave_fill=0xEF,
        img=0x0EC000, img_end=0x0ED000,
    ),
}


class Refused(Exception):
    pass


def u32(d, at):
    return struct.unpack(">I", d[at - BASE:at - BASE + 4])[0]


def expect(d, at, want, what):
    got = bytes(d[at - BASE:at - BASE + len(want)])
    if got != want:
        raise Refused(f"{what} @0x{at:06X}: expected {want.hex()}, found {got.hex()}")


# ---------------------------------------------------------------------------------------------
# the image

RED = (226, 28, 36)
WHITE = (246, 246, 246)
BLACK = (24, 24, 28)
GREY = (120, 124, 132)
AMBER = (255, 190, 40)


BLUE = (0, 90, 170)                     # blue information sign


def _rrect(x, y, x0, y0, x1, y1, r):
    """(x, y) inside the box x0..x1, y0..y1 with corner radius r."""
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    qx, qy = min(x - x0, x1 - x), min(y - y0, y1 - y)
    return not (qx < r and qy < r and (r - qx) ** 2 + (r - qy) ** 2 > r * r)


def _camera_white(x, y, cx=29.0, cy=43.0, k=1.0):
    """The white camera silhouette (body 38 x 22, hump, black lens with a white glint, amber
    flash), scaled by k about (cx, cy); None outside it."""
    u, v = cx + (x - cx) / k, cy + (y - cy) / k          # back to the unscaled canvas
    lx, ly = u - 29.0, v - 43.0
    if 40.0 <= u <= 46.0 and 27.0 <= v <= 31.0:
        return AMBER
    if _rrect(u, v, 10.0, 32.0, 48.0, 54.0, 3.0) or (21.0 <= u <= 37.0 and 26.0 <= v <= 32.0):
        l2 = lx * lx + ly * ly
        if l2 <= 3.0 ** 2:
            return WHITE
        if l2 <= 7.5 ** 2:
            return BLACK
        return WHITE
    return None


def _span(x, y, yc, col):
    """|<->| centred at height yc."""
    if abs(y - yc) <= 7.0 and (9.0 <= x <= 11.5 or 46.5 <= x <= 49.0):
        return col
    if abs(y - yc) <= 1.5 and 14.0 <= x <= 44.0:
        return col
    ay = abs(y - yc)
    if 12.0 <= x <= 18.0 and ay <= 5.0 * (x - 12.0) / 6.0:
        return col
    if 40.0 <= x <= 46.0 and ay <= 5.0 * (46.0 - x) / 6.0:
        return col
    return None


def _board(x, y):
    """The blue board with a white border; None outside."""
    if not _rrect(x, y, 3.0, 8.0, 55.0, 72.0, 6.0):
        return None
    return BLUE if _rrect(x, y, 5.0, 10.0, 53.0, 70.0, 5.0) else WHITE


# Two icon families (12-08). Within a style the three kinds share the outline and the camera:
# a section adds only the |<->| bar inside the same shape, inside a section adds only the amber
# frame (the same in both styles). board: a blue information board (default);
# ring: a red ring with a white inside and a black camera (a prohibition look: an option).


def _cam_w(x, y, cy, k):
    """The white camera, visual centre (29, cy), scale k."""
    return _camera_white(x, y - cy + 40.0, cx=29.0, cy=40.0, k=k)


def _cam_k(x, y, cy, k):
    """The same camera with a black body and a white lens hole (amber flash kept)."""
    c = _cam_w(x, y, cy, k)
    return None if c is None else {WHITE: BLACK, BLACK: WHITE}.get(c, c)


def _frame(x, y):
    """The amber frame of 'inside a section', around the 3..55 x 8..72 outline."""
    if _rrect(x, y, 0.5, 5.5, 57.5, 74.5, 7.5) and not _rrect(x, y, 3.0, 8.0, 55.0, 72.0, 6.0):
        return AMBER
    return None


def _ring(x, y):
    """The red ring (outer r 26, inner 20.5) at (29, 40) with a white inside; None outside."""
    d2 = (x - 29.0) ** 2 + (y - 40.0) ** 2
    if d2 > 26.0 ** 2:
        return None
    return RED if d2 > 20.5 ** 2 else WHITE


def _span_small(x, y, yc, col):
    """|<->| 28 px wide, fits the ring's chord."""
    ay = abs(y - yc)
    if ay <= 5.0 and (15.0 <= x <= 17.0 or 41.0 <= x <= 43.0):
        return col
    if ay <= 1.2 and 17.0 <= x <= 41.0:
        return col
    if 17.0 <= x <= 22.0 and ay <= 4.0 * (x - 17.0) / 5.0:
        return col
    if 36.0 <= x <= 41.0 and ay <= 4.0 * (41.0 - x) / 5.0:
        return col
    return None


def _board_cam(x, y):
    """Camera, board style: the blue board with a white camera."""
    b = _board(x, y)
    return b if b != BLUE else (_cam_w(x, y, 40.0, 1.0) or BLUE)


def _board_sec(x, y):
    """Section start, board style: a smaller camera on top, a white |<->| below."""
    b = _board(x, y)
    return b if b != BLUE else (_cam_w(x, y, 29.0, 0.7) or _span(x, y, 56.0, WHITE) or BLUE)


def _board_secin(x, y):
    """Inside a section, board style: the section start in the amber frame."""
    return _frame(x, y) or _board_sec(x, y)


def _ring_cam(x, y):
    """Camera, ring style: red ring, white inside, black camera."""
    r = _ring(x, y)
    return r if r != WHITE else (_cam_k(x, y, 40.0, 0.82) or WHITE)


def _ring_sec(x, y):
    """Section start, ring style: a smaller black camera on top, a black |<->| below."""
    r = _ring(x, y)
    return r if r != WHITE else (_cam_k(x, y, 33.5, 0.55) or _span_small(x, y, 50.0, BLACK) or WHITE)


def _ring_secin(x, y):
    """Inside a section, ring style: the section start in the amber frame."""
    return _frame(x, y) or _ring_sec(x, y)


def camera_image(ss=4, shapes=None):
    """58 x 80 rows of RGB / None, sub-sampled ss x ss; edge pixels take the majority colour
    (no blended colours: the decoder matches every colour to the active palette)."""
    shapes = shapes or _board_cam
    rows = []
    for py in range(IMG_H):
        row = []
        for px in range(IMG_W):
            votes = {}
            for j in range(ss):
                for i in range(ss):
                    c = shapes(px + (i + 0.5) / ss, py + (j + 0.5) / ss)
                    votes[c] = votes.get(c, 0) + 1
            row.append(max(votes.items(), key=lambda kv: (kv[1], kv[0] is not None))[0])
        rows.append(row)
    return rows


STYLES = {                              # kind -> shapes, per style
    "board": dict(cam=_board_cam, sec=_board_sec, secin=_board_secin),
    "ring": dict(cam=_ring_cam, sec=_ring_sec, secin=_ring_secin),
}
STYLE_DEFAULT = "board"


def png_rows(path):
    """Rows of RGB / None from a 58 x 80 PNG (alpha below 128 = transparent)."""
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    if im.size != (IMG_W, IMG_H):
        raise Refused(f"speedcam: {path} is {im.size[0]} x {im.size[1]}, wanted {IMG_W} x {IMG_H}")
    return [[(lambda p: None if p[3] < 128 else p[:3])(im.getpixel((x, y))) for x in range(IMG_W)]
            for y in range(IMG_H)]


def image_blob(where, shapes=None, rows=None):
    """-> (bytes at `where`, descriptor address)."""
    im = lightpack.Img.from_rgb(rows if rows is not None else camera_image(shapes=shapes))
    out = bytearray()
    mp = where
    for (r, g, b) in im.colours:
        out += bytes((0, b, g, r))
    hdr = where + len(out)
    out += struct.pack(">III", len(im.colours), 0x01000000, mp)
    src = where + len(out)
    out += lightpack.encode_rle(im.px)
    while len(out) % 4:
        out.append(0xEF)
    desc = where + len(out)
    out += struct.pack(">HHHHIII", im.w, im.h, im.w, 0, src, hdr, lightpack.FLAG)
    return bytes(out), desc


# ---------------------------------------------------------------------------------------------
# the code

def cave(at, V, types, descs, flag=None):
    """types: the manoeuvre types drawn (1..3), descs: their image descriptors (same order).
    flag: SRAM address of a switch byte (non-zero = signs drawn, 0 = stock behaviour); None = no
    switch, the code is then exactly the always-on form."""
    a = Asm(at)
    a.labels["BLIT"] = V["blit"]
    a.labels["TAIL"] = V["drawer_tail"]

    # GATE: in r1 = type; out r3 = type - 0x15, or 0x0B for one of ours (= valid). Flags: set by
    # the caller's next `cmp r3,#0xb`.
    a.label("G")
    a.mov_rr(3, 1)
    a.subs_i(3, 0x15)
    for i, t in enumerate(types):
        a.cmp_i(1, t)
        if i < len(types) - 1:
            a.bcc(EQ, "G_OK")
        else:
            a.bcc(NE, "G_OUT")
    a.label("G_OK")
    if flag is not None:
        a.ldr_pc(3, "L_FLAG")
        a.ldrb(3, 3, 0)
        a.cmp_i(3, 0)
        a.bcc(EQ, "G_OFF")
        a.movs_i(3, 0x0B)
        a.bx(14)
        a.label("G_OFF")                               # switch off: the stock result
        a.mov_rr(3, 1)
        a.subs_i(3, 0x15)
    else:
        a.movs_i(3, 0x0B)
    a.label("G_OUT")
    a.bx(14)

    # DRAWERS: the factory form of 0x69368 with our image.
    for i in range(len(types)):
        a.label(f"D{i}")
        a.push([4], lr=True)
        a.movs_i(2, V["y"])
        a.movs_i(1, 0xFF)
        a.ldr_pc(0, f"L_DESC{i}")
        a.adds_i(1, V["x"] - 0xFF)
        a.bl("BLIT")
        a.pop([4])                                     # = the factory tail 0x69000
        a.pop([3])
        a.bx(3)

    a.align4()
    for i, desc in enumerate(descs):
        a.label(f"L_DESC{i}")
        a.word(desc)
    if flag is not None:
        a.label("L_FLAG")
        a.word(flag)
    a.label("IMG")
    return a


def build_cave(at, V, kinds, flag=None):
    """kinds: [(type, rows)] -> (code at `at`, images at V["img"], labels)."""
    types = [t for t, _ in kinds]
    img_at = V["img"]
    blobs, descs, where = b"", [], img_at
    for _, rows in kinds:
        blob, desc = image_blob(where, rows=rows)
        blobs += blob
        descs.append(desc)
        where += len(blob)
    a = cave(at, V, types, descs, flag)
    code = a.assemble()
    lab = {"G": a.labels["G"], "IMG": img_at}
    for i in range(len(kinds)):
        lab[f"D{i}"] = a.labels[f"D{i}"]
        lab[f"DESC{i}"] = descs[i]
    return code, blobs, lab


def kind_rows(style=STYLE_DEFAULT, pngs=None):
    """{kind: rows} of the three images: a PNG given for a kind wins over the style."""
    if style not in STYLES:
        raise Refused(f"speedcam: style {style} not one of {', '.join(STYLES)}")
    pngs = pngs or {}
    return {k: (png_rows(pngs[k]) if pngs.get(k) else camera_image(shapes=STYLES[style][k]))
            for k in ("cam", "sec", "secin")}


def patch(data, version, cam=CAM_DEFAULT, sec=SEC_DEFAULT, secin=SECIN_DEFAULT,
          style=STYLE_DEFAULT, pngs=None, flag=None):
    """sec / secin None: that kind is not drawn (a stock-like hidden box for it).
    flag: address of an on/off byte owned by another patch (e.g. your own menu row); 0 there = the
    stock gate result, so the box stays hidden. None = signs always on."""
    if version not in VERSIONS:
        raise Refused(f"speedcam: version {version} not supported")
    if cam is None:
        raise Refused("speedcam: the camera type is required")
    named = [("cam", cam), ("sec", sec), ("secin", secin)]
    named = [(k, t) for k, t in named if t is not None]
    for k, t in named:
        if t not in CAM_RANGE:
            raise Refused(f"speedcam: {k} type 0x{t:02X} outside 0x{CAM_RANGE[0]:02X}..0x{CAM_RANGE[-1]:02X}")
    ts = [t for _, t in named]
    if len(set(ts)) != len(ts):
        raise Refused("speedcam: two kinds share one type: " + ", ".join(f"{k} 0x{t:02X}" for k, t in named))
    if secin is not None and sec is None:
        raise Refused("speedcam: an inside-section type needs the section type")
    rows = kind_rows(style, pngs)
    V = VERSIONS[version]
    d = bytearray(data)
    if V["part"].encode() not in d:
        raise Refused(f"speedcam: part number {V['part']} not in the image")

    G = V["gate"]
    expect(d, V["gate_fn"], bytes.fromhex("b5f0"), "gate function: push {r4-r7,lr}")
    expect(d, G, bytes.fromhex("1c0b 3b15 2b0b d303 2925 d90b".replace(" ", "")),
           "gate: adds r3,r1,#0 ; subs r3,#0x15 ; cmp r3,#0xb ; blo ; cmp r1,#0x25 ; bls")
    entries = [V["dtab"] + (t - 3) * 4 for t in ts]
    for t, e in zip(ts, entries):
        if u32(d, e) != V["dnone"]:
            raise Refused(f"drawer table word for 0x{t:02X} @0x{e:06X} is 0x{u32(d, e):08X}")
    expect(d, V["dnone"] & ~1, bytes.fromhex("4770"), "empty drawer: bx lr")
    expect(d, V["sample"], bytes.fromhex("b510 2224 21ff 4828 314f".replace(" ", ""))
           + bl_bytes(V["sample"] + 10, V["blit"]) + bytes.fromhex("e643"), "factory single-image drawer")
    expect(d, V["blit"], bytes.fromhex("b5102800d001"), "image routine")
    expect(d, V["drawer_tail"], bytes.fromhex("bc10bc084718"), "drawer tail")

    at = V["cave"]
    code, blobs, lab = build_cave(at, V, [(t, rows[k]) for k, t in named], flag)
    room = V["cave_end"] - at
    if len(code) > room:
        raise Refused(f"speedcam cave {len(code)} B > {room}")
    img_room = V["img_end"] - V["img"]
    if len(blobs) > img_room:
        raise Refused(f"speedcam images {len(blobs)} B > {img_room}")
    expect(d, at, bytes([V["cave_fill"]]) * room, "speedcam cave")
    expect(d, V["img"], bytes([V["cave_fill"]]) * img_room, "speedcam image area")
    d[at - BASE:at - BASE + len(code)] = code
    d[V["img"] - BASE:V["img"] - BASE + len(blobs)] = blobs
    d[G - BASE:G - BASE + 4] = bl_bytes(G, lab["G"])
    for i, e in enumerate(entries):
        d[e - BASE:e + 4 - BASE] = struct.pack(">I", lab[f"D{i}"] | 1)
    rep = dict(cave=(at, len(code)), room=room, images=(V["img"], len(blobs), img_room), cam=cam, sec=sec, secin=secin, style=style,
               labels=lab, entries=dict(zip((k for k, _ in named), entries)))
    rep["entry"] = rep["entries"]["cam"]               # the names of the two-kind version
    if sec is not None:
        rep["entry2"] = rep["entries"]["sec"]
    return bytes(d), rep


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Speed-camera warning in the navigation box")
    ap.add_argument("--app", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", choices=tuple(VERSIONS), default="15.07")
    ap.add_argument("--cam", type=lambda s: int(s, 0), default=CAM_DEFAULT,
                    help="manoeuvre type of the camera warning (0x15..0x1F, default 0x1C)")
    ap.add_argument("--sec", type=lambda s: int(s, 0), default=SEC_DEFAULT,
                    help="manoeuvre type of an average speed section start (0x15..0x1F, "
                         "default 0x1D)")
    ap.add_argument("--secin", type=lambda s: int(s, 0), default=SECIN_DEFAULT,
                    help="manoeuvre type of the reminder inside a section (0x15..0x1F, default 0x1E)")
    ap.add_argument("--no-sec", action="store_true", help="draw the camera only (sections stay hidden)")
    ap.add_argument("--no-secin", action="store_true", help="no reminder image inside a section")
    ap.add_argument("--style", choices=tuple(STYLES), default=STYLE_DEFAULT,
                    help="board: blue boards with a white camera for all three kinds (default); "
                         "ring: red rings with a white inside and a black camera")
    for k in ("cam", "sec", "secin"):
        ap.add_argument(f"--{k}-png", help=f"own {IMG_W} x {IMG_H} PNG for the {k} image "
                                           "(alpha < 128 = transparent; at most 255 colours)")
    ap.add_argument("--png", help="also write the images side by side as PNG here (needs Pillow)")
    a = ap.parse_args()
    sec = None if a.no_sec else a.sec
    secin = None if (a.no_sec or a.no_secin) else a.secin
    pngs = {"cam": a.cam_png, "sec": a.sec_png, "secin": a.secin_png}
    try:
        out, rep = patch(open(a.app, "rb").read(), a.version, a.cam, sec, secin, a.style, pngs)
    except Refused as e:
        sys.exit(f"REFUSED: {e}")
    open(a.out, "wb").write(out)
    if a.png:
        from PIL import Image
        rows = kind_rows(a.style, pngs)
        kinds = [k for k in ("cam", "sec", "secin") if rep[k] is not None]
        im = Image.new("RGB", (len(kinds) * (IMG_W + 4), IMG_H), (40, 44, 52))
        for i, k in enumerate(kinds):
            for y, row in enumerate(rows[k]):
                for x, c in enumerate(row):
                    if c is not None:
                        im.putpixel((x + i * (IMG_W + 4), y), c)
        im.resize((im.width * 4, IMG_H * 4), Image.NEAREST).save(a.png)
    print(f"cave 0x{rep['cave'][0]:06X} ({rep['cave'][1]} of {rep['room']} B), images 0x{rep['images'][0]:06X} "
          f"({rep['images'][1]} of {rep['images'][2]} B), style {rep['style']}, "
          + ", ".join(f"{k} type 0x{rep[k]:02X} drawer word @0x{e:06X}" for k, e in rep["entries"].items()))


if __name__ == "__main__":
    main()
