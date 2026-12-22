"""Dreamcast: discs onto GDEMU's SD card, one numbered folder each (02,
03, ...), the way GD MENU Card Manager keeps them:

  NN/disc.gdi + track01.bin, track02.raw, track03.bin...   (GDI)
  NN/disc.cdi                                              (CDI)
  NN/name.txt                                              the title

Folder 01 is openMenu (the menu disc). Retro Shelf leaves it alone: after
adding games, open GD MENU Card Manager and press Save Changes so the menu
lists them. GDI discs are checked against RetroAchievements (CDI images
can't be: rcheevos reads GDI and CUE sheets).
"""

import os
import re
import shutil

from . import common, ra, rahash
from .common import JOB

STATE = {"src": "", "sd": "", "games": [], "scanned": False, "card": []}


def ip_meta(gdi):
    """(title, product number, version) from track 03's IP.BIN, or Nones."""
    t = rahash.open_gdi_track(gdi, 3)
    if t is None:
        return None, None, None
    try:
        b = t.read(t.first, 256)
    finally:
        t.close()
    if b[:16] != b"SEGA SEGAKATANA ":
        return None, None, None
    d = lambda a, n: b[a:a + n].decode("latin-1", "replace").replace("\0", " ").strip()
    return d(0x80, 128), d(0x40, 10), d(0x4A, 6)


def probe(path):
    """A game dict from a .gdi or .cdi, or None. Only a GDI can be hashed."""
    low = path.lower()
    g = {"path": path, "file": os.path.basename(path)}
    if low.endswith(".gdi"):
        rows = rahash.parse_gdi(path)
        files = [os.path.join(os.path.dirname(path), r[4]) for r in rows]
        if not rows or not all(os.path.exists(f) for f in files):
            return None
        g.update(fmt="GDI", rows=rows, files=files, size=sum(os.path.getsize(f) for f in files))
        title, product, version = ip_meta(path)
        g.update(title=title or "", product=product or "", version=version or "")
        try:
            g["hash"] = rahash.dreamcast(path) or ""
        except Exception:
            g["hash"] = ""
    elif low.endswith(".cdi"):
        g.update(fmt="CDI", files=[path], size=os.path.getsize(path), title="", product="", version="", hash="")
    else:
        return None
    return g


def _clean_stem(stem):
    s = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", stem).strip()
    return s or stem


def display_title(g):
    if g.get("ra_title"):
        return g["ra_title"]
    stem = _clean_stem(os.path.splitext(os.path.basename(g["path"]))[0])
    if g["fmt"] == "GDI" and stem.lower() in ("disc", "game", ""):
        stem = _clean_stem(os.path.basename(os.path.dirname(g["path"])))
    return stem or g["title"] or "Game"


def card_games(sd):
    """What is on the card already: [{num, title, product, hash}]."""
    out = []
    try:
        names = os.listdir(sd)
    except OSError:
        return out
    for n in sorted(names):
        if not n.isdigit():
            continue
        d = os.path.join(sd, n)
        if not os.path.isdir(d):
            continue
        title = ""
        try:
            title = open(os.path.join(d, "name.txt"), encoding="utf-8", errors="replace").read().strip()
        except OSError:
            pass
        gdi = os.path.join(d, "disc.gdi")
        product = ""
        if os.path.exists(gdi):
            t, product, _ = ip_meta(gdi)
            title = title or t or ""
        out.append({"num": int(n), "dir": n, "title": title, "product": product or "",
                    "menu": int(n) == 1})
    return out


def scan(src, sd):
    """Lists the discs in a folder and asks RetroAchievements about each."""
    STATE.update(src=src, sd=sd, games=[], scanned=False)
    STATE["card"] = card_games(sd) if sd else []
    found = []
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if root[len(src):].count(os.sep) >= 3:
            dirs[:] = []
        found += [os.path.join(root, f) for f in sorted(files)
                  if f.lower().endswith((".gdi", ".cdi")) and not f.startswith(".")]
    games = []
    for i, p in enumerate(found):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Reading {os.path.basename(p)}", i, len(found))
        g = probe(p)
        if g is None:
            continue
        name = display_title(g)
        if g["fmt"] == "GDI":
            r = ra.check("dc", g["hash"], titles=[name, g["title"]])
            note = ra.note(r)
        else:
            r = {"state": "cdi", "game": 0, "title": ""}
            note = "CDI images can't be checked (RetroAchievements hashes GDI discs)"
        g.update(i=len(games), ra=r, ra_note=note, ra_title=r["title"] if r["state"] == "supported" else "",
                 state="found", note="", done=0, total=0)
        g["name"] = display_title(g)
        g["dup"] = any((x["hash"] and x["hash"] == g["hash"]) or x["path"] == g["path"] for x in games)
        g["there"] = _there(g)
        games.append(g)
        STATE["games"] = games
    STATE["scanned"] = True
    return f"Found {len(games)} disc{'s' if len(games) != 1 else ''}."


