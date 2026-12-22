#!/usr/bin/env python3
"""build.py - put the chosen mods into YOUR application VBF and write a flashable VBF.

    python build.py --vbf YOUR_APP.vbf --out new.vbf --theme themes/onyx/theme.json \\
                    --light-pack --speedcam --cd-text

Accepted: application 14.12 (CS7T-14C026-CD) or 15.07 (CS7T-14C026-CG), factory or already
modified. Every mod checks the bytes it replaces and refuses the image when they differ.

The firmware adds up its own flash in the background and expects 0. A changed image breaks that
sum: the cluster then logs U3000 and the car can report "ACC not available". The last step here
writes one balancing word, so the sum is 0 again. Never flash an image without that step.
"""
import argparse
import hashlib
import os
import re
import struct
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
for p in ("lib", "themes", "light-pack", "speedcam-alerts", "cd-text-21"):
    sys.path.insert(0, os.path.join(ROOT, p))
import vbf          # noqa: E402
import add_theme    # noqa: E402
import light_pack   # noqa: E402
import speedcam     # noqa: E402
import cd_text      # noqa: E402
import images       # noqa: E402

BASE, SIZE = 0x5000, 0xFB000
BALANCE = 0x0F0FFC                     # free 0xEF word that takes the balancing value
SELFTEST = {                           # (summing loop, its first bytes)
    "14.12": (0x2190C, "b4304d3a686a1e5403e02101"),
    "15.07": (0x219B0, "b4304d3a686a1e5403e02101"),
}
SWITCH_1412 = 0x21900                  # 2800 d101 factory ; 2800 46c0 = self-test switched off


class BuildError(Exception):
    pass


def word_sum(app):
    return sum(struct.unpack(f">{len(app) // 4}I", app)) & 0xFFFFFFFF


def version_of(app):
    v = {m.decode() for m in re.findall(rb"ROM Ver:(\d\d\.\d\d)", app)}
    if len(app) != SIZE or len(v) != 1 or not v <= set(SELFTEST):
        raise BuildError(f"not a 14.12 / 15.07 application image ({len(app)} B, version {sorted(v)})")
    return v.pop()


def balance(before, after, version):
    """-> (image, note). `before` = the image we started from."""
    if version == "14.12" and before[SWITCH_1412 - BASE:SWITCH_1412 - BASE + 4] == bytes.fromhex("280046c0"):
        return after, "flash self-test is switched off in this image, nothing to balance"
    at, sig = SELFTEST[version]
    if before[at - BASE:at - BASE + len(sig) // 2].hex() != sig:
        raise BuildError("the flash self-test routine is not the known one")
    o = BALANCE - BASE
    out = bytearray(after)
    old = struct.unpack(">I", out[o:o + 4])[0]
    note = ""
    if word_sum(before) != 0:
        note = " (the input image was NOT balanced, now it is)"
    elif old != 0xEFEFEFEF:
        note = " (the word was already in use as a balancing word)"
    if old != 0xEFEFEFEF and word_sum(before) != 0:
        raise BuildError(f"0x{BALANCE:06X} is not free filler")
    out[o:o + 4] = struct.pack(">I", (old - word_sum(after)) & 0xFFFFFFFF)
    if word_sum(bytes(out)) != 0:
        raise BuildError("the flash sum does not balance")
    return bytes(out), f"flash self-test sum = 0{note}"


def build(app, themes=(), light=False, png_dir=None, fast=True, cam=False, cam_style="board", cd=False, log=print):
    ver = version_of(app)
    log(f"application {ver}, sha256 {hashlib.sha256(app).hexdigest()[:16]}...")
    out = app
    for t in themes:
        out, r = add_theme.patch(out, ver, add_theme.load_theme(t))
        log(f"  theme       row {r['row'] + 1} of {r['rows']} ({t})")
    if light:
        out, r = light_pack.patch(out, ver, png_dir, fast)
        log(f"  light pack  images {r['images'][1]} B, fast flash {'on' if fast else 'off'}")
    if cam:
        out, r = speedcam.patch(out, ver, style=cam_style)
        log("  speedcam    record types 0x1C, 0x1D, 0x1E")
    if cd:
        out, r = cd_text.patch(out, ver)
        log(f"  cd-text     {r['maxc']} characters")
    if out == app:
        raise BuildError("no mod chosen")
    out, note = balance(app, out, ver)
    log(f"  {note}")
    return out


def main():
    ap = argparse.ArgumentParser(description="Build a modified Convers+ application VBF")
    ap.add_argument("--vbf", required=True, help="your application VBF")
    ap.add_argument("--out", required=True, help="the VBF to write")
    ap.add_argument("--bin", help="also write the raw application")
    ap.add_argument("--theme", action="append", default=[], metavar="JSON",
                    help="add a colour theme; may be given more than once")
    ap.add_argument("--light-pack", action="store_true")
    ap.add_argument("--light-png-dir", help="your own light-pack images")
    ap.add_argument("--no-fast-flash", action="store_true",
                    help="light pack without the instant flash-to-pass (for heavily modified images)")
    ap.add_argument("--speedcam", action="store_true")
    ap.add_argument("--speedcam-style", choices=("board", "ring"), default="board")
    ap.add_argument("--cd-text", action="store_true")
    a = ap.parse_args()
    if os.path.abspath(a.vbf) == os.path.abspath(a.out):
        sys.exit("--out must not overwrite the input")
    v = vbf.Vbf(a.vbf)
    if v.check():
        sys.exit("input VBF is damaged: " + "; ".join(v.check()))
    if v.addr != BASE:
        sys.exit(f"not an application VBF (block at 0x{v.addr:X})")
    try:
        out = build(bytes(v.payload), a.theme, a.light_pack, a.light_png_dir,
                    not a.no_fast_flash, a.speedcam, a.speedcam_style, a.cd_text)
    except (BuildError, add_theme.Refused, light_pack.Refused, speedcam.Refused, cd_text.Refused,
            images.PackError) as e:
        sys.exit(f"REFUSED: {e}")
    if a.bin:
        open(a.bin, "wb").write(out)
    vbf.build(a.vbf, out, a.out)
    chk = vbf.Vbf(a.out)
    if chk.check() or bytes(chk.payload) != out:
        sys.exit("the written VBF does not read back")
    print(f"wrote {a.out}\napplication sha256 {hashlib.sha256(out).hexdigest()}")


if __name__ == "__main__":
    main()
