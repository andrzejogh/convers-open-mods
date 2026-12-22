"""guard_band.py - RAM for the mods, taken from the lower end of the stack guard band.

At start the firmware zeroes .bss up to the band and fills the band with 0xEF; a checker watches
it. Moving the band's lower bound up (one value in three literal words) hands the bytes below it to
the mods: they are zeroed on every start and the checker still covers the rest.

Every user has a FIXED place, so its code does not depend on which other mods are built in:

  0x4000B038  160 B  CD / MP3 text
  0x4000B100  256 B  light pack: colour tables
  0x4000B200   12 B  light pack: fast flash state
"""
import struct

BASE = 0x5000
LITERALS = (0x54E0, 0x54E4, 0x152FC)   # .bss end, band fill start, band check start
FACTORY = {"14.12": 0x4000B008, "15.07": 0x4000B038}
CD_TEXT_END, LIGHT_PACK_END = 0x4000B0D8, 0x4000B210


def raise_to(d, version, end):
    """Move the bound of image `d` (bytearray) up to `end`, never down. Raises ValueError."""
    now = {struct.unpack(">I", d[a - BASE:a - BASE + 4])[0] for a in LITERALS}
    known = (FACTORY[version], CD_TEXT_END, LIGHT_PACK_END)
    if len(now) != 1 or not now <= set(known):
        raise ValueError("stack guard band: another mod already moved it ("
                         + ", ".join(f"0x{v:08X}" for v in sorted(now)) + ")")
    cur = now.pop()
    if cur == FACTORY[version] and d.count(struct.pack(">I", cur)) != len(LITERALS):
        raise ValueError(f"stack guard band: 0x{cur:08X} is used in more places than expected")
    for a in LITERALS:
        d[a - BASE:a - BASE + 4] = struct.pack(">I", max(cur, end))
