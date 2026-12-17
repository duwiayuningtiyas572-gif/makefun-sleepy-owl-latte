#!/usr/bin/env python3
"""First Heart, Mostly - a tiny sleepy owl barista pours a crooked latte heart.

Pure-stdlib deterministic rasterizer: shapes are scanline-filled at 2x
supersampling, box-downsampled to 1024x1024, and written as a PNG with zlib.
No fonts, no randomness, no third-party packages.
"""
import math
import os
import struct
import zlib

W = 1024
SS = 2
S = W * SS
px = bytearray(S * S * 3)


def C(hexs):
    return (int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16))


def blend(c, a):
    return (c, a)


def put_span(y, x0, x1, col, alpha=255):
    if y < 0 or y >= S:
        return
    x0 = max(0, int(x0))
    x1 = min(S - 1, int(x1))
    if x1 < x0:
        return
    base = (y * S + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 255:
        px[base:base + n * 3] = bytes(col) * n
    else:
        ia = 255 - alpha
        for i in range(base, base + n * 3, 3):
            px[i] = (col[0] * alpha + px[i] * ia) // 255
            px[i + 1] = (col[1] * alpha + px[i + 1] * ia) // 255
            px[i + 2] = (col[2] * alpha + px[i + 2] * ia) // 255


def vgrad(top, bottom):
    for y in range(S):
        t = y / (S - 1)
        col = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        base = y * S * 3
        px[base:base + S * 3] = bytes(col) * S


def ellipse(cx, cy, rx, ry, col, alpha=255, rot=0.0):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    cr, sr = math.cos(rot), math.sin(rot)
    ext = math.sqrt((rx * cr) ** 2 + (ry * sr) ** 2)
    eyt = math.sqrt((rx * sr) ** 2 + (ry * cr) ** 2)
    y0, y1 = int(cy - eyt), int(cy + eyt)
    for y in range(y0, y1 + 1):
        dy = y - cy
        # solve quadratic for x extent of rotated ellipse on this scanline
        a = (cr / rx) ** 2 + (sr / ry) ** 2
        b = 2 * dy * cr * sr * (1 / rx ** 2 - 1 / ry ** 2)
        cc = dy * dy * ((sr / rx) ** 2 + (cr / ry) ** 2) - 1
        disc = b * b - 4 * a * cc
        if disc < 0:
            continue
        sq = math.sqrt(disc)
        put_span(y, cx + (-b - sq) / (2 * a), cx + (-b + sq) / (2 * a), col, alpha)


def disc(cx, cy, r, col, alpha=255):
    cx, cy, r = cx * SS, cy * SS, r * SS
    for y in range(int(cy - r), int(cy + r) + 1):
        dy = y - cy
        dx = math.sqrt(max(0.0, r * r - dy * dy))
        put_span(y, cx - dx, cx + dx, col, alpha)


def ring(cx, cy, rx, ry, thick, col, alpha=255, rot=0.0, a0=0.0, a1=6.2832):
    steps = max(24, int(max(rx, ry) * 2))
    for i in range(steps + 1):
        t = a0 + (a1 - a0) * i / steps
        x = cx + rx * math.cos(t)
        y = cy + ry * math.sin(t)
        xr = cx + (x - cx) * math.cos(rot) - (y - cy) * math.sin(rot)
        yr = cy + (x - cx) * math.sin(rot) + (y - cy) * math.cos(rot)
        disc(xr, yr, thick, col, alpha)


def poly(points, col, alpha=255):
    pts = [(x * SS, y * SS) for x, y in points]
    ys = [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        nodes = []
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            put_span(y, nodes[i], nodes[i + 1], col, alpha)


def rrect(x, y, w, h, r, col, alpha=255):
    poly([(x + r, y), (x + w - r, y), (x + w, y + r), (x + w, y + h - r),
          (x + w - r, y + h), (x + r, y + h), (x, y + h - r), (x, y + r)], col, alpha)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r), (x + r, y + h - r), (x + w - r, y + h - r)):
        ellipse(cx, cy, r, r, col, alpha)


