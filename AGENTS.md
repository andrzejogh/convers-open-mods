# Notes for AI agents (and careful humans)

Read this before changing anything. Facts here were measured on the two supported images.

## Hard rules

1. **Never commit or publish firmware**: no `.vbf`, `.bin`, EEPROM dumps, no disassembly listings
   of whole routines, no VINs. The user supplies the image.
2. **Never relax a guard to make a build pass.** Every patch compares the original bytes and
   refuses on a mismatch. A refusal means another version or another mod in the same place: find
   out which one.
3. **Always balance the flash checksum** (below). `build.py` does it. The single-mod scripts do
   not, so their output is not flashable.
4. **Do not change the warning-lamp colours** (palette entries listed in `themes/README.md`).
5. **Do not claim that something works in a car** if it was only checked off the car.
6. **No identifying data in pictures or examples**: no odometer, VIN, song titles, station or phone
   names. Crop screenshots and use made-up texts.
7. Flashing is the user's decision and action.

## The platform

- MAC7116, ARM7TDMI-S, **big-endian**; application code is mostly THUMB (ARMv4T, no `blx`).
- Application partition: address `0x5000`, length `0xFB000`. `file offset = address - 0x5000`.
- Graphics partition: address `0x30000000`, 2 MiB. Not modified here.
- VBF: text header, then block address, length, payload, CRC-16/CCITT-FALSE; the header's
  `file_checksum` is CRC-32 over the block. See `lib/vbf.py`.

| | 14.12 `CS7T-14C026-CD` | 15.07 `CS7T-14C026-CG` |
|---|---|---|
| draw image `blit(desc, x, y)` | `0x40194` | `0x3FF0C` |
| palette in RAM | `0x40001414` | `0x4000141C` |
| `is_day()` (1 = day) | `0x48198` | `0x47F78` |

**Addresses differ between versions, and not by one constant offset.** Each script has a
`VERSIONS` table; look there first.

## Flash checksum: the mistake that costs the most time

The firmware adds up `0x000000..0x0FFFFF` as big-endian 32-bit words in the background and expects
**0**. If it is not 0, the cluster stores **U3000** and the car can report **"ACC not available"**
a few seconds after start. Everything else looks fine, so the cause is hard to guess.

`build.py` writes a balancing word at `0x0F0FFC`. The factory application alone adds up to 0, which
is also a quick test that an image is untouched or correctly balanced. Some modified 14.12 images
have the check switched off (`46c0` instead of `d101` at `0x21902`); they need no word.

## Memory map

Free space in both factory images is `0xEF` filler; scripts check that it still is.

| Flash | Used by |
|---|---|
| `0x0E4000..0x0EC000` | light pack images |
| `0x0EC000..0x0ED000` | speed-camera signs |
| `0x0F0FFC` | balancing word |
| `0x0F1000..0x0F2000` | light pack code |
| `0x0F2000..0x0F5000` | colour themes, about 2.9 KB each |
| `0x0F5000..0x0F5400` | left free: used by convers-gauge-sweep |
| `0x0F5400..0x0F5600` | CD text |
| `0x0F5600..0x0F6000` | speed-camera code |

| RAM | |
|---|---|
| `.data` | copied from flash on every restart, so a changed value is lost |
| `.bss` | zeroed on every restart; **there is no byte in it known to be safe to borrow** |
| guard band, from `0x4000B008` (14.12) / `0x4000B038` (15.07) to `0x4000B7F0` | filled with `0xEF` and checked by the firmware. Mods get RAM by moving the band's lower bound, which sits in three literals: `0x54E0`, `0x54E4`, `0x152FC`. Use `lib/guard_band.py` for it |
| `0x4000B038`, 160 bytes | CD text |
| `0x4000B100`, 256 bytes and `0x4000B200`, 12 bytes | light pack, instant flash |

The cluster restarts several times per ignition cycle. Do not rely on RAM contents.

## Working method

1. Add or change one mod, then build with `build.py`.
2. Check that only the intended bytes differ from the input.
3. Read the changed code back from the finished image and check it once more before flashing.
4. State in the README what was tested, on which version, and what was not.

Data-only contributions are the easiest: a new theme is a `theme.json`, a new light pack is a set
of PNGs. Neither needs new code.