def _there(g):
    for c in STATE["card"]:
        if c["menu"]:
            continue
        if g["product"] and c["product"] == g["product"] and \
                ra.squash(c["title"]) in (ra.squash(g["name"]), ra.squash(g["title"])):
            return c["dir"]
        if c["title"] and ra.squash(c["title"]) == ra.squash(g["name"]):
            return c["dir"]
    return ""


def install(sd, sel):
    """Copies the selected discs into the next free numbered folders on the card.
    A folder that did not finish is removed."""
    STATE["sd"] = sd
    STATE["card"] = card_games(sd)
    nums = [c["num"] for c in STATE["card"]]
    nxt = max([1] + nums) + 1
    todo = [g for g in STATE["games"] if g["i"] in sel and not g["dup"]]
    done = failed = 0
    for n, g in enumerate(todo):
        if JOB.cancel.is_set():
            break
        g["there"] = _there(g)
        if g["there"]:
            continue
        g["state"] = "working"
        JOB.say(f"Copying {g['name']}", n, len(todo))
        folder = f"{nxt:02d}"
        d = os.path.join(sd, folder)
        try:
            if os.path.exists(d):
                raise RuntimeError(f"folder {folder} is already on the card")
            if shutil.disk_usage(sd).free < g["size"] + (8 << 20):
                raise RuntimeError("not enough room on the card")
            os.makedirs(d)
            g["total"], g["done"] = g["size"], 0
            if g["fmt"] == "GDI":
                lines = [str(len(g["rows"]))]
                for (num, lba, typ, ssize, f), src in zip(g["rows"], g["files"]):
                    ext = os.path.splitext(f)[1].lower() or (".raw" if typ == 0 else ".bin")
                    newf = f"track{num:02d}{ext}"
                    _copy(g, src, os.path.join(d, newf))
                    lines.append(f"{num} {lba} {typ} {ssize} {newf} 0")
                with open(os.path.join(d, "disc.gdi"), "w", newline="\r\n") as f:
                    f.write("\n".join(lines) + "\n")
                if g["hash"] and rahash.dreamcast(os.path.join(d, "disc.gdi")) != g["hash"]:
                    raise RuntimeError("the copy does not read back the same; try again")
            else:
                _copy(g, g["path"], os.path.join(d, "disc.cdi"))
            with open(os.path.join(d, "name.txt"), "w", encoding="utf-8") as f:
                f.write(g["name"])
            g["state"], g["there"], g["note"] = "done", folder, f"folder {folder}"
            nxt += 1
            done += 1
        except Exception as e:
            shutil.rmtree(d, ignore_errors=True) if os.path.isdir(d) and g["state"] != "done" else None
            g["state"], g["note"] = "failed", str(e)
            failed += 1
    STATE["card"] = card_games(sd)
    parts = [f"{done} copied"]
    if failed:
        parts.append(f"{failed} could not be (see their notes)")
    msg = "Finished: " + ", ".join(parts) + "."
    if done:
        msg += " Now open GD MENU Card Manager and press Save Changes so openMenu lists them."
    return msg


def _copy(g, src, dst):
    with open(src, "rb") as i, open(dst, "wb") as o:
        while True:
            if JOB.cancel.is_set():
                raise InterruptedError("stopped")
            b = i.read(4 << 20)
            if not b:
                break
            o.write(b)
            g["done"] += len(b)


def view():
    games = [{k: g.get(k) for k in ("i", "file", "path", "fmt", "size", "title", "product", "name", "there", "dup",
                                    "state", "note", "done", "total", "ra_note")}
             | {"ra": g["ra"].get("state"), "ra_game": g["ra"].get("game", 0)} for g in STATE["games"]]
    has_menu = any(c["menu"] for c in STATE["card"])
    return {"src": STATE["src"], "sd": STATE["sd"], "games": games, "scanned": STATE["scanned"],
            "card": [c for c in STATE["card"] if not c["menu"]], "has_menu": has_menu}


# ---------------------------------------------------------------- what is on the card

from . import meta, themes  # noqa: E402

LIB = {"sd": "", "games": [], "loaded": False, "note": ""}


