#!/usr/bin/env python3
"""The README's screenshots (docs/*.png): the app's own page, with made-up
games. Every title, ID and cover here is invented, so no game's art ends up
in this repository.

    python3 tools/screenshots.py        needs playwright and its Chromium

The server runs as usual, but its answer about the drives and games is
replaced by demo() below. Nothing on this computer is read or changed."""
import base64
import json
import math
import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
os.environ["HOME"] = tempfile.mkdtemp()      # not this computer's settings or key
from shelf import common, loader, server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

GB = 10 ** 9
NEW = loader.status(tempfile.mkdtemp())["new"]      # the USB Loader GX RA that comes along
# title, two colours, motif
GAMES = [
    ("Attic Detective", "#3b2a5c", "#c9824a", "window"), ("Bramble Kart", "#1f5d46", "#d8c14a", "road"),
    ("Castle Lantern III", "#5a1f2e", "#f0a63c", "castle"), ("Donut Kingdom", "#b04a78", "#ffd9a0", "rings"),
    ("Galaxy Runner 2", "#1b1f5e", "#8d6bff", "planet"), ("Island Racer", "#0f6c8c", "#ffcf6b", "sun"),
    ("Moonlit Garden", "#14324a", "#9fd8b4", "moon"), ("Paper Heroes", "#8c3b2a", "#f6e6c8", "fold"),
    ("Star Farmer", "#243b1c", "#ffd34f", "stars"), ("Tin Robot Rally", "#3a4652", "#ff7a4d", "gear"),
    ("Under the Lighthouse", "#0c3050", "#ffe28a", "beam"), ("Windmill Valley", "#3d7ea6", "#f4efe0", "mill"),
]
SYN = {"Galaxy Runner 2": "Race a borrowed starship across forty small planets, each with its own gravity. "
                          "Collect comet shards, outrun the Rust Fleet and bring the lost lighthouse stars home."}