def line(x1, y1, x2, y2, thick, col, alpha=255):
    steps = max(2, int(math.hypot(x2 - x1, y2 - y1) * 2))
    for i in range(steps + 1):
        t = i / steps
        disc(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, thick, col, alpha)


def curve(points, thick, col, alpha=255):
    # Catmull-Rom through points, stamped as discs
    pts = [points[0]] + list(points) + [points[-1]]
    for i in range(len(pts) - 3):
        p0, p1, p2, p3 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
        steps = max(4, int(math.hypot(p2[0] - p1[0], p2[1] - p1[1]) * 2))
        for j in range(steps + 1):
            t = j / steps
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            disc(x, y, thick, col, alpha)


def heart_points(cx, cy, scale, rot, squash, bend):
    """Lopsided heart: one lobe swollen, the tip bent sideways."""
    pts = []
    for i in range(72):
        t = 2 * math.pi * i / 72
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        # swell the left lobe, shrink the right: hilariously uneven
        if x < 0:
            x *= 1.38
            y = y * 1.12 + 1.5
        else:
            x *= 0.62
            y *= 0.82
        # bend grows toward the tip (bottom, y very negative in math coords)
        x += bend * max(0.0, (-y - 2) / 14) ** 2
        X, Y = x * scale, -y * scale * squash
        pts.append((cx + X * math.cos(rot) - Y * math.sin(rot),
                    cy + X * math.sin(rot) + Y * math.cos(rot)))
    return pts


