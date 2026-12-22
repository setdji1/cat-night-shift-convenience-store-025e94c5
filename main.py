#!/usr/bin/env python3
"""One Image: A Cat Working the Night Shift at a Convenience Store.

Pure Python standard library. Draws a sleepy orange cat in a tiny uniform
working the till at 3 a.m. -- paw on the scanner, coffee in the other paw,
a tiny mouse customer paying with a coin -- into a 1024x1024 PNG at
/output/entry.png, with a hand-written PNG encoder (zlib + struct) and
geometric shapes on a supersampled pixel buffer. No Pillow, no network.
"""
import math
import os
import random
import struct
import zlib

W = H = 1024
SS = 2
SW, SH = W * SS, H * SS
buf = bytearray(SW * SH * 3)


def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def mix(a, b, t):
    return tuple(clamp(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _span(y, x0, x1, col, alpha=1.0):
    if y < 0 or y >= SH:
        return
    x0 = max(0, int(x0)); x1 = min(SW - 1, int(x1))
    if x1 < x0:
        return
    base = y * SW * 3
    if alpha >= 0.999:
        buf[base + x0 * 3: base + (x1 + 1) * 3] = bytes(col) * (x1 - x0 + 1)
    else:
        ia = 1.0 - alpha
        for x in range(x0, x1 + 1):
            i = base + x * 3
            buf[i] = clamp(buf[i] * ia + col[0] * alpha)
            buf[i + 1] = clamp(buf[i + 1] * ia + col[1] * alpha)
            buf[i + 2] = clamp(buf[i + 2] * ia + col[2] * alpha)


def rect(x, y, w, h, col, alpha=1.0):
    for yy in range(int(y * SS), int((y + h) * SS)):
        _span(yy, x * SS, (x + w) * SS - 1, col, alpha)


def ellipse(cx, cy, rx, ry, col, alpha=1.0):
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        t = ((yy / SS) - cy) / ry
        if abs(t) >= 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        _span(yy, (cx - dx) * SS, (cx + dx) * SS - 1, col, alpha)


def circle(cx, cy, r, col, alpha=1.0):
    ellipse(cx, cy, r, r, col, alpha)


def rrect(x, y, w, h, r, col, alpha=1.0):
    rect(x + r, y, w - 2 * r, h, col, alpha)
    rect(x, y + r, w, h - 2 * r, col, alpha)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                   (x + r, y + h - r), (x + w - r, y + h - r)):
        circle(cx, cy, r, col, alpha)


def poly(pts, col, alpha=1.0):
    ys = [p[1] for p in pts]
    for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
        y = yy / SS
        xs = []
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(yy, xs[i] * SS, xs[i + 1] * SS - 1, col, alpha)


def line(x1, y1, x2, y2, w, col, alpha=1.0):
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(1, int(dist / 2))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, w / 2, col, alpha)


def arc(cx, cy, r, a0, a1, w, col, alpha=1.0):
    steps = max(8, int(abs(a1 - a0) * r / 3))
    px = py = None
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        if px is not None:
            line(px, py, x, y, w, col, alpha)
        px, py = x, y


# Tiny 5x7 bitmap font, just enough for signage.
FONT = {
    'A': ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    'C': ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    'E': ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    'H': ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    'I': ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    'M': ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    'N': ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    'O': ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    'P': ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    'S': ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    'Z': ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    '0': ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    '1': ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    '2': ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    '3': ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    '4': ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    '.': ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    ' ': ["00000"] * 7,
}


def text(s, cx, y, scale, col, alpha=1.0):
    width = len(s) * 6 * scale - scale
    x = cx - width / 2
    for ch in s:
        glyph = FONT.get(ch, FONT[' '])
        for row, bits in enumerate(glyph):
            for c, bit in enumerate(bits):
                if bit == '1':
                    rect(x + c * scale, y + row * scale, scale, scale, col, alpha)
        x += 6 * scale


# Palette
NAVY = (24, 34, 66)
WALL_TOP = (38, 62, 92)
WALL_BOT = (58, 96, 110)
CREAM = (255, 243, 214)
ORANGE = (245, 158, 66)
ORANGE_D = (214, 116, 40)
ORANGE_L = (255, 190, 110)
PINK = (255, 150, 160)
TEAL = (22, 140, 140)
TEAL_D = (14, 96, 104)
TEAL_L = (64, 190, 178)
INK = (38, 32, 40)
WHITE = (252, 250, 244)
RED = (232, 64, 64)
YELLOW = (255, 205, 72)


