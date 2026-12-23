#!/usr/bin/env python3
"""Draw a first version of nebula-accents.png: the stars inside the nebula, and short strokes on its hardest edges.

    python3 nebula_accents.py        (needs Pillow and numpy; overwrites nebula-accents.png, also edits made by hand)

Run it again after changing CROP in nebula.py. All points are pixels of the turned photo. A star has a dark surround, because a
lit pixel would be lost in the dither. A stroke is a few pixels long, hard on one side and soft at its far end. Strokes stay
apart, so that they never join into a line.
"""
import numpy as np
from PIL import Image

from nebula import ACCENTS, H, W, on_display

LARGE_STARS = [
    (228, 124), (241, 137), (204, 171), (175, 383), (196, 375), (331, 248),
]
SMALL_STARS = [
    (177, 145), (188, 158), (183, 193), (191, 126), (217, 280), (201, 256), (212, 264), (302, 259), (191, 309),
    (206, 299), (185, 288), (238, 312), (244, 330), (259, 341), (196, 336), (177, 333), (307, 307), (336, 299),
    (326, 277), (344, 322), (299, 330), (291, 346), (334, 349), (328, 365), (222, 354), (283, 391), (238, 381),
]
# From one point to the other. The dark side is on the left of that direction.
STROKES = [
    # Orion Nebula: the inner edge of the bright rim on the left
    ((212, 322), (209, 330)),
    ((206, 344), (206, 352)),
    ((201, 365), (204, 370)),
    ((212, 383), (212, 389)),
    # streaks from the core to the left
    ((183, 325), (191, 322)),
    ((204, 317), (212, 315)),
    # inner edge of the arch
    ((310, 272), (304, 272)),
    ((289, 275), (281, 275)),
    ((265, 280), (257, 283)),
    ((246, 291), (241, 296)),
    # outer edge of the arch
    ((249, 275), (254, 272)),
    ((273, 264), (281, 262)),
    ((318, 264), (326, 267)),
    # the small round nebula: the dark lane, and the right side
    ((214, 293), (214, 288)),
    ((228, 272), (228, 280)),
    # the hook, and the wall between the pale gas and the dark bay
    ((294, 328), (294, 320)),
    ((289, 312), (286, 307)),
    ((320, 341), (315, 336)),
    ((310, 322), (307, 317)),
    ((323, 386), (323, 381)),
    ((336, 373), (344, 373)),
    # streaks in the pale gas on the right
    ((318, 299), (320, 291)),
    ((328, 315), (336, 317)),
    # Running Man Nebula: the figure, and the lower edge
    ((222, 129), (222, 134)),
    ((209, 142), (201, 142)),
    ((191, 179), (180, 182)),
]
WHITE, BLACK = (255, 255, 255, 255), (0, 0, 0, 255)


def pixels(start, end):
    """The pixels from start to end. Each touches the next along a side: diagonal steps would look the same as the dither."""
    start, end = np.array(on_display(start)), np.array(on_display(end))
    line = []
    for t in np.linspace(0, 1, 50):
        x, y = (int(v) for v in np.rint(start + (end - start) * t))
        if line and x != line[-1][0] and y != line[-1][1]:
            line.append((x, line[-1][1]))
        if not line or (x, y) != line[-1]:
            line.append((x, y))
    return line


def main():
    image = Image.new("RGBA", (W, H))

    def put(x, y, colour):
        if 0 <= x < W and 0 <= y < H:
            image.putpixel((x, y), colour)

    strokes = [pixels(*s) for s in STROKES]
    for line in strokes:
        (x0, y0), (x1, y1) = line[0], line[-1]
        length = np.hypot(x1 - x0, y1 - y0)
        dx, dy = round((y1 - y0) / length), round((x0 - x1) / length)  # toward the dark side
        for x, y in line:
            put(x + dx, y + dy, BLACK)
        ex, ey = x1 - line[-2][0], y1 - line[-2][1]
        put(x1 + ex, y1 + ey, BLACK)
        put(x1 + 2 * ex, y1 + 2 * ey, WHITE)
    for line in strokes:
        for x, y in line:
            put(x, y, WHITE)

    for stars, reach in ((SMALL_STARS, 1), (LARGE_STARS, 2)):
        for x, y in (tuple(round(v) for v in on_display(s)) for s in stars):
            for dy in range(-reach, reach + 1):
                for dx in range(-reach, reach + 1):
                    if abs(dx) + abs(dy) <= reach + 1:
                        put(x + dx, y + dy, WHITE if abs(dx) + abs(dy) < reach else BLACK)
    image.save(ACCENTS)


if __name__ == "__main__":
    main()
