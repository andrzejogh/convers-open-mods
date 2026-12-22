"""fast_flash.py - makes a flash of the high beams appear at once (used by light_pack.py).

The plain light pack is drawn when the firmware gets round to the car picture, and the firmware
matches every colour of an image to the palette each time. A quick flash then shows late or not at
all. Four additions:

  CACHE    all images share one colour map; its colour -> palette table is kept in RAM for the last
           two palettes (day and night), so drawing costs no colour matching
  PREWARM  the table is computed as soon as the palette has been stable for a few frames, so the
           first flash is not the slow one
  FAST     a high beam that the light pack has not drawn yet is drawn at the start or the end of
           the current frame - but only if the picture in front of the car is still exactly what
           the light pack left there (a hash), so a menu or a message is never painted over
  LATCH    the CAN decoder remembers a high beam until it has been drawn once, so a flash shorter
           than a frame is shown too

RAM: 268 bytes from the stack guard band (lib/guard_band.py).
"""
from thumb import EQ, NE

CACHE, SLOT = 0x4000B100, 0x80         # two slots: [palette signature][table]
MAX_COLOURS = SLOT - 4
STATE = 0x4000B200                     # +0 latch, +1 drawn, +2 stable frames, +4 signature, +8 hash
LATCH, SEEN, STABLE, SIG, HASH = 0, 1, 2, 4, 8
STABLE_FRAMES = 8
COMPOSE, SCANOUT = 0x20217700, 0x20200000   # the frame being drawn / the frame on the panel
W, H = 400, 240
CLIP_X = 0x5C                          # the fast path stays left of this column: images with a
                                       # digital speed draw it there, on top of the lights

VERSIONS = {
    "14.12": dict(map_site=0x1796E, map_fn=0x400EE, frame_site=0x3A1BA, frame_next=0x51972,
                  frame_pump=0x3E860, hb_site=0x2D716, set_colour=0x40A42, gfx=0x40006048,
                  palette=0x40001414),
    "15.07": dict(map_site=0x1796E, map_fn=0x3FE66, frame_site=0x39F32, frame_next=0x51772,
                  frame_pump=0x3E5D8, hb_site=0x2D20E, set_colour=0x407BA, gfx=0x40006050,
                  palette=0x4000141C),
}


def rows(x, y, w, h):
    """(address of row y, halfwords per row) of a box in the composed frame. The frame is stored
    rotated by 180 degrees; the next row sits 400 B lower."""
    last = W * H - 1
    lo, hi = last - (y * W + x + w - 1), last - (y * W + x)
    lo, hi = lo & ~1, hi | 1
    return COMPOSE + lo, (hi + 1 - lo) // 2


def pool(a, name, words):
    a.align4()
    for k, v in words:
        a.label(f"{name}_{k}")
        a.word(v)