def cover(i, w=700, h=1000):
    """An invented cover, as a data: address."""
    title, a, b, kind = GAMES[i]
    r = random.Random(i + 3)
    cx, cy, s = w / 2, h * .46, min(w, h) * .3
    p = []

    def circle(x, y, q, fill, o=1.0, extra=""):
        p.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{q:.0f}" fill="{fill}" opacity="{o}" {extra}/>')

    def poly(pts, fill, o=1.0):
        p.append(f'<polygon points="{" ".join(f"{x:.0f},{y:.0f}" for x, y in pts)}" fill="{fill}" opacity="{o}"/>')
    if kind in ("planet", "stars", "moon", "beam"):
        for _ in range(46):
            circle(r.uniform(0, w), r.uniform(0, h * .8), r.uniform(1.5, 5), "#fff", round(r.uniform(.3, .9), 2))
    if kind == "planet":
        circle(cx, cy, s * .75, b)
        circle(cx - s * .2, cy - s * .2, s * .45, "#fff", .18)
        p.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{s * 1.25}" ry="{s * .3}" fill="none" stroke="#fff" '
                 f'stroke-width="16" opacity=".75" transform="rotate(-18 {cx} {cy})"/>')
    elif kind == "moon":
        circle(cx, cy - s * .2, s * .7, "#fdf6d8")
        for k in range(9):
            x = w * (k + .5) / 9
            q = r.uniform(.14, .3) * h
            poly([(x, h * .84 - q), (x - 46, h * .84), (x + 46, h * .84)], b, .75)
    elif kind == "stars":
        for k in range(5):
            x, y, q = w * (.14 + .18 * k), h * (.3 + .16 * (k % 2)), s * (.3 + .1 * (k % 3))
            poly([(x + math.sin(math.pi * j / 5) * (q if j % 2 == 0 else q * .45),
                   y - math.cos(math.pi * j / 5) * (q if j % 2 == 0 else q * .45)) for j in range(10)], b)
        for k in range(7):
            poly([(w * k / 7, h * .84), (w * (k + .5) / 7, h * .62), (w * (k + 1) / 7, h * .84)], "#5f8a3a", .85)
    elif kind == "beam":
        poly([(cx, cy - s * .7), (w, cy - s * 1.35), (w, cy - s * .1)], b, .5)
        poly([(cx - 58, h * .84), (cx + 58, h * .84), (cx + 34, cy - s * .55), (cx - 34, cy - s * .55)], "#f4efe6")
        poly([(cx - 50, cy + s * .7), (cx + 50, cy + s * .7), (cx + 44, cy + s * .35), (cx - 44, cy + s * .35)], "#c8483a")
        circle(cx, cy - s * .7, 48, b)
    elif kind == "rings":
        for x, y, q in ((cx, cy, 1), (w * .16, h * .24, .5), (w * .85, h * .68, .55)):
            p.append(f'<circle cx="{x}" cy="{y}" r="{s * .6 * q}" fill="none" stroke="{b}" stroke-width="{s * .55 * q}"/>')
            for k in range(12):
                t = k * math.pi / 6
                circle(x + math.cos(t) * s * .6 * q, y + math.sin(t) * s * .6 * q, 13 * q, ("#7fd4ff", "#fff", "#ff6b8e")[k % 3])
    elif kind == "castle":
        for x, q in ((-.9, .8), (0, 1.35), (.9, .8)):
            poly([(cx + x * s - 70, h * .84), (cx + x * s + 70, h * .84), (cx + x * s + 70, h * .84 - q * s), (cx + x * s - 70, h * .84 - q * s)], "#2c0f18")
            poly([(cx + x * s - 88, h * .84 - q * s), (cx + x * s + 88, h * .84 - q * s), (cx + x * s, h * .84 - q * s - 130)], b)
            circle(cx + x * s, h * .84 - q * s * .6, 24, "#ffe28a")
    elif kind == "sun":
        circle(cx, cy, s * .8, b)
        for k in range(6):
            p.append(f'<rect x="0" y="{cy + s * (.25 + .24 * k):.0f}" width="{w}" height="{16 + 9 * k}" fill="{a}"/>')
    elif kind == "road":
        poly([(cx - 40, cy - s * .4), (cx + 40, cy - s * .4), (w * .98, h * .84), (w * .02, h * .84)], "#23342c")
        for k in range(5):
            y, q = cy - s * .2 + k * k * 24 + k * 34, 5 + k * 5
            poly([(cx - q, y), (cx + q, y), (cx + q * 1.5, y + 18 + k * 13), (cx - q * 1.5, y + 18 + k * 13)], b)
        circle(w * .78, h * .22, s * .3, b)
    elif kind == "gear":
        for k in range(10):
            p.append(f'<rect x="{cx - 34}" y="{cy - s}" width="68" height="{s * 2}" fill="{b}" transform="rotate({k * 36} {cx} {cy})"/>')
        circle(cx, cy, s * .78, b)
        circle(cx, cy, s * .5, a)
        circle(cx - s * .2, cy - 10, 26, "#fff")
        circle(cx + s * .2, cy - 10, 26, "#fff")
        p.append(f'<rect x="{cx - 55}" y="{cy + 40}" width="110" height="16" fill="#fff"/>')
    elif kind == "mill":
        poly([(cx - 90, h * .84), (cx + 90, h * .84), (cx + 50, cy), (cx - 50, cy)], "#f4efe0")
        for k in range(4):
            p.append(f'<rect x="{cx - 24}" y="{cy - s * 1.15}" width="48" height="{s * 1.05}" fill="#a3432f" transform="rotate({45 + k * 90} {cx} {cy})"/>')
        circle(cx, cy, 26, "#2b2b2b")
    elif kind == "window":
        p.append(f'<rect x="{cx - s * .8}" y="{cy - s}" width="{s * 1.6}" height="{s * 2}" fill="{b}"/>')
        p.append(f'<path d="M{cx} {cy - s}V{cy + s}M{cx - s * .8} {cy}H{cx + s * .8}" stroke="{a}" stroke-width="24"/>')
        circle(cx + s * .5, cy + s * .8, s * .3, "none", 1, 'stroke="#fff" stroke-width="20"')
        p.append(f'<path d="M{cx + s * .72} {cy + s * 1.02}l80 80" stroke="#fff" stroke-width="28"/>')
    else:
        for k in range(4):
            x = w * (.2 + .2 * k)
            poly([(x, cy - s * .6), (x + s * .5, cy + s * .7), (x, cy + s * .4)], b)
            poly([(x, cy - s * .6), (x - s * .4, cy + s * .7), (x, cy + s * .4)], "#d9b98c")
    size = min(74, int(w * 1.55 / len(title))) if len(title) > 12 else 78
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
           f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{a}"/>'
           f'<stop offset="1" stop-color="{b}" stop-opacity=".55"/></linearGradient></defs>'
           f'<rect width="{w}" height="{h}" fill="{a}"/><rect width="{w}" height="{h}" fill="url(#g)"/>{"".join(p)}'
           f'<rect y="{h * .84:.0f}" width="{w}" height="{h * .16 + 1:.0f}" fill="#0b1220"/>'
           f'<text x="{w / 2}" y="{h * .84 + h * .1:.0f}" fill="#fff" font-family="sans-serif" font-weight="700" '
           f'font-size="{size}" text-anchor="middle">{title}</text></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def ra(i, other=(), none=()):
    if i in none:
        return {"ra": "none", "ra_note": "No RetroAchievements set found", "ra_game": 0}
    if i in other:
        return {"ra": "other", "ra_note": "Not a version RetroAchievements supports; it supports: USA (Rev 2)", "ra_game": 0}
    return {"ra": "supported", "ra_note": "RetroAchievements supports this dump (USA)", "ra_game": 0}


