"""N64: ROMs onto the SummerCart64's SD card, and the n64ra menu
(N64FlashcartMenu with achievements) as the card's sc64menu.n64.

ROMs go into a folder on the card (N64 by default), as .z64 (big-endian,
the N64's own byte order; .v64 and .n64 dumps are turned around on the
way). The hash RetroAchievements uses is of the z64 order either way.
"""

import os
import re
import shutil
import urllib.request

from . import common, ra, rahash
from .common import JOB

MENU_URL = "https://github.com/croissantpigbear/n64ra/releases/latest/download/sc64menu.n64"
EXTS = (".z64", ".n64", ".v64")
STATE = {"src": "", "sd": "", "folder": "N64", "games": [], "scanned": False, "report": ""}


def probe(path):
    """A game dict from a ROM's header, or None when it is not an N64 ROM."""
    try:
        with open(path, "rb") as f:
            head = f.read(0x40)
        size = os.path.getsize(path)
    except OSError:
        return None
    if len(head) < 0x40:
        return None
    kind = rahash.n64_kind(head[0])
    if kind not in ("z64", "v64", "n64"):
        return None
    h = rahash.n64_to_z64(head, kind)
    title = h[0x20:0x34].decode("latin-1", "replace").strip("\0 ")
    code = h[0x3B:0x3F].decode("latin-1", "replace")
    return {"path": path, "file": os.path.basename(path), "kind": kind, "size": size, "title": title,
            "code": code, "rev": h[0x3F]}


def _clean_stem(stem):
    s = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", stem).strip()
    return s or stem


def dest_name(g):
    t = g.get("ra_title") or _clean_stem(os.path.splitext(g["file"])[0]) or g["title"]
    return (common.clean_name(t) or g["code"] or "ROM") + ".z64"


def _there(g, sd, folder):
    """Where this ROM is on the card, under any name, or ""."""
    if not sd:
        return ""
    d = os.path.join(sd, folder)
    p = os.path.join(d, dest_name(g))
    if os.path.exists(p):
        return p
    try:
        for n in os.listdir(d):
            q = os.path.join(d, n)
            if n.lower().endswith(EXTS) and os.path.getsize(q) == g["size"] and rahash.n64(q) == g["hash"]:
                return q
    except OSError:
        pass
    return ""


def scan(src, sd, folder):
    """Lists the ROMs in a folder and asks RetroAchievements about each."""
    STATE.update(src=src, sd=sd, folder=folder or "N64", games=[], scanned=False, report="")
    found = []
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if root[len(src):].count(os.sep) >= 3:
            dirs[:] = []
        found += [os.path.join(root, f) for f in sorted(files) if f.lower().endswith(EXTS) and not f.startswith(".")]
    games = []
    for i, p in enumerate(found):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Reading {os.path.basename(p)}", i, len(found))
        g = probe(p)
        if g is None:
            continue
        g["hash"] = rahash.n64(p) or ""
        g["dup"] = any(x["hash"] == g["hash"] for x in games)
        r = ra.check("n64", g["hash"], titles=[_clean_stem(os.path.splitext(g["file"])[0]), g["title"]])
        g.update(i=len(games), ra=r, ra_note=ra.note(r), ra_title=r["title"] if r["state"] == "supported" else "",
                 state="found", note="", done=0, total=0)
        g["there"] = _there(g, sd, STATE["folder"])
        games.append(g)
        STATE["games"] = games
    STATE["scanned"] = True
    return f"Found {len(games)} ROM{'s' if len(games) != 1 else ''}."


def find_menu():
    home = os.path.expanduser("~")
    for p in (os.path.join(common.HERE, "data", "sc64menu.n64"),
              os.path.join(home, "Downloads", "sc64menu.n64"),
              os.path.join(home, "github", "n64ra", "menu", "sc64menu.n64")):
        if os.path.exists(p):
            return p
    return ""