def draw():
    rng = random.Random(3)
    # --- store interior: wall gradient + floor ---
    for y in range(H):
        rect(0, y, W, 1, mix(WALL_TOP, WALL_BOT, y / H))
    rect(0, 900, W, 124, (44, 66, 84))
    for x in range(-200, 1200, 170):            # floor tile seams
        line(x, 1024, x + 90, 900, 4, (34, 52, 68))
    line(0, 900, 1024, 900, 5, (30, 48, 62))

    # warm pool of light behind the cat
    ellipse(505, 470, 360, 330, (255, 214, 140), 0.20)
    ellipse(505, 470, 260, 240, (255, 224, 160), 0.18)

    # --- window, left: the night outside ---
    rrect(36, 64, 300, 380, 22, (16, 24, 52))
    for _ in range(46):                          # stars
        circle(rng.uniform(56, 316), rng.uniform(84, 300),
               rng.uniform(1.6, 3.4), (255, 246, 200), 0.9)
    circle(262, 140, 40, (255, 238, 170))        # moon
    circle(282, 128, 34, (16, 24, 52))
    for bx, bw, bh in ((52, 62, 120), (122, 48, 86), (178, 70, 140), (256, 66, 100)):
        rect(bx, 444 - bh, bw, bh, (10, 16, 38))  # rooftops
        for _ in range(7):
            rect(rng.uniform(bx + 8, bx + bw - 16), rng.uniform(452 - bh, 424),
                 8, 11, (255, 205, 110), 0.95)
    rrect(36, 64, 300, 380, 22, (0, 0, 0), 0.0)
    line(186, 64, 186, 444, 10, TEAL_D)          # window frame
    line(36, 254, 336, 254, 10, TEAL_D)
    for x0, y0, x1, y1 in ((36, 64, 336, 64), (36, 444, 336, 444),
                           (36, 64, 36, 444), (336, 64, 336, 444)):
        line(x0, y0, x1, y1, 12, TEAL_D)
    # neon OPEN sign in the window
    rrect(78, 330, 216, 78, 16, (30, 16, 48), 0.85)
    for off, a in ((7, 0.25), (0, 0.95)):
        text("OPEN", 186, 346 + off * 0, 7, (255, 110, 170), a)
    arc(120, 300, 26, math.pi * 0.1, math.pi * 0.9, 4, (120, 120, 140))

    # --- shelves of snacks, right ---
    rrect(672, 84, 316, 392, 14, (30, 70, 88))
    packet_cols = [RED, YELLOW, (96, 190, 110), (90, 150, 240),
                   (245, 130, 200), (255, 150, 70), TEAL_L, (170, 120, 240)]
    for row, sy in enumerate((150, 262, 374)):
        for i in range(6):
            px = 690 + i * 49
            col = packet_cols[(row * 3 + i) % len(packet_cols)]
            if (row + i) % 3 == 2:               # can
                rrect(px, sy - 44, 38, 52, 6, col)
                ellipse(px + 19, sy - 44, 19, 6, mix(col, WHITE, 0.45))
                rect(px + 4, sy - 26, 30, 12, WHITE, 0.85)
            elif (row + i) % 3 == 1:             # bottle
                rrect(px + 5, sy - 52, 28, 60, 9, col)
                rect(px + 13, sy - 64, 12, 14, col)
                rect(px + 12, sy - 70, 14, 8, RED)
                rect(px + 9, sy - 30, 20, 16, WHITE, 0.9)
            else:                                # snack packet
                rrect(px, sy - 56, 40, 64, 5, col)
                rect(px, sy - 56, 40, 9, mix(col, INK, 0.25))
                rect(px, sy - 1, 40, 9, mix(col, INK, 0.25))
                circle(px + 20, sy - 24, 11, WHITE, 0.9)
                circle(px + 20, sy - 24, 6, mix(col, WHITE, 0.35))
        rect(680, sy + 8, 300, 12, (196, 220, 224))   # shelf board
        rect(680, sy + 8, 300, 4, WHITE)

    # --- hanging clock: exactly 3 a.m. ---
    line(505, 0, 505, 58, 6, INK)
    circle(505, 118, 62, TEAL_D)
    circle(505, 118, 52, WHITE)
    for k in range(12):
        a = k * math.pi / 6
        line(505 + 42 * math.cos(a), 118 + 42 * math.sin(a),
             505 + 48 * math.cos(a), 118 + 48 * math.sin(a), 4, INK)
    line(505, 118, 505, 82, 7, INK)              # minute hand up
    line(505, 118, 541, 118, 9, RED)             # hour hand on 3
    circle(505, 118, 7, INK)

    # ceiling light bar
    rrect(120, 18, 240, 16, 8, (255, 246, 210))
    rrect(664, 18, 240, 16, 8, (255, 246, 210))
    ellipse(240, 60, 150, 34, (255, 240, 190), 0.16)
    ellipse(784, 60, 150, 34, (255, 240, 190), 0.16)

    # --- cat tail, curling up on the left ---
    arc(318, 682, 112, math.pi * 0.55, math.pi * 1.82, 42, ORANGE)
    arc(318, 682, 112, math.pi * 1.30, math.pi * 1.50, 44, ORANGE_D)
    arc(318, 682, 112, math.pi * 1.64, math.pi * 1.82, 44, CREAM)

    # --- cat body in a tiny uniform ---
    poly([(392, 760), (412, 580), (598, 580), (618, 760)], TEAL)      # vest
    poly([(462, 760), (478, 580), (532, 580), (548, 760)], CREAM)      # shirt
    poly([(478, 580), (505, 636), (532, 580)], ORANGE_L)               # chest fur
    line(505, 636, 505, 760, 5, TEAL_D)
    for by in (668, 706):                        # buttons
        circle(505, by, 7, YELLOW)
    rrect(528, 594, 100, 38, 8, WHITE)           # name tag, above the arm
    circle(544, 613, 8, ORANGE)
    poly([(537, 607), (539, 597), (545, 605)], ORANGE)
    poly([(545, 605), (551, 597), (552, 607)], ORANGE)
    text("MOCHI", 592, 603, 3, INK)
    rrect(386, 592, 44, 26, 8, YELLOW)           # shoulder stripe

    # --- cat head ---
    poly([(366, 362), (332, 196), (472, 278)], ORANGE)                 # ears
    poly([(644, 362), (678, 196), (538, 278)], ORANGE)
    poly([(380, 332), (362, 232), (444, 290)], PINK)
    poly([(630, 332), (648, 232), (566, 290)], PINK)
    ellipse(505, 432, 176, 150, ORANGE)
    ellipse(505, 500, 104, 72, CREAM)            # muzzle / chin
    for sx, ln in ((452, 36), (505, 46), (558, 36)):   # forehead stripes
        line(sx, 330, sx, 330 + ln, 15, ORANGE_D)
    for sx, sy in ((348, 440), (356, 486), (662, 440), (654, 486)):
        line(sx, sy, sx + (26 if sx < 505 else -26), sy + 8, 13, ORANGE_D)
    # sleepy half-lidded eyes + eye bags: a tired professional
    for ex in (440, 570):
        ellipse(ex, 438, 34, 30, WHITE)
        ellipse(ex, 446, 17, 19, INK)
        circle(ex - 6, 438, 6, WHITE)
        poly([(ex - 38, 402), (ex + 38, 402), (ex + 36, 436), (ex - 36, 436)],
             ORANGE)                             # heavy eyelid
        line(ex - 36, 436, ex + 36, 436, 7, ORANGE_D)
        arc(ex, 470, 30, math.pi * 0.15, math.pi * 0.85, 5, ORANGE_D, 0.65)
    # nose + flat unimpressed mouth
    poly([(488, 492), (522, 492), (505, 510)], (232, 110, 130))
    line(505, 510, 505, 522, 5, INK)
    line(472, 528, 538, 528, 6, INK)
    for side in (-1, 1):                         # whiskers, drooping
        for k, dy in enumerate((-6, 12, 30)):
            line(505 + side * 78, 496 + dy,
                 505 + side * 196, 506 + dy + k * 14, 4, WHITE, 0.85)
    ellipse(398, 506, 30, 17, PINK, 0.55)        # cheeks
    ellipse(612, 506, 30, 17, PINK, 0.55)
    # tiny uniform cap perched between the ears
    ellipse(505, 266, 108, 48, TEAL)
    ellipse(505, 256, 84, 34, TEAL_L)
    ellipse(505, 308, 148, 22, TEAL_D)           # brim
    circle(505, 262, 15, WHITE)                  # paw logo on cap
    for dx, dy in ((-18, -14), (0, -19), (18, -14)):
        circle(505 + dx, 262 + dy, 7, WHITE)
    # floating Zzz, clear of the shelves
    text("Z", 368, 176, 5, (190, 220, 255), 0.9)
    text("Z", 402, 140, 7, (190, 220, 255), 0.7)

    # --- counter ---
    rect(48, 756, 928, 210, TEAL_D)
    rect(48, 756, 928, 26, TEAL_L)
    rrect(32, 716, 960, 52, 14, (238, 226, 198))  # counter top
    rect(32, 756, 960, 10, (206, 188, 152))
    for px in (120, 330, 540, 750):              # front panels
        rrect(px, 812, 168, 118, 12, TEAL)
        rrect(px + 12, 824, 144, 94, 10, mix(TEAL, WHITE, 0.10))
    # little fish poster on the counter front
    ellipse(414, 871, 42, 24, YELLOW)
    poly([(448, 871), (478, 848), (478, 894)], YELLOW)
    circle(392, 864, 5, INK)
    text("24H", 624, 852, 5, CREAM)

    # --- till / register, left ---
    rrect(108, 612, 216, 112, 14, (52, 60, 78))
    rrect(122, 626, 188, 58, 8, (30, 36, 50))
    for r in range(3):
        for c in range(6):
            rrect(132 + c * 30, 692 + r * 0, 22, 0, 3, WHITE)
    for c in range(6):                           # keys row
        rrect(130 + c * 31, 694, 23, 16, 4,
              [WHITE, YELLOW, TEAL_L, PINK, WHITE, RED][c])
    line(196, 612, 196, 556, 14, (52, 60, 78))   # display pole
    rrect(118, 472, 176, 92, 12, (52, 60, 78))
    rrect(130, 484, 152, 68, 8, (168, 240, 200))
    text("3.00", 206, 502, 6, (18, 80, 60))
    # receipt curling out
    poly([(292, 612), (330, 612), (338, 520), (318, 496), (296, 528)], WHITE)
    for i in range(4):
        line(302, 596 - i * 20, 326, 592 - i * 20, 4, (170, 175, 185))

    # --- left paw holding coffee (viewer left) ---
    line(412, 640, 352, 692, 52, ORANGE)
    line(386, 664, 368, 682, 54, ORANGE_D, 0.0)
    poly([(314, 622), (390, 622), (378, 736), (326, 736)], WHITE)  # cup
    rect(310, 608, 84, 18, (120, 82, 58))        # lid
    poly([(320, 660), (384, 660), (380, 700), (324, 700)], (196, 138, 92))
    circle(352, 680, 13, CREAM)
    ellipse(352, 716, 38, 24, ORANGE)            # paw gripping cup base
    for dx in (-20, 0, 20):
        line(352 + dx, 702, 352 + dx, 724, 5, ORANGE_D)
    for sx in (332, 356):                        # steam
        arc(sx, 596, 16, math.pi * 1.15, math.pi * 1.95, 6, WHITE, 0.75)
        arc(sx, 562, 13, math.pi * 1.05, math.pi * 1.85, 5, WHITE, 0.5)

    # --- right arm stretched to the scanner (viewer right) ---
    line(596, 648, 742, 700, 52, ORANGE)
    line(656, 668, 676, 678, 54, ORANGE_D)       # arm stripe
    # scanner plate + red beams
    rrect(700, 712, 150, 22, 8, (52, 60, 78))
    rrect(716, 716, 118, 12, 6, (255, 90, 90))
    for bx in (736, 772, 808):
        line(bx, 716, bx - 8, 664, 5, RED, 0.55)
    # tuna can being scanned, paw pressed on top
    rrect(732, 656, 86, 62, 8, (90, 170, 230))
    ellipse(775, 656, 43, 12, (190, 220, 240))
    rect(732, 680, 86, 24, WHITE)
    ellipse(775, 692, 22, 10, (90, 170, 230))
    poly([(792, 692), (806, 682), (806, 702)], (90, 170, 230))
    circle(764, 689, 3, INK)
    ellipse(758, 642, 44, 27, ORANGE)            # paw on the can
    for dx in (-24, 0, 24):
        line(758 + dx, 626, 758 + dx, 650, 5, ORANGE_D)
    ellipse(758, 652, 13, 8, PINK)               # toe beans
    for dx in (-24, 24):
        ellipse(758 + dx, 646, 8, 6, PINK)
    # beep starburst
    for a in (0.3, 1.1, 1.9, 2.7, 3.6, 4.4, 5.2, 5.9):
        line(812 + 15 * math.cos(a), 545 + 15 * math.sin(a),
             812 + 32 * math.cos(a), 545 + 32 * math.sin(a), 6, YELLOW)
    circle(812, 545, 10, YELLOW)

    # --- item waiting on the counter (kept clear of the name tag) ---
    poly([(408, 716), (472, 716), (465, 648), (415, 648)], RED)   # chips bag
    rect(412, 648, 56, 11, mix(RED, INK, 0.3))
    circle(440, 684, 15, YELLOW)
    circle(440, 684, 8, WHITE)

    # --- tiny mouse customer, paying with one big coin ---
    mx, my = 908, 716
    line(mx + 26, my - 8, mx + 66, my - 52, 7, PINK)       # tail
    arc(mx + 66, my - 52, 20, math.pi * 0.9, math.pi * 1.9, 7, PINK)
    ellipse(mx, my - 44, 40, 46, (168, 172, 188))           # body
    ellipse(mx - 4, my - 34, 24, 30, (226, 228, 238))       # belly
    circle(mx - 30, my - 112, 24, (168, 172, 188))          # ears
    circle(mx + 22, my - 116, 24, (168, 172, 188))
    circle(mx - 30, my - 112, 13, PINK)
    circle(mx + 22, my - 116, 13, PINK)
    ellipse(mx - 6, my - 92, 40, 34, (186, 190, 204))       # head
    ellipse(mx - 36, my - 80, 20, 14, (226, 228, 238))      # snout
    circle(mx - 54, my - 84, 6, (232, 110, 130))            # nose
    ellipse(mx - 14, my - 100, 9, 11, INK)                  # sleepy eye
    line(mx - 26, my - 108, mx - 2, my - 108, 6, (140, 144, 162))
    for dy in (-4, 6):                                      # whiskers
        line(mx - 48, my - 78 + dy, mx - 88, my - 74 + dy * 2, 3, WHITE, 0.8)
    line(mx - 30, my - 52, mx - 62, my - 78, 15, (168, 172, 188))  # arm up
    circle(mx - 74, my - 92, 24, YELLOW)                    # the coin
    circle(mx - 74, my - 92, 17, mix(YELLOW, WHITE, 0.35))
    text("1", mx - 74, my - 104, 3, (176, 128, 30))
    ellipse(mx - 22, my - 2, 20, 8, PINK)                   # feet
    ellipse(mx + 20, my - 2, 20, 8, PINK)
    # cheese wedge the mouse is buying
    poly([(852, 716), (896, 716), (896, 684)], YELLOW)
    circle(884, 704, 6, (230, 170, 50))
    circle(872, 712, 4, (230, 170, 50))

    # soft vignette
    for i in range(26):
        a = 0.012
        rect(0, i * 2, W, 2, NAVY, a)
        rect(0, H - i * 2 - 2, W, 2, NAVY, a)
        rect(i * 2, 0, 2, H, NAVY, a)
        rect(W - i * 2 - 2, 0, 2, H, NAVY, a)


def save_png(path):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        for x in range(W):
            i00 = ((y * SS) * SW + x * SS) * 3
            i01 = i00 + 3
            i10 = i00 + SW * 3
            i11 = i10 + 3
            for c in range(3):
                raw.append((buf[i00 + c] + buf[i01 + c] +
                            buf[i10 + c] + buf[i11 + c]) // 4)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    draw()
    out = os.environ.get("OUTPUT_PATH", "/output/entry.png")
    size = save_png(out)
    print(f"wrote {out}: {W}x{H}, {size} bytes")


if __name__ == "__main__":
    main()
