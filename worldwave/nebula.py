#!/usr/bin/env python3
"""Turn a photo of the Orion Nebula into the one-colour background of the keyboard display.

    python3 nebula.py orion.png > ww_nebula.h        (needs Pillow and numpy)

The photo is turned so that north is up. Light and dark come from its green channel, which separates the pale rims from the
pink inside of the nebula, and become 14 tones. The display turns these into ordered dither at no more than half density,
and shifts them for the waves and novas. No line is drawn: the shapes that make the nebula recognizable are edges between dense
and thin dither, with single accent pixels. EDGES names them, and makes the photo lighter on one side and darker on the other. The accents are in
nebula-accents.png, 68 x 160 pixels, to be edited by hand: white = always lit, black = always dark, transparent = dither. They
belong to one CROP. The photo itself is not in this repository.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

W, H = 68, 160
CROP = (168, -26, 2.65)     # left, top and photo pixels per display pixel, with the turned photo 468 pixels wide
ACCENTS = Path(__file__).with_name("nebula-accents.png")
HEADER = 19                 # rows kept clear for battery and link
# Tone 1 is dark sky, and the brightness from which each further tone is used follows. At rest, the display draws tones 3 to 6
# with 1/8 of the pixels lit, 7 to 10 with 1/4 and 11 to 14 with 1/2.
STEPS = (.05, .10, .16, .22, .275, .33, .40, .48, .55, .62, .70, .80, .90)
BLANK, LIT = 0, 15          # always dark, always lit
SHIFTS = range(-2, 3)       # the shading makes a row up to 2 tones darker or lighter. These 5 pictures are stored ready made.
# The glow of these stars is removed, because the display draws its own.
BRIGHT_STARS = [(289, 156), (175, 383), (172, 60), (209, 42), (220, 57), (222, 76), (246, 39), (262, 47), (281, 42), (275, 71), (270, 360)]

# Edges in the photo, in pixels of the turned photo: tones added on the lit side, tones taken off on the dark side, how far the light reaches,
# and points (x, y). The lit side is on the right when walking from the first point to the last.
EDGES = [
    # Orion Nebula: the bright rim on the left, from the core down and around
    (5, 7, 4, [(231, 312), (217, 320), (210, 329), (208, 341), (205, 352), (203, 364), (205, 376), (210, 385), (219, 397), (234, 406), (250, 414)]),
    # the arch from the core over the top: outer edge, then inner edge
    (4, 3, 3, [(233, 285), (251, 275), (270, 267), (291, 262), (312, 256), (334, 259)]),
    (4, 4, 3, [(328, 285), (307, 277), (283, 280), (262, 288), (246, 301)]),
    # De Mairan's Nebula, the small round one: its left edge
    (4, 6, 3, [(204, 296), (209, 288), (212, 280), (206, 269)]),
    # ragged right wall of the dark bay
    (5, 5, 3, [(309, 414), (318, 402), (313, 392), (323, 388), (332, 383), (323, 374), (325, 364), (321, 352), (311, 343), (297, 336)]),
    # the ridge inside, which ends in a hook
    (5, 4, 2, [(297, 338), (292, 327), (288, 315), (281, 303), (274, 296)]),
    # dark lanes between the core and De Mairan's Nebula, and the streaks to the left
    (4, 6, 2, [(180, 320), (194, 315), (208, 308), (222, 298), (215, 287), (210, 273)]),
    # Running Man Nebula: lower edge, with the dark peak that cuts into it
    (3, 6, 4, [(259, 190), (248, 183), (238, 176), (229, 176), (219, 183), (201, 190), (177, 197)]),
    # the head and arm of the figure
    (3, 5, 2, [(182, 148), (196, 146), (210, 143), (219, 136), (224, 146), (238, 148)]),
]


def tone(path):
    """The part of the photo behind the display as 0..1, without stars."""
    photo = Image.open(path).convert("RGB").transpose(Image.ROTATE_270)
    photo = photo.resize((468, round(photo.height * 468 / photo.width)), Image.BOX).getchannel("G")
    photo = photo.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    x, y, s = CROP
    if y < 0:  # nothing is drawn behind the header, so the photo may start below the top of the display
        photo = ImageOps.expand(photo, (0, -y, 0, 0))
        y = 0

    def blurred(radius):
        part = photo.filter(ImageFilter.GaussianBlur(radius)).resize((W, H), Image.BOX, (x, y, x + W * s, y + H * s))
        return np.asarray(part, float)

    fine, near, wide, sky = (blurred(r) for r in (.6, 3.5, 10, 24))
    # brightness, plus the contrast with the surroundings at three sizes: the fine one makes the filaments visible
    return np.clip((fine - 45) / 230 + 2.2 * (fine - near) / 80 + (near - wide) / 80 + .8 * (wide - sky) / 80, 0, 1)


def on_display(point):
    """A point of the turned photo in display pixels."""
    return tuple((p - c) / CROP[2] - .5 for p, c in zip(point, CROP))


def edge_light(points, light, dark, reach):
    """Tones to add around one edge. Both sides fade out with the distance and toward the ends of the edge."""
    points = np.array([on_display(p) for p in points])
    yy, xx = np.mgrid[:H, :W]
    nearest, side, along = np.full((H, W), 1e9), np.zeros((H, W)), np.zeros((H, W))
    lengths = np.hypot(*np.diff(points, axis=0).T)
    start = 0
    for a, b, length in zip(points, points[1:], lengths):
        ux, uy = (b - a) / length
        t = np.clip((xx - a[0]) * ux + (yy - a[1]) * uy, 0, length)
        distance = np.hypot(xx - a[0] - t * ux, yy - a[1] - t * uy)
        closer = distance < nearest
        nearest[closer] = distance[closer]
        side[closer] = (ux * (yy - a[1]) - uy * (xx - a[0]))[closer]
        along[closer] = (start + t)[closer]
        start += length
    taper = np.sqrt(np.sin(np.pi * np.clip(along / start, .04, .96)))
    return taper * np.where(side >= 0, light * np.exp(-(nearest / reach) ** 2), -dark * np.exp(-(nearest / 2) ** 2))


def nebula(path):
    brightness = tone(path)
    tones = 1 + np.digitize(brightness, STEPS)
    change = sum(edge_light(points, light, dark, reach) for light, dark, reach, points in EDGES)
    # The light follows the photo, so an edge breaks up where the gas is thin.
    change = np.where(change > 0, change * np.clip(brightness * 2, 0, 1), change)
    tones = np.clip(np.rint(tones + change), 1, 14).astype(int)
    for star in BRIGHT_STARS:
        x, y = (max(4, round(v)) for v in on_display(star))
        around = tones[y - 4:y + 5, x - 4:x + 5]
        np.minimum(around, max(1, int(np.median(around))), out=around)
    accents = np.asarray(Image.open(ACCENTS).convert("RGBA"))
    drawn = accents[..., 3] > 127
    tones[drawn] = np.where(accents[..., 1] > 127, LIT, BLANK)[drawn]
    tones[:HEADER] = BLANK
    return tones


def dither(tones, shift):
    """The pixels that are lit when tones 2 to 14 are shifted."""
    bayer = np.tile([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], (H // 4, W // 4))
    density = np.array([0, 0, 0, 2, 2, 2, 2, 4, 4, 4, 4, 8, 8, 8, 8, 16])
    return bayer < density[np.where((tones > 1) & (tones < LIT), np.clip(tones + shift, 1, 14), tones)]


def main():
    tones = nebula(sys.argv[1])
    print("/* Generated by nebula.py. The Orion Nebula in tones 1 to 14, two pixels per byte, left pixel in the low bits.")
    print(" * 0 = always dark, 15 = always lit. */")
    print(f"static const uint8_t NEBULA[{H}][{W // 2}] = {{")
    for row in tones[:, ::2] | tones[:, 1::2] << 4:
        print("    {" + ", ".join(f"0x{b:02x}" for b in row) + "},")
    print("};")
    print()
    print("/* The same as pixels, 1 = lit, for a shading of -2 to 2 tones. Bit 0 of the first number is the left pixel. */")
    print(f"static const uint32_t NEBULA_SHADED[{len(SHIFTS)}][{H}][3] = {{")
    for shift in SHIFTS:
        print("    {")
        words = np.packbits(np.pad(dither(tones, shift), ((0, 0), (0, 96 - W))), axis=1, bitorder="little").view("<u4")
        for i in range(0, H, 4):
            print("        " + ", ".join("{" + ", ".join(f"{w:#x}" for w in row) + "}" for row in words[i:i + 4]) + ",")
        print("    },")
    print("};")


if __name__ == "__main__":
    main()
