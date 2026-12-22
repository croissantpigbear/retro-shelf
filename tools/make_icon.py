"""Draws Retro Shelf's icon: retro consoles on two shelves, in the page's
colours. The consoles are made up: one for each era, no real model.

  python3 tools/make_icon.py          (from the project's folder)"""
from PIL import Image, ImageDraw

S, K = 1024, 3                          # drawn K times bigger
im = Image.new("RGBA", (S * K, S * K), (0, 0, 0, 0))
d = ImageDraw.Draw(im)


def rgb(h, k=1.0):
    return tuple(min(255, int(int(h[i:i + 2], 16) * k)) for i in (0, 2, 4)) + (255,)


def box(x0, y0, x1, y1, r, fill, k=1.0, corners=None):
    d.rounded_rectangle([x0 * K, y0 * K, x1 * K, y1 * K], r * K, fill=rgb(fill, k), corners=corners)


def dot(x, y, r, fill, k=1.0, squash=1.0):
    d.ellipse([(x - r) * K, (y - r * squash) * K, (x + r) * K, (y + r * squash) * K], fill=rgb(fill, k))


def poly(points, fill, k=1.0):
    d.polygon([(x * K, y * K) for x, y in points], fill=rgb(fill, k))


# ---- the tile
grad = Image.new("RGBA", (1, S))
for y in range(S):
    t = y / S
    grad.putpixel((0, y), (int(26 - 18 * t), int(74 - 50 * t), int(124 - 80 * t), 255))
mask = Image.new("L", im.size, 0)
ImageDraw.Draw(mask).rounded_rectangle([40 * K, 40 * K, (S - 40) * K, (S - 40) * K], 200 * K, fill=255)
im.paste(grad.resize(im.size), (0, 0), mask)
d.rounded_rectangle([40 * K, 40 * K, (S - 40) * K, (S - 40) * K], 200 * K, outline=(44, 96, 148, 255), width=10 * K)

BLUE, GREEN, AMBER, RED, PALE, DARK = "7fd4ff", "66e0a3", "ffb84d", "ff7a7a", "dcecf8", "14283c"
UP, DOWN = 462, 822                     # where the two shelves are


def shelf(y):
    box(112, y, S - 112, y + 42, 10, "7fa6c6")
    box(112, y, S - 112, y + 25, 10, PALE, corners=(True, True, False, False))


def shade(x0, x1, y):                   # what a console throws on the shelf
    box(x0, y - 12, x1, y, 6, DARK)


# ---- the 70s: wood front, sloping switch panel, a joystick beside it
shade(166, 474, UP)
poly([(196, 300), (444, 300), (474, 372), (166, 372)], "4a6076")
for x in (226, 262, 378, 414):
    box(x - 7, 318, x + 7, 352, 6, PALE)
box(290, 322, 350, 350, 6, DARK)        # the cartridge's slot,
box(296, 226, 344, 338, 8, RED)         # and the cartridge
box(304, 238, 336, 282, 5, PALE)
box(166, 368, 474, 450, 14, "c9803f")
for y in (388, 408, 428):
    box(180, y, 460, y + 7, 3, "a5642c")
# its joystick
box(520, 396, 632, 450, 14, "5b7288")
box(565, 292, 587, 400, 8, "8ea6bb")
dot(576, 284, 27, RED)
dot(569, 276, 9, "ffb9b9")
dot(610, 412, 11, AMBER, squash=.75)

# ---- the 80s: a front loader, two tones, a power light
shade(676, 868, UP)
box(676, 322, 868, 450, 16, PALE)
box(676, 392, 868, 450, 16, "8ea6bb", corners=(False, False, True, True))
box(696, 340, 848, 378, 8, "5b7288")
box(708, 353, 836, 365, 5, DARK)
dot(702, 421, 9, RED)
box(728, 409, 774, 433, 6, "5b7288")
box(786, 409, 832, 433, 6, "5b7288")

# ---- the 90s: a disc console, its round lid open
shade(150, 540, DOWN)
dot(345, 640, 116, "5b7288")            # the lid, up
dot(345, 640, 100, "44586b")
dot(345, 640, 82, BLUE)                 # the disc shown in it
dot(345, 640, 82, BLUE)
poly([(345, 640), (292, 577), (330, 559)], "d9f3ff")
poly([(345, 640), (398, 703), (360, 721)], "d9f3ff")
dot(345, 640, 27, PALE)
dot(345, 640, 12, "44586b")
box(150, 706, 540, 810, 24, "b9c9d8")
box(150, 706, 540, 734, 14, PALE)
for x in (196, 424):                    # two pad ports
    box(x, 758, x + 70, 788, 8, "5b7288")
    box(x + 10, 768, x + 60, 778, 4, DARK)
dot(315, 772, 13, GREEN)
dot(368, 772, 13, "5b7288")

# ---- the 2000s: on end, a colour of its own, a vent across the top
shade(596, 730, DOWN)
box(606, 540, 720, 812, 30, "2fa77a")
box(606, 540, 640, 812, 30, GREEN, corners=(True, False, False, True))
for y in (572, 594, 616):
    box(656, y, 704, y + 10, 5, "1c6b50")
box(656, 656, 704, 704, 24, PALE)       # its big round button
box(668, 668, 692, 692, 12, "2fa77a")
box(656, 740, 704, 788, 8, DARK)        # and a pad port
box(666, 758, 694, 770, 4, "5b7288")
# its pad, leaning on the wall
box(764, 742, 878, 798, 28, AMBER)
dot(782, 780, 32, AMBER)
dot(860, 780, 32, AMBER)
box(776, 763, 806, 772, 3, DARK)
box(786.5, 752.5, 795.5, 782.5, 3, DARK)
dot(842, 777, 7, RED, .85)
dot(858, 760, 7, DARK)

shelf(UP - 6)
shelf(DOWN - 6)

def scaled():
    return im.resize((S, S), Image.LANCZOS)


big = scaled()

# ---- up to 32 pixels: one console on one shelf
im = Image.new("RGBA", (S * K, S * K), (0, 0, 0, 0))
im.paste(grad.resize(im.size), (0, 0), mask)
d = ImageDraw.Draw(im)
dot(512, 440, 232, "7d95ab")
dot(512, 440, 180, BLUE)
dot(512, 440, 62, PALE)
dot(512, 440, 26, "44586b")
box(170, 500, 854, 726, 44, "b9c9d8")
box(170, 500, 854, 564, 30, PALE)
box(250, 620, 400, 672, 14, DARK)
box(624, 620, 774, 672, 14, DARK)
dot(512, 646, 34, "2fbf77")
box(110, 736, 914, 816, 16, "ffb84d")
small = scaled()

big.save("icon.png")
big.resize((256, 256), Image.LANCZOS).save("web/icon.png")
sizes = [16, 32, 48, 64, 128, 256]
pics = [(small if n <= 32 else big).resize((n, n), Image.LANCZOS) for n in sizes]
pics[-1].save("windows/icon.ico", sizes=[(n, n) for n in sizes], append_images=pics[:-1])
big.save("macos/app-template/Contents/Resources/AppIcon.icns",
         append_images=[small.resize((n, n), Image.LANCZOS) for n in (16, 32)])
print("ok")