def install_menu(sd):
    """Puts the n64ra menu on the card, from this computer or its release page.
    The menu that was there is kept."""
    src = find_menu()
    dst = os.path.join(sd, "sc64menu.n64")
    tmp = dst + ".download"
    if not src:
        JOB.say("Downloading the n64ra menu")
        try:
            req = urllib.request.Request(MENU_URL, headers={"User-Agent": "RetroShelf/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as o:
                shutil.copyfileobj(r, o)
            src = tmp
        except Exception as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return (f"Could not get the n64ra menu ({e}). Put sc64menu.n64 from the n64ra release in your "
                    "Downloads folder and try again.")
    kept = dst + ".before-n64ra"
    if os.path.exists(dst) and not os.path.exists(kept):
        shutil.copyfile(dst, kept)
    shutil.copyfile(src, dst)
    if src == tmp:
        os.remove(tmp)
    return "The n64ra menu is on the card (sc64menu.n64)" + \
        (f"; the old one is kept as {os.path.basename(kept)}." if os.path.exists(kept) else ".")


def install(sd, folder, sel, menu):
    """Copies the selected ROMs to the card as .z64 and checks each copy's hash;
    with menu, the n64ra menu too."""
    STATE.update(sd=sd, folder=folder or "N64", report="")
    d = os.path.join(sd, STATE["folder"])
    todo = [g for g in STATE["games"] if g["i"] in sel and not g["dup"]]
    done = failed = 0
    for n, g in enumerate(todo):
        if JOB.cancel.is_set():
            break
        g["there"] = _there(g, sd, STATE["folder"])
        if g["there"]:
            continue
        g["state"] = "working"
        JOB.say(f"Copying {g.get('ra_title') or g['title']}", n, len(todo))
        dst = os.path.join(d, dest_name(g))
        try:
            os.makedirs(d, exist_ok=True)
            if shutil.disk_usage(sd).free < g["size"] + (4 << 20):
                raise RuntimeError("not enough room on the card")
            g["total"], g["done"] = g["size"], 0
            with open(g["path"], "rb") as i, open(dst, "wb") as o:
                while True:
                    if JOB.cancel.is_set():
                        raise InterruptedError("stopped")
                    b = i.read(1 << 20)
                    if not b:
                        break
                    o.write(rahash.n64_to_z64(b, g["kind"]))
                    g["done"] += len(b)
            if rahash.n64(dst) != g["hash"]:
                raise RuntimeError("the copy does not read back the same; try again")
            g["state"], g["there"] = "done", dst
            g["note"] = f"{STATE['folder']}/{os.path.basename(dst)}" + \
                ("" if g["ra"]["state"] == "supported" else " (no achievements with this ROM)")
            done += 1
        except Exception as e:
            try:
                os.remove(dst)
            except OSError:
                pass
            g["state"], g["note"] = "failed", str(e)
            failed += 1
    if menu and not JOB.cancel.is_set():
        STATE["report"] = install_menu(sd)
    parts = [f"{done} copied"] if todo else []
    if failed:
        parts.append(f"{failed} could not be (see their notes)")
    if menu:
        parts.append("menu installed" if "is on the card" in STATE["report"] else "menu not installed")
    return "Finished: " + ", ".join(parts) + "." if parts else "Nothing to do."


def view():
    games = [{k: g.get(k) for k in ("i", "file", "path", "kind", "size", "title", "code", "there", "dup", "state",
                                    "note", "done", "total", "ra_note", "ra_title")}
             | {"ra": g["ra"].get("state"), "ra_game": g["ra"].get("game", 0), "dest": dest_name(g)}
             for g in STATE["games"]]
    menu = ""
    if STATE["sd"]:
        p = os.path.join(STATE["sd"], "sc64menu.n64")
        menu = "present" if os.path.exists(p) else "missing"
    return {"src": STATE["src"], "sd": STATE["sd"], "folder": STATE["folder"], "games": games,
            "scanned": STATE["scanned"], "report": STATE["report"], "menu": menu, "menu_local": find_menu()}


# ---------------------------------------------------------------- what is on the card

from . import meta  # noqa: E402

LIB = {"sd": "", "games": [], "loaded": False}


def _card_meta_dir(sd, code):
    for c in ([code] + ([code[:3] + "E"] if len(code) == 4 and code[3] != "E" else [])):
        d = os.path.join(sd, "menu", "metadata", *c)
        if os.path.exists(os.path.join(d, "metadata.ini")):
            return d
    return ""


def open_library(sd):
    """The ROMs on the card and whether RetroAchievements has them."""
    LIB.update(sd=sd, games=[], loaded=False)
    found = []
    for root, dirs, files in os.walk(sd):
        rel = os.path.relpath(root, sd)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (rel == "." and d.lower() == "menu"))
        if rel.count(os.sep) >= 4:
            dirs[:] = []
        found += [os.path.join(root, f) for f in sorted(files, key=str.lower)
                  if f.lower().endswith(EXTS) and not f.startswith(".") and not (rel == "." and f == "sc64menu.n64")]
    games = []
    for i, p in enumerate(found):
        if JOB.cancel.is_set():
            break
        g = probe(p)
        if not g:
            continue
        JOB.say(f"Checking {g['file']}", i, len(found))
        g["key"] = os.path.relpath(p, sd)
        g["hash"] = common.cached_hash("n64", p, rahash.n64)
        r = ra.check("n64", g["hash"], titles=[_clean_stem(os.path.splitext(g["file"])[0]), g["title"]])
        g["ra"], g["ra_note"] = r, ra.note(r)
        games.append(g)
        LIB["games"] = games
    LIB["games"], LIB["loaded"] = games, True
    return f"{len(games)} ROM{'s' if len(games) != 1 else ''} on the card."


def fetch_meta(keys, replace):
    """Info and box art into menu/metadata, where the menu looks for them."""
    sd = LIB["sd"]
    games = [g for g in LIB["games"] if not keys or g["key"] in keys]
    got = missing = 0
    for i, g in enumerate(games):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Info and box art for {g['title'] or g['file']}", i, len(games))
        if _card_meta_dir(sd, g["code"]) and not replace:
            continue
        try:
            src = meta.n64_meta(g["code"])
        except OSError as e:
            raise RuntimeError(str(e))
        if not src:
            missing += 1
            continue
        code = "".join(src.replace("\\", "/").split("/")[-4:])
        dst = os.path.join(sd, "menu", "metadata", *code)
        os.makedirs(dst, exist_ok=True)
        for f in os.listdir(src):
            if not f.startswith("."):
                shutil.copyfile(os.path.join(src, f), os.path.join(dst, f))
        got += 1
    return f"Info and box art for {got} game{'s' if got != 1 else ''} put in menu/metadata" + \
        (f"; {missing} not in the menu's database" if missing else "") + "."


def library_view():
    """What the page shows of the Library tab."""
    out = []
    for g in LIB["games"]:
        info = meta.read_n64_folder(_card_meta_dir(LIB["sd"], g["code"])) or {}
        cached = info or meta.read_n64_folder(os.path.join(meta.cache_dir("n64-meta"), *g["code"])) or {}
        r = g["ra"]
        title = (r.get("title") if r.get("state") == "supported" else "") or \
            _clean_stem(os.path.splitext(g["file"])[0]) or re.sub(r"\s*\(.*$", "", info.get("title", "")).strip()
        out.append({"key": g["key"], "title": title, "sub": " · ".join((g["code"], g["kind"], common.human(g["size"]))),
                    "cover": common.img((info or cached).get("cover", "")), "synopsis": (info or cached).get("synopsis", ""),
                    "fields": (info or cached).get("fields", []) + [["File", g["key"]]],
                    "on_card": bool(info), "ra": r.get("state"), "ra_note": g["ra_note"], "ra_game": r.get("game", 0)})
    out.sort(key=lambda x: x["title"].lower())
    return {"sd": LIB["sd"], "loaded": LIB["loaded"], "games": out}


# ---------------------------------------------------------------- RetroAchievements' names

def ra_plan(keys):
    """ROM files that would take RA's title (the menu lists file names)."""
    out = []
    for g in LIB["games"]:
        if keys and g["key"] not in keys:
            continue
        t = common.ra_title(g.get("ra"))
        if not t:
            continue
        ext = os.path.splitext(g["file"])[1]
        new = common.clean_name(t) + ext
        if new != g["file"]:
            out.append({"key": g["key"], "old": g["file"], "new": new})
    return out


def ra_apply(keys):
    """Renames ROMs to RetroAchievements' titles, as ra_plan() lists them."""
    done, msgs = 0, []
    plan = ra_plan(keys)
    for i, p in enumerate(plan):
        g = next(x for x in LIB["games"] if x["key"] == p["key"])
        dst = os.path.join(os.path.dirname(g["path"]), p["new"])
        JOB.say(f"Renaming {p['old']}", i, len(plan))
        if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(g["path"]):
            msgs.append(f"{p['new']} is already there")
            continue
        try:
            os.rename(g["path"], dst)
            done += 1
        except OSError as e:
            msgs.append(f"{p['old']}: {e}")
    return f"Renamed {done} ROM{'s' if done != 1 else ''} to RetroAchievements' names." + \
        (" Not renamed: " + "; ".join(msgs[:3]) if msgs else "")