def draw():
    # ---- morning cafe wall ----
    vgrad(C("#f6dfba"), C("#eebd8d"))
    # arched window, pale morning sky, behind the owl
    poly([(96, 640), (96, 300)] +
         [(96 + 170 + 170 * math.cos(math.pi + math.pi * i / 24),
           300 + 170 * math.sin(math.pi + math.pi * i / 24)) for i in range(25)] +
         [(436, 640)], C("#f9ecc9"))
    poly([(116, 640), (116, 306)] +
         [(116 + 150 + 150 * math.cos(math.pi + math.pi * i / 24),
           306 + 150 * math.sin(math.pi + math.pi * i / 24)) for i in range(25)] +
         [(416, 640)], C("#bfe0e8"))
    ellipse(330, 250, 52, 52, C("#ffd873"))            # low sun
    ellipse(330, 250, 74, 74, C("#ffe9a8"), 90)
    line(266, 170, 266, 640, 7, C("#a9744f"))          # window mullions
    line(116, 430, 416, 430, 7, C("#a9744f"))
    # soft hill through the window, clipped by drawing inside its width
    ellipse(266, 672, 148, 62, C("#a8c69a"))
    # two pendant lamps, right side, kept quiet
    for lx, ly in ((700, 96), (892, 66)):
        line(lx, 0, lx, ly, 4, C("#8a5a3b"))
        poly([(lx - 52, ly + 58), (lx + 52, ly + 58), (lx + 22, ly), (lx - 22, ly)], C("#c96f4a"))
        ellipse(lx, ly + 66, 26, 12, C("#ffdf9e"))
        ellipse(lx, ly + 92, 60, 34, C("#ffe6b0"), 70)
    # small shelf with two jars, far right
    rrect(806, 300, 176, 14, 6, C("#a9744f"))
    rrect(830, 238, 44, 62, 10, C("#7fa8a0"))
    rrect(892, 252, 38, 48, 10, C("#d99a5b"))
    ellipse(852, 238, 24, 8, C("#5f857c"))
    ellipse(911, 252, 21, 7, C("#b87c42"))

    # ---- floor + counter ----
    poly([(0, 880), (1024, 880), (1024, 1024), (0, 1024)], C("#c98d5a"))
    poly([(0, 880), (1024, 880), (1024, 896), (0, 896)], C("#b57a49"))
    # counter table on the right, mug stands on it
    poly([(452, 776), (1024, 776), (1024, 1024), (452, 1024)], C("#9c6642"))
    poly([(430, 748), (1024, 748), (1024, 784), (430, 784)], C("#b57e52"))
    poly([(430, 748), (1024, 748), (1024, 760), (430, 760)], C("#c9905f"))
    for gx in range(500, 1024, 92):                    # counter plank seams
        line(gx, 800, gx, 1006, 3, C("#8a5836"), 160)

    # ---- stacked books the tiny owl stands on ----
    ellipse(272, 972, 210, 26, C("#a06a3e"), 150)      # floor shadow
    books = [(96, 902, 352, 62, "#7a9e7e", "#5f8264"),
             (118, 848, 316, 56, "#c96f4a", "#a85636"),
             (140, 798, 282, 52, "#5b84a8", "#456a8a")]
    for bx, by, bw, bh, col, dark in books:
        rrect(bx, by, bw, bh, 10, C(col))
        rrect(bx + 14, by + 10, bw - 28, bh - 20, 6, C("#f3e5c8"))
        rrect(bx, by, 34, bh, 10, C(dark))
        line(bx + 52, by + bh // 2, bx + bw - 30, by + bh // 2, 3, C("#d8c49c"))

    # ================= THE OWL =================
    ox, oy = 292, 486                                  # body centre
    # tail feathers peeking behind the books
    poly([(196, 720), (150, 812), (226, 806), (246, 736)], C("#7c4f2e"))
    poly([(352, 730), (392, 812), (322, 810), (306, 740)], C("#7c4f2e"))
    # body: layered ellipses for a soft round belly
    ellipse(ox, oy + 30, 178, 238, C("#8a5a36"))
    ellipse(ox - 14, oy + 6, 168, 226, C("#9c6a40"))
    ellipse(ox - 30, oy - 26, 148, 196, C("#a9764a"))
    # ruffled head feathers: uneven spikes all over the crown
    spikes = [(-138, -148, -172, -214), (-92, -192, -106, -258), (-36, -216, -30, -264),
              (28, -218, 46, -256), (88, -196, 122, -246), (134, -152, 178, -194),
              (-160, -88, -204, -124), (156, -96, 204, -118)]
    for sx, sy, ex, ey in spikes:
        mx, my = ox + (sx + ex) / 2, oy + (sy + ey) / 2
        poly([(ox + sx - 36, oy + sy + 34), (ox + ex, oy + ey), (ox + sx + 40, oy + sy + 38)],
             C("#96653c"))
        line(ox + sx, oy + sy + 18, ox + ex, oy + ey + 8, 5, C("#754a2a"))
    # ear tufts, one flopped over (sleepy)
    poly([(ox - 146, oy - 164), (ox - 188, oy - 256), (ox - 82, oy - 210)], C("#7c4f2e"))
    poly([(ox + 144, oy - 168), (ox + 220, oy - 214), (ox + 188, oy - 124), (ox + 92, oy - 204)],
         C("#7c4f2e"))
    # face disc: two cream eye patches joined
    ellipse(ox - 72, oy - 92, 88, 96, C("#f2ddba"))
    ellipse(ox + 72, oy - 92, 88, 96, C("#f2ddba"))
    ellipse(ox, oy - 30, 96, 84, C("#f2ddba"))
    ellipse(ox - 72, oy - 96, 76, 84, C("#f7e8cb"))
    ellipse(ox + 72, oy - 96, 76, 84, C("#f7e8cb"))
    # brow feathers, drooping with tiredness
    curve([(ox - 146, oy - 150), (ox - 94, oy - 182), (ox - 34, oy - 172)], 7, C("#a9764a"))
    curve([(ox + 36, oy - 174), (ox + 100, oy - 184), (ox + 148, oy - 148)], 7, C("#a9764a"))
    # LEFT eye (viewer left): half-shut, heavy lid, lashes down
    ellipse(ox - 72, oy - 88, 44, 48, C("#2e1d12"))
    ellipse(ox - 86, oy - 106, 14, 16, C("#fff6e0"))
    ellipse(ox - 72, oy - 128, 52, 44, C("#f2ddba"))
    poly([(ox - 124, oy - 128), (ox - 20, oy - 128), (ox - 22, oy - 96),
          (ox - 60, oy - 78), (ox - 104, oy - 82), (ox - 122, oy - 104)], C("#f2ddba"))
    curve([(ox - 118, oy - 100), (ox - 72, oy - 74), (ox - 26, oy - 96)], 6, C("#7c4f2e"))
    for lx, ly, ex, ey in ((-114, -94, -126, -80), (-52, -80, -46, -64)):
        line(ox + lx, oy + ly, ox + ex, oy + ey, 6, C("#5d3c20"))
    # RIGHT eye: wide open, pupil straining toward the mug (down-right)
    ellipse(ox + 72, oy - 88, 46, 52, C("#ffffff"))
    ellipse(ox + 88, oy - 72, 34, 40, C("#2e1d12"))
    ellipse(ox + 98, oy - 88, 12, 14, C("#fff6e0"))
    ellipse(ox + 76, oy - 52, 6, 7, C("#fff6e0"), 200)
    curve([(ox + 26, oy - 118), (ox + 72, oy - 142), (ox + 120, oy - 116)], 8, C("#5d3c20"))
    # sleepy bags under both eyes
    curve([(ox - 104, oy - 28), (ox - 72, oy - 18), (ox - 42, oy - 28)], 5, C("#e3c491"))
    curve([(ox + 44, oy - 26), (ox + 76, oy - 16), (ox + 106, oy - 26)], 5, C("#e3c491"))
    # beak: small, slightly open with concentration
    poly([(ox - 30, oy - 36), (ox + 30, oy - 36), (ox + 4, oy + 12)], C("#e8913a"))
    poly([(ox - 18, oy - 6), (ox + 20, oy - 6), (ox + 2, oy + 20)], C("#d67c2a"))
    ellipse(ox + 1, oy + 2, 10, 6, C("#8a4a1e"))
    # blush
    ellipse(ox - 128, oy - 18, 30, 17, C("#f0a58a"), 170)
    ellipse(ox + 132, oy - 18, 30, 17, C("#f0a58a"), 170)
    # belly scallops peeking beside the apron
    for row in range(3):
        for i in range(4):
            cx = ox - 132 + i * 34 + (17 if row % 2 else 0)
            cy = oy + 118 + row * 44
            ring(cx, cy, 17, 13, 4, C("#8a5a36"), 150, a0=0.15, a1=3.0)

    # ---- apron (sage cafe apron, cream straps) ----
    poly([(ox - 96, oy + 66), (ox + 100, oy + 66), (ox + 128, oy + 292),
          (ox - 124, oy + 292)], C("#6f9a7d"))
    poly([(ox - 96, oy + 66), (ox + 100, oy + 66), (ox + 110, oy + 292),
          (ox - 104, oy + 292)], C("#7fae8c"))
    line(ox - 96, oy + 68, ox + 100, oy + 68, 9, C("#5d8268"))
    ellipse(ox - 80, oy + 86, 9, 9, C("#f3e5c8"))
    ellipse(ox + 84, oy + 86, 9, 9, C("#f3e5c8"))
    line(ox - 100, oy + 150, ox + 104, oy + 150, 10, C("#5d8268"))   # waist tie
    poly([(ox - 150, oy + 138), (ox - 104, oy + 150), (ox - 146, oy + 196)], C("#5d8268"))
    rrect(ox - 52, oy + 196, 108, 74, 12, C("#67917388") if False else C("#679173"))
    rrect(ox - 52, oy + 196, 108, 20, 9, C("#5d8268"))
    # tiny stitched heart on the pocket (neat one - the latte one is not)
    poly(heart_points(ox + 2, oy + 238, 1.15, 0.0, 1.0, 0.0), C("#f3e5c8"))
    # apron hem stitching
    for i in range(9):
        line(ox - 104 + i * 26, oy + 278, ox - 92 + i * 26, oy + 278, 4, C("#f3e5c8"), 200)

    # feet gripping the top book
    for fx in (ox - 66, ox + 58):
        for toe in (-20, 0, 20):
            curve([(fx + toe, oy + 300), (fx + toe * 1.3, oy + 322), (fx + toe * 1.5, oy + 330)],
                  9, C("#e8913a"))

    # sleepy Zzz drifting from the flopped tuft
    def zed(cx, cy, s, col, alpha):
        line(cx - s, cy - s, cx + s, cy - s, max(3, s // 4), col, alpha)
        line(cx + s, cy - s, cx - s, cy + s, max(3, s // 4), col, alpha)
        line(cx - s, cy + s, cx + s, cy + s, max(3, s // 4), col, alpha)
    zed(ox + 188, oy - 252, 14, C("#7d94a8"), 230)
    zed(ox + 234, oy - 300, 19, C("#7d94a8"), 200)
    zed(ox + 292, oy - 360, 25, C("#7d94a8"), 160)

    # ================= PITCHER + WINGS =================
    # far wing reaching under the pitcher
    curve([(ox + 126, oy + 150), (512, 574), (598, 548)], 27, C("#8a5a36"))
    curve([(ox + 126, oy + 142), (512, 566), (598, 540)], 20, C("#9c6a40"))
    # pitcher body, tilted hard toward the mug (rotated shapes)
    pcx, pcy, tilt = 648, 470, 0.62
    ellipse(pcx, pcy, 86, 104, C("#c7ccd1"), rot=tilt)
    ellipse(pcx - 12, pcy - 10, 74, 92, C("#dde2e6"), rot=tilt)
    ellipse(pcx - 30, pcy - 34, 40, 62, C("#f2f5f7"), 200, rot=tilt)
    # pitcher mouth (dark opening at the top, tipped toward mug)
    mx, my = pcx + 62, pcy - 84
    ellipse(mx, my, 52, 24, C("#8f979e"), rot=tilt)
    ellipse(mx, my, 42, 17, C("#fdfaf2"), rot=tilt)   # steamed milk surface
    # spout lip
    poly([(mx + 24, my - 14), (mx + 84, my + 12), (mx + 30, my + 30)], C("#c7ccd1"))
    # handle on the owl side
    ring(pcx - 92, pcy - 6, 34, 52, 13, C("#aab2b9"), rot=tilt, a0=1.2, a1=5.1)
    # near wing gripping the handle, feather fingers wrapped round it
    curve([(ox + 122, oy + 96), (474, 486), (546, 462)], 28, C("#8a5a36"))
    curve([(ox + 122, oy + 88), (474, 478), (546, 454)], 21, C("#a9764a"))
    for i in range(3):
        curve([(538 + i * 5, 438 + i * 22), (562 + i * 4, 450 + i * 22), (556, 470 + i * 20)],
              10, C("#8a5a36"))
    # left wing braced on hip for balance
    curve([(ox - 150, oy + 90), (ox - 196, oy + 196), (ox - 128, oy + 252)], 34, C("#8a5a36"))
    curve([(ox - 150, oy + 84), (ox - 190, oy + 190), (ox - 126, oy + 244)], 25, C("#9c6a40"))

    # ================= MUG + CROOKED HEART =================
    mugx, mugy = 756, 716                              # mug centre
    ellipse(mugx + 6, 788, 196, 30, C("#8a5836"), 170)  # counter shadow
    ellipse(mugx, 782, 178, 26, C("#e8d9bd"))           # saucer
    ellipse(mugx, 776, 150, 20, C("#f3e8cf"))
    # handle
    ring(mugx + 168, mugy + 6, 52, 66, 24, C("#b8503c"), a0=-1.35, a1=1.35)
    ring(mugx + 168, mugy + 6, 52, 66, 13, C("#cf6550"), a0=-1.35, a1=1.35)
    # mug body: terracotta ceramic, slightly tapered
    poly([(mugx - 168, mugy - 96), (mugx + 168, mugy - 96), (mugx + 140, mugy + 66),
          (mugx + 96, mugy + 88), (mugx - 96, mugy + 88), (mugx - 140, mugy + 66)], C("#b8503c"))
    poly([(mugx - 168, mugy - 96), (mugx - 60, mugy - 96), (mugx - 78, mugy + 88),
          (mugx - 96, mugy + 88), (mugx - 140, mugy + 66)], C("#cf6550"))
    ellipse(mugx, mugy + 84, 104, 20, C("#9c4230"))
    # cream band with tiny dots
    poly([(mugx - 156, mugy + 6), (mugx + 156, mugy + 6), (mugx + 148, mugy + 44),
          (mugx - 148, mugy + 44)], C("#f3e5c8"))
    for i in range(7):
        ellipse(mugx - 114 + i * 38, mugy + 25, 7, 7, C("#c96f4a"))
    # coffee surface
    ellipse(mugx, mugy - 96, 168, 58, C("#8a4a26"))
    ellipse(mugx, mugy - 98, 156, 51, C("#6b3a1e"))
    ellipse(mugx - 30, mugy - 104, 110, 36, C("#7d4525"), 180)
    # THE crooked heart: huge, one lobe swollen, tip bent, tilted
    heart = heart_points(mugx - 4, mugy - 106, 5.3, -0.04, 0.62, 2.6)
    poly([(x + 5, y + 7) for x, y in heart], C("#5d3016"), 160)   # foam shadow
    poly(heart, C("#fdf3dc"))
    ellipse(mugx - 42, mugy - 116, 30, 11, C("#ffffff"), 200, rot=-0.25)
    # a stray foam blob that escaped the heart
    ellipse(mugx + 118, mugy - 78, 17, 9, C("#fdf3dc"))
    ellipse(mugx + 140, mugy - 88, 9, 6, C("#fdf3dc"))

    # milk stream: wobbly white ribbon from spout into the coffee
    curve([(mx + 78, my + 14), (792, 496), (766, 562), (748, 610)], 7, C("#ffffff"))
    ellipse(740, 618, 20, 8, C("#fdf3dc"))             # splash where it lands
    ellipse(716, 626, 9, 5, C("#fdf3dc"))
    ellipse(764, 628, 8, 5, C("#fdf3dc"))
    # one drip escaping down the mug's side
    curve([(mugx - 150, mugy - 70), (mugx - 158, mugy - 26), (mugx - 152, mugy + 2)],
          7, C("#fdf3dc"))
    ellipse(mugx - 152, mugy + 10, 9, 12, C("#fdf3dc"))

    # steam curls rising past the pitcher
    for sx, ph in ((mugx + 118, 2),):
        pts = [(sx + 22 * math.sin(ph + i * 1.15), mugy - 168 - i * 44) for i in range(5)]
        curve(pts, 6, C("#ffffff"), 95)


def write_png(path):
    raw = bytearray()
    for y in range(W):
        raw.append(0)
        r0 = (2 * y) * S * 3
        r1 = (2 * y + 1) * S * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            for ch in range(3):
                raw.append((px[i0 + ch] + px[i0 + ch + 3] +
                            px[i1 + ch] + px[i1 + ch + 3] + 2) // 4)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def main():
    draw()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    write_png(os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