def drive(path, name, fs, free, why):
    return {"path": path, "name": name, "fs": fs, "free": free * GB, "total": 500 * GB, "ok": 2, "why": why}


def fields(i, file):
    return [["Made by", "Example Works"], ["Released", f"{2004 + i % 6}"], ["Genre", ("Racing", "Adventure", "Puzzle")[i % 3]],
            ["Players", str(1 + i % 4)], ["File", file]]


def demo(st, c, adding):
    """The server's real answer st, with made-up drives and games."""
    st.update(ra_user="player1", ra_key_set=True, dolphin="nodtool", nkit="nkit2iso", settings={},
              job={"busy": False, "console": "", "label": "", "msg": "", "done": 0, "total": 0})
    if c == "wii":
        st["drives"] = [drive("/games", "GAMES", "FAT32", 212, "FAT32: what USB Loader GX and Nintendont read.")]
        st["sd_drives"] = [drive("/wii-sd", "WII SD", "FAT32", 24, "FAT32: what the Wii reads.")]
        games = []
        for i, (title, *_x) in enumerate(GAMES):
            gid = "Z" + "ABCDEFGHJKLM"[i] + "9E01"
            games.append(dict(ra(i, other=(5,), none=(9,)), key=gid, id=gid, kind="Wii", title=title,
                              sub=f"{gid} · Wii · WBFS · {1.1 + i * .37 % 3:.1f} GB", cover=cover(i), synopsis=SYN.get(title, ""),
                              fields=fields(i, f"wbfs/{title} [{gid}]/{gid}.wbfs"),
                              art={"cover": True, "cover3D": True, "full": True, "disc": True}))
        st["library"] = {"drive": "/games", "sd": "/wii-sd", "loaded": True, "note": "", "games": games}
        new = []
        if adding:
            for n, (title, fmt, state) in enumerate((("Clockwork Orchard", "RVZ", "supported"), ("Harbour Nights", "WBFS", "supported"),
                                                    ("Puddle Jumpers", "ISO", "other"), ("Velvet Volcano", "NKit", "supported"))):
                gid = "Y" + "ABCD"[n] + "7E01"
                new.append(dict(ra(0 if state == "supported" else 1, other=(1,)), i=n, id=gid, kind="Wii", fmt=fmt, disc=0, rev=0,
                                size=int((1.4 + n * .8) * GB), file=f"{title}.{fmt.lower() if fmt != 'NKit' else 'nkit.iso'}", path="",
                                title=title, ra_title="", there="", dup=False, state="found", step="", note="", total=0, done=0,
                                folder=f"{title} [{gid}]"))
            new[0].update(state="done", note=f"wbfs/{new[0]['folder']}")
            new[1].update(state="working", step="Writing", total=int(2.2 * GB), done=int(1.4 * GB))
            for g in new[2:]:
                g["state"] = "waiting"
            st["job"].update(busy=True, console="wii", msg="Putting Harbour Nights on the drive", done=1, total=4)
        st["view"] = {"src": "/Users/you/Games/Wii" if adding else "", "drive": "/games", "sd": "/wii-sd", "scanned": adding,
                      "sdreport": "", "games": new}
        st.update(ips=["192.168.1.20"], sd_target="192.168.1.20",
                  loader={"state": "current", "version": NEW, "new": NEW, "kept": ""})
        for t in st["themes"]:
            t["installed"] = t["id"] == "TrophyNight"
    if c == "ps2":
        st["drives"] = [drive("/opl", "PS2 GAMES", "exFAT", 341, "exFAT: OPL reads it, with no size limit.")]
        games = []
        for i, (title, *_x) in enumerate(GAMES):
            gid = f"SLUS_999.{10 + i}"
            z = i % 3 != 1
            games.append(dict(ra(i, other=(3,), none=(7,)), key=gid, name=title, sub="CD" if i == 6 else "DVD", fmt="ZSO" if z else "ISO",
                              size=int((1.2 + i * .53 % 3) * GB), gid=gid, info="complete", redump="verified", redump_text="verified",
                              redump_detail="", iso=not z, zso=z, cover=cover(i), synopsis=SYN.get(title, ""),
                              fields=fields(i, f"DVD/{title}.{'zso' if z else 'iso'}"), art={}, shots=[]))
        st["view"] = {"root": "/opl", "games": games, "src": "", "incoming": [], "scanned": False}
        for t in st["themes"]:
            t["installed"] = t["id"] == "TrophyNight"
    return st


