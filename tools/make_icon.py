"""Draws Retro Shelf's icon: game cases on a shelf, in the page's colours."""
from PIL import Image, ImageDraw, ImageFilter
S = 1024
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
# rounded tile with a vertical gradient
grad = Image.new("RGBA", (S, S))
gd = ImageDraw.Draw(grad)
for y in range(S):
    t = y / S
    gd.line([(0, y), (S, y)], fill=(int(18 + (7 - 18) * t), int(58 + (22 - 58) * t), int(99 + (39 - 99) * t), 255))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([40, 40, S - 40, S - 40], radius=200, fill=255)
im.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(im)
d.rounded_rectangle([40, 40, S - 40, S - 40], radius=200, outline=(29, 70, 112, 255), width=10)
# cases: x, width, height, colour
cases = [(170, 120, 420, (127, 212, 255)), (305, 100, 360, (102, 224, 163)), (420, 130, 450, (255, 184, 77)),
         (565, 95, 330, (255, 122, 122)), (675, 105, 390, (220, 236, 248))]
base = 730
for x, w, h, c in cases:
    d.rounded_rectangle([x, base - h, x + w, base], radius=18, fill=c + (255,))
    d.rounded_rectangle([x + 18, base - h + 30, x + w - 18, base - h + 70], radius=8,
                        fill=tuple(int(v * 0.72) for v in c) + (255,))
# a leaning case
lean = Image.new("RGBA", (110, 340), (0, 0, 0, 0))
ImageDraw.Draw(lean).rounded_rectangle([0, 0, 109, 339], radius=18, fill=(102, 224, 163, 255))
lean = lean.rotate(-14, expand=True, resample=Image.BICUBIC)
im.alpha_composite(lean, (772, base - lean.size[1] + 4))
# the shelf
d.rounded_rectangle([130, base, S - 130, base + 56], radius=14, fill=(220, 236, 248, 255))
d.rectangle([130, base + 40, S - 130, base + 56], fill=(127, 166, 198, 255))
im.save("icon.png")
im.resize((256, 256), Image.LANCZOS).save("web/icon.png")
im.save("macos/app-template/Contents/Resources/AppIcon.icns")
im.save("windows/icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("ok")