def open_library(sd):
    """The games on the card, with info and whether RetroAchievements has them."""
    LIB.update(sd=sd, games=[], loaded=False, note="")
    games = []
    cards = [c for c in card_games(sd) if not c["menu"]]
    for i, c in enumerate(cards):
        if JOB.cancel.is_set():
            break
        d = os.path.join(sd, c["dir"])
        JOB.say(f"Checking {c['title'] or c['dir']}", i, len(cards))
        gdi = os.path.join(d, "disc.gdi")
        serial = ""
        try:
            serial = open(os.path.join(d, "serial.txt"), encoding="utf-8").read().strip()
        except OSError:
            pass
        g = {"key": c["dir"], "dir": c["dir"], "name": c["title"], "product": serial or c["product"],
             "fmt": "GDI" if os.path.exists(gdi) else ("CDI" if os.path.exists(os.path.join(d, "disc.cdi")) else "?"),
             "size": sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d))}
        g["hash"] = common.cached_hash("dc", gdi, rahash.dreamcast) if g["fmt"] == "GDI" else ""
        try:
            g["info"] = meta.dc_info(g["product"]) or {}
        except OSError as e:
            g["info"], LIB["note"] = {}, f"No game info: {e}"
        if g["fmt"] == "GDI":
            r = ra.check("dc", g["hash"], titles=[g["name"], g["info"].get("title", "")])
            note = ra.note(r)
        else:
            r, note = {"state": "cdi", "game": 0}, "CDI images can't be checked"
        g["ra"], g["ra_note"] = r, note
        games.append(g)
        LIB["games"] = games
    LIB["games"], LIB["loaded"] = games, True
    return f"{len(games)} game{'s' if len(games) != 1 else ''} on the card."


def update_openmenu(gdmcm):
    """New box art and info files for openMenu, into GD MENU Card Manager's
    folder. The first ones found there are kept beside them."""
    md = themes.gdmcm_theme_dir(gdmcm)
    if not md:
        raise RuntimeError("Choose GD MENU Card Manager's folder first (the one with tools/openMenu inside).")
    for i, (name, url) in enumerate(meta.OM_DATS):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Downloading {name} (box art and info for openMenu)", i, len(meta.OM_DATS))
        data = meta.get(url, timeout=300)
        if not data:
            raise RuntimeError(f"{name} is not on its release page")
        dst = os.path.join(md, name)
        if os.path.exists(dst) and not os.path.exists(dst + ".before-retro-shelf"):
            shutil.copyfile(dst, dst + ".before-retro-shelf")
        with open(dst + ".tmp", "wb") as f:
            f.write(data)
        os.replace(dst + ".tmp", dst)
    return ("openMenu's box art and info (BOX.DAT, ICON.DAT, META.DAT) are in GD MENU Card Manager. Press Save "
            "Changes there with the GDEMU card in to put them on the card.")


def library_view():
    out = []
    for g in LIB["games"]:
        info, r = g.get("info") or {}, g["ra"]
        title = (r.get("title") if r.get("state") == "supported" else "") or g["name"] or info.get("title") or g["dir"]
        out.append({"key": g["key"], "title": title, "sub": " · ".join(x for x in (f"folder {g['dir']}", g["product"],
                                                                                  g["fmt"], common.human(g["size"])) if x),
                    "cover": common.img(info.get("cover", "")), "synopsis": info.get("synopsis", ""),
                    "fields": info.get("fields", []) + [["Folder", g["dir"]]],
                    "ra": r.get("state"), "ra_note": g["ra_note"], "ra_game": r.get("game", 0)})
    return {"sd": LIB["sd"], "loaded": LIB["loaded"], "note": LIB["note"], "games": out}


# ---------------------------------------------------------------- RetroAchievements' names

def ra_plan(keys):
    """Games whose name.txt would take RA's title (openMenu lists games by
    it, once GD MENU Card Manager saves)."""
    out = []
    for g in LIB["games"]:
        if keys and g["key"] not in keys:
            continue
        t = common.ra_title(g.get("ra"))
        if t and t != g["name"]:
            out.append({"key": g["key"], "old": g["name"] or f"folder {g['dir']}", "new": t})
    return out


def ra_apply(keys):
    plan = ra_plan(keys)
    for i, p in enumerate(plan):
        g = next(x for x in LIB["games"] if x["key"] == p["key"])
        JOB.say(f"Renaming {p['old']}", i, len(plan))
        with open(os.path.join(LIB["sd"], g["dir"], "name.txt"), "w", encoding="utf-8") as f:
            f.write(p["new"])
    n = len(plan)
    return f"Renamed {n} game{'s' if n != 1 else ''} to RetroAchievements' names." + \
        (" Press Save Changes in GD MENU Card Manager so openMenu shows them." if n else "")