def main():
    out = os.path.join(ROOT, "docs")
    os.makedirs(out, exist_ok=True)
    common.drives = lambda: []
    _, port = server.serve(18460)
    now = {"adding": False}
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 880}, device_scale_factor=1.5)

        def answer(route):
            c = route.request.url.split("c=")[1].split("&")[0]
            route.fulfill(content_type="application/json", body=json.dumps(demo(server.state(c), c, now["adding"])))
        pg.route("**/api/state*", answer)
        pg.route("**/api/*/library", lambda r: r.fulfill(content_type="application/json", body="{}"))
        pg.goto(f"http://127.0.0.1:{port}/")

        def shot(name, **kw):
            pg.wait_for_timeout(500)
            pg.screenshot(path=os.path.join(out, name), **kw)
            print(name)
        pg.wait_for_selector("#wii-grid .card")
        shot("wii.png")
        pg.click('#wii-grid .card[data-key="ZE9E01"] .cv')
        pg.wait_for_timeout(400)
        shot("details.png")
        pg.keyboard.press("Escape")
        pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        box = pg.locator("section:has(> #wii-themes)").bounding_box()
        shot("themes.png", clip={"x": 30, "y": box["y"] - 30, "width": 1140, "height": box["height"] + 60})
        now["adding"] = True
        pg.reload()
        pg.wait_for_selector("#wii-rows tr")
        pg.evaluate("sel.wii = new Set([1, 2, 3]); render()")    # ticked, as when the user pressed the button
        pg.evaluate("document.getElementById('wii-add').scrollIntoView({block: 'start'}); window.scrollBy(0, -30)")
        shot("add.png")
        now["adding"] = False
        pg.click('nav button[data-tab="ps2"]')
        pg.wait_for_selector("#ps2-grid .card")
        pg.evaluate("window.scrollTo(0, 0)")
        shot("ps2.png")
        b.close()


if __name__ == "__main__":
    main()
