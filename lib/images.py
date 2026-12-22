"""images.py - the cluster's run-length image format (used by the light pack and the camera signs).

  descriptor 20 B   w, h, stride(=w), bpp(=0) : u16 ; src, hdr, 0x00005638 : u32
  hdr 12 B          count : u32, 0x01000000, map : u32
  map count x 4 B   [00][B][G][R] per index - TRUE COLOUR. The firmware picks the nearest colour
                    of the active palette when it draws, so the result follows the colour theme.
                    Index 0 = transparent. Every other index is OPAQUE, there is no blending.
  src               RLE: FILL (count 1..254, value), LITERAL (0, len, bytes)

Draw one with the factory blit(desc, x, y) - 0x40194 on 14.12, 0x3FF0C on 15.07.
"""
import struct

FLAG = 0x00005638
TRANSPARENT = (0xFF, 0x00, 0xFF)      # index 0, RGB
MAX_RUN = 254


class PackError(ValueError):
    pass


class Img:
    """One image: w x h index pixels + a palette of (r, g, b); index 0 is transparent."""

    def __init__(self, w, h, px, colours):
        if len(px) != w * h:
            raise PackError(f"{w}x{h}: {len(px)} pixels")
        if not 1 <= len(colours) <= 256:
            raise PackError(f"{len(colours)} colours (1..256)")
        self.w, self.h, self.px, self.colours = w, h, bytearray(px), [tuple(c) for c in colours]

    def get(self, x, y):
        """RGB at (x, y) or None when transparent."""
        i = self.px[y * self.w + x]
        return None if i == 0 else self.colours[i]

    def rgba(self):
        """rows of (r, g, b) or None - convenient for editing in RGB."""
        return [[self.get(x, y) for x in range(self.w)] for y in range(self.h)]

    @classmethod
    def from_rgb(cls, rows):
        """Build from rows of (r, g, b) / None. At most 255 distinct colours."""
        h, w = len(rows), len(rows[0])
        colours, index, px = [TRANSPARENT], {}, bytearray()
        for row in rows:
            if len(row) != w:
                raise PackError("ragged rows")
            for c in row:
                if c is None:
                    px.append(0)
                    continue
                c = tuple(int(v) & 0xFF for v in c)
                if c not in index:
                    if len(colours) == 256:
                        raise PackError("more than 255 colours in one image")
                    index[c] = len(colours)
                    colours.append(c)
                px.append(index[c])
        return cls(w, h, px, colours)


def decode_rle(buf, off, n):
    out = bytearray()
    while len(out) < n:
        c = buf[off]
        if c:
            out += bytes([buf[off + 1]]) * c
            off += 2
        else:
            ln = buf[off + 1]
            out += buf[off + 2:off + 2 + ln]
            off += 2 + ln
    return bytes(out[:n])


def encode_rle(px):
    """Minimal RLE (dynamic programme over the two tokens)."""
    px = bytes(px)
    n = len(px)
    run = [1] * n
    for i in range(n - 2, -1, -1):
        if px[i] == px[i + 1]:
            run[i] = run[i + 1] + 1
    dp, ch = [0] * (n + 1), [None] * n
    for i in range(n - 1, -1, -1):
        r = min(MAX_RUN, run[i])
        best, bc = 2 + dp[i + r], ("F", r)
        ln = 0
        while i + ln < n and ln < 255:
            ln += 1
            c = 2 + ln + dp[i + ln]
            if c < best:
                best, bc = c, ("L", ln)
            if i + ln < n and run[i + ln] >= 5:
                break
        dp[i], ch[i] = best, bc
    out, i = bytearray(), 0
    while i < n:
        k, ln = ch[i]
        if k == "F":
            out += bytes((ln, px[i]))
        else:
            out += bytes((0, ln)) + px[i:i + ln]
        i += ln
    if decode_rle(bytes(out), 0, n) != px:
        raise PackError("RLE round trip failed")
    return bytes(out)


def shared_map(images):
    """One colour list for all `images`, transparent first."""
    cols = [TRANSPARENT]
    for im in images:
        for c in im.colours[1:]:
            if c == TRANSPARENT:
                raise PackError("opaque FF00FF would become transparent, use FE00FE")
            if c not in cols:
                cols.append(c)
    return cols


def pack_shared(images, where):
    """{name: Img} -> (bytes at `where`, {name: descriptor}, colour header address, colours): all
    images use one colour map. Every pixel keeps its colour."""
    cols = shared_map(images.values())
    if len(cols) > 256:
        raise PackError(f"{len(cols)} colours over all images, at most 256")
    index = {c: i for i, c in enumerate(cols)}
    out, descs = bytearray(), {}
    for (r, g, b) in cols:
        out += bytes((0, b, g, r))
    hdr = where + len(out)
    out += struct.pack(">III", len(cols), 0x01000000, where)
    for name, im in images.items():
        src = where + len(out)
        out += encode_rle(bytes(0 if v == 0 else index[im.colours[v]] for v in im.px))
        while len(out) % 4:
            out.append(0xEF)
        descs[name] = where + len(out)
        out += struct.pack(">HHHHIII", im.w, im.h, im.w, 0, src, hdr, FLAG)
    return bytes(out), descs, hdr, len(cols)


def pack_image(im, where):
    """-> (bytes to place at `where` (4-aligned), address of the descriptor)."""
    out = bytearray()
    for (r, g, b) in im.colours:
        out += bytes((0, b, g, r))
    hdr = where + len(out)
    out += struct.pack(">III", len(im.colours), 0x01000000, where)
    src = where + len(out)
    out += encode_rle(im.px)
    while len(out) % 4:
        out.append(0xEF)
    desc = where + len(out)
    out += struct.pack(">HHHHIII", im.w, im.h, im.w, 0, src, hdr, FLAG)
    return bytes(out), desc