def emit(a, F, V, header, colours, xy, wh):
    """Append the routines. Uses the labels FSEL (r0 = front image or 0) and BLIT."""
    eors = lambda rd, rm: a._alu(0x4040, "eors", rd, rm)      # noqa: E731
    a.labels.update(MAP_FN=F["map_fn"], PUMP=F["frame_pump"], NEXT=F["frame_next"])
    x, y = xy
    w, h = wh
    s0, n = rows(x, y, min(w, CLIP_X - x), h)                 # hash: without the speed digits
    s1, n1 = rows(x, y, w, h)                                 # copy: the whole front image

    # HB(r3 = lamp block) -> r1 = high beam or latched flash; takes the latch, notes it as drawn
    a.label("HB")
    a.ldrb(1, 3, 1)
    a.ldr_pc(2, "A_STATE")
    a.ldrb(0, 2, LATCH)
    a.orrs(1, 0)
    a.movs_i(0, 0)
    a.strb(0, 2, LATCH)
    a.strb(1, 2, SEEN)
    a.bx(14)

    # SIGN() -> r2 = signature of the active palette, odd (an empty slot is 0)
    a.label("SIGN")
    a.push([4, 5], lr=True)
    a.ldr_pc(1, "A_PALETTE")
    a.movs_i(2, 0)
    a.movs_i(3, 0xFF)
    a.adds_i(3, 1)
    a.label("S_LOOP")
    a.ldr(4, 1, 0)
    a.adds_i(1, 4)
    a.lsls(5, 2, 5)
    a.adds_rrr(2, 2, 5)
    eors(2, 4)
    a.subs_i(3, 1)
    a.bcc(NE, "S_LOOP")
    a.movs_i(4, 1)
    a.orrs(2, 4)
    a.pop([4, 5], pc=True)

    # MAPC(r0 = colour header) -> r0 = table: in place of the image decoder's `bl map_fn`
    a.label("MAPC")
    a.push([4, 5, 6, 7], lr=True)
    a.ldr_pc(1, "A_HEADER")
    a.cmp_rr(0, 1)
    a.bcc(NE, "C_FACTORY")                # not a light-pack image
    a.mov_rr(7, 0)
    a.bl("SIGN")
    a.ldr_pc(6, "A_CACHE")
    a.mov_rr(5, 6)
    a.adds_i(5, SLOT)
    a.ldr(4, 6, 0)
    a.cmp_rr(4, 2)
    a.bcc(EQ, "C_SLOT0")
    a.ldr(4, 5, 0)
    a.cmp_rr(4, 2)
    a.bcc(EQ, "C_SLOT1")
    a.movs_i(3, SLOT)
    a.label("C_MOVE")                     # miss: slot 0 becomes slot 1
    a.subs_i(3, 1)
    a.ldrb_r(4, 6, 3)
    a.strb_r(4, 5, 3)
    a.cmp_i(3, 0)
    a.bcc(NE, "C_MOVE")
    a.mov_rr(0, 7)
    a.mov_rr(7, 2)
    a.bl("MAP_FN")
    a.cmp_i(0, 0)
    a.bcc(EQ, "C_OUT")
    a.mov_rr(5, 6)
    a.adds_i(5, 4)
    a.movs_i(3, colours)
    a.label("C_COPY")
    a.subs_i(3, 1)
    a.ldrb_r(4, 0, 3)
    a.strb_r(4, 5, 3)
    a.cmp_i(3, 0)
    a.bcc(NE, "C_COPY")
    a.str(7, 6, 0)
    a.label("C_SLOT0")
    a.mov_rr(5, 6)
    a.label("C_SLOT1")
    a.mov_rr(0, 5)
    a.adds_i(0, 4)
    a.b("C_OUT")
    a.label("C_FACTORY")
    a.bl("MAP_FN")
    a.label("C_OUT")
    a.pop([4, 5, 6, 7], pc=True)

    # LATCH_HB: in the CAN decoder (interrupts off), r1 = data; r2 = high-beam bit, latch a 1.
    # Keeps everything but r2 and the flags, like the two instructions it replaces.
    a.label("LATCH_HB")
    a.lsls(2, 1, 29)
    a.lsrs(2, 2, 31)
    a.bcc(EQ, "L_OUT")
    a.push([0])
    a.ldr_pc(0, "A_STATE")
    a.strb(2, 0, LATCH)
    a.pop([0])
    a.label("L_OUT")
    a.bx(14)
    pool(a, "A", (("STATE", STATE), ("PALETTE", F["palette"]), ("HEADER", header), ("CACHE", CACHE)))

    # HASHF() -> r0 = hash of the front picture in the composed frame
    a.label("HASHF")
    a.push([4, 5, 6, 7], lr=True)
    a.ldr_pc(0, "B_S0")
    a.ldr_pc(7, "B_W")
    a.movs_i(3, h)
    a.movs_i(2, 0)
    a.label("H_ROW")
    a.mov_rr(4, 0)
    a.movs_i(1, n)
    a.label("H_WORD")
    a.ldrh(5, 4, 0)
    a.adds_i(4, 2)
    a.lsls(6, 2, 5)
    a.adds_rrr(2, 2, 6)
    eors(2, 5)
    a.subs_i(1, 1)
    a.bcc(NE, "H_WORD")
    a.subs_rrr(0, 0, 7)
    a.subs_i(3, 1)
    a.bcc(NE, "H_ROW")
    a.mov_rr(0, 2)
    a.pop([4, 5, 6, 7], pc=True)

    a.label("SAVEHASH")                   # the light pack calls it when it has finished
    a.push([], lr=True)
    a.bl("HASHF")
    a.ldr_pc(1, "B_STATE")
    a.str(0, 1, HASH)
    a.pop([], pc=True)

    # TRY(r0 = 1: also copy to the panel's frame)
    a.label("TRY")
    a.push([4, 5, 6, 7], lr=True)
    a.mov_rr(7, 0)
    a.ldr_pc(3, "B_BLK")
    a.ldrb(1, 3, 1)
    a.ldr_pc(4, "B_STATE")
    a.ldrb(0, 4, LATCH)
    a.orrs(1, 0)
    a.bcc(EQ, "T_OUT")                    # no high beam
    a.ldrb(0, 4, SEEN)
    a.cmp_i(0, 0)
    a.bcc(NE, "T_OUT")                    # already drawn
    a.bl("HASHF")
    a.ldr(1, 4, HASH)
    a.cmp_rr(0, 1)
    a.bcc(NE, "T_OUT")                    # something else was drawn there since
    a.ldr_pc(4, "B_GFX")                  # clip: left, top | right, bottom
    a.ldr(5, 4, 4)
    a.ldr(6, 4, 8)
    a.movs_i(0, 0)
    a.str(0, 4, 4)
    a.ldr_pc(0, "B_CLIP")
    a.str(0, 4, 8)
    a.bl("FSEL")
    a.cmp_i(0, 0)
    a.bcc(EQ, "T_CLIP")
    a.movs_i(1, x)
    a.movs_i(2, y)
    a.bl("BLIT")
    a.ldr_pc(1, "B_STATE")                # the light pack draws it once more even if the bit is
    a.movs_i(0, 1)                        # gone by then
    a.strb(0, 1, LATCH)
    a.label("T_CLIP")
    a.str(5, 4, 4)
    a.str(6, 4, 8)
    a.cmp_i(7, 0)
    a.bcc(EQ, "T_OUT")
    a.ldr_pc(0, "B_S1")                   # composed frame -> panel, the front picture only
    a.ldr_pc(5, "B_DELTA")
    a.ldr_pc(6, "B_W")
    a.movs_i(3, h)
    a.label("T_ROW")
    a.mov_rr(1, 0)
    a.movs_i(2, n1)
    a.label("T_WORD")
    a.ldrh(4, 1, 0)
    a._rrr(0x5200, "strh", 4, 1, 5)       # strh r4,[r1,r5]
    a.adds_i(1, 2)
    a.subs_i(2, 1)
    a.bcc(NE, "T_WORD")
    a.subs_rrr(0, 0, 6)
    a.subs_i(3, 1)
    a.bcc(NE, "T_ROW")
    a.label("T_OUT")
    a.pop([4, 5, 6, 7], pc=True)

    # HOOK_START: the frame loop's `bl pump`
    a.label("HOOK_START")
    a.push([0, 1, 2, 3, 4], lr=True)
    a.movs_i(0, 1)
    a.bl("TRY")
    a.pop([0, 1, 2, 3])
    a.bl("PUMP")
    a.pop([4], pc=True)

    # HOOK_END: the frame loop's `bl frame_next`, before the frame goes to the panel
    a.label("HOOK_END")
    a.push([4], lr=True)
    a.bl("SIGN")
    a.ldr_pc(4, "B_STATE")
    a.ldr(1, 4, SIG)
    a.cmp_rr(1, 2)
    a.bcc(EQ, "E_SAME")
    a.str(2, 4, SIG)                      # the palette changed: count again
    a.movs_i(0, 0)
    a.strb(0, 4, STABLE)
    a.b("E_TRY")
    a.label("E_SAME")
    a.ldrb(0, 4, STABLE)
    a.cmp_i(0, STABLE_FRAMES)
    a.bcc(EQ, "E_TRY")
    a.adds_i(0, 1)
    a.strb(0, 4, STABLE)
    a.cmp_i(0, STABLE_FRAMES)
    a.bcc(NE, "E_TRY")
    a.ldr_pc(0, "B_HEADER")
    a.bl("MAPC")
    a.label("E_TRY")
    a.movs_i(0, 0)
    a.bl("TRY")
    a.bl("NEXT")
    a.pop([4], pc=True)
    pool(a, "B", (("S0", s0), ("S1", s1), ("W", W), ("STATE", STATE), ("BLK", V["blk"]),
                  ("GFX", F["gfx"]), ("CLIP", ((CLIP_X - 1) << 16) | (H - 1)),
                  ("DELTA", (SCANOUT - COMPOSE) & 0xFFFFFFFF), ("HEADER", header)))
