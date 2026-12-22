"""Game info and artwork from the databases each loader's community uses,
kept in a cache folder on this computer.

  Wii, GameCube   GameTDB: wiitdb.xml (titles, synopsis, players,
                  controllers...) and art.gametdb.com (3D/2D/full covers, discs)
  PS2             covers: xlenore/ps2-covers; screenshots and title screens:
                  libretro-thumbnails (by Redump name)
  N64             n64-tools/n64-flashcart-menu-metadata, the metadata
                  N64FlashcartMenu reads from menu/metadata/
  Dreamcast       openMenu's own databases (mrneo240/openMenu_metadb and
                  openMenu_imagedb): per-disc info and box art, and the
                  BOX.DAT / ICON.DAT / META.DAT GD MENU Card Manager builds
                  openMenu with
"""

import io
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from . import common

UA = {"User-Agent": "RetroShelf/1.1"}
WEEK = 7 * 86400
_lock = threading.Lock()
_mem = {}


def cache_dir(*sub):
    d = os.path.join(common.settings_dir(), "cache", *sub)
    os.makedirs(d, exist_ok=True)
    return d


def get(url, timeout=30):
    """Bytes, or None for a 404. Raises OSError when the site can't be reached."""
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return None
        raise OSError(f"{urllib.parse.urlparse(url).netloc} answered {e.code}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise OSError(f"could not reach {urllib.parse.urlparse(url).netloc}: {getattr(e, 'reason', e)}")


def cached(url, name, max_age=None, sub="files"):
    """A download kept in the cache (None = kept for good). Missing files
    (404) are remembered for a week so they are not asked for again."""
    p = os.path.join(cache_dir(sub), name)
    miss = p + ".missing"
    if os.path.exists(p) and (max_age is None or time.time() - os.path.getmtime(p) < max_age):
        return p
    if os.path.exists(miss) and time.time() - os.path.getmtime(miss) < WEEK:
        return None
    data = get(url)
    if data is None:
        open(miss, "w").close()
        return None
    with open(p + ".tmp", "wb") as f:
        f.write(data)
    os.replace(p + ".tmp", p)
    return p


def fit(src, dst, size, fmt=None):
    """Copies an image, scaled to fit size (w, h) when Pillow is there."""
    try:
        from PIL import Image
        im = Image.open(src)
        im = im.convert("RGBA") if im.mode in ("P", "LA", "RGBA") else im.convert("RGB")
        if size:
            im.thumbnail(size, Image.LANCZOS)
        fmt = fmt or ("PNG" if dst.lower().endswith(".png") else "JPEG")
        if fmt == "JPEG" and im.mode == "RGBA":
            bg = Image.new("RGB", im.size, (0, 0, 0))
            bg.paste(im, mask=im.split()[3])
            im = bg
        im.save(dst, fmt, quality=90) if fmt == "JPEG" else im.save(dst, fmt)
    except Exception:
        import shutil
        shutil.copyfile(src, dst)


# ---------------------------------------------------------------- Wii / GameCube: GameTDB

def wiitdb_path():
    return cached("https://www.gametdb.com/wiitdb.zip?LANG=EN", "wiitdb.zip", WEEK)


def wiitdb(fresh=False):
    """{ID: info} from GameTDB's wiitdb.xml (parsed once, kept as JSON)."""
    with _lock:
        if "wiitdb" in _mem and not fresh:
            return _mem["wiitdb"]
        idx = os.path.join(cache_dir("files"), "wiitdb-index.json")
        zp = os.path.join(cache_dir("files"), "wiitdb.zip")
        if fresh and os.path.exists(zp):
            os.utime(zp, (0, 0))
        try:
            zp = wiitdb_path()
        except OSError:
            if not os.path.exists(zp):
                raise
        if zp and os.path.exists(idx) and os.path.getmtime(idx) >= os.path.getmtime(zp):
            _mem["wiitdb"] = json.load(open(idx, encoding="utf-8"))
            return _mem["wiitdb"]
        out = {}
        if zp:
            with zipfile.ZipFile(zp) as z:
                name = next(n for n in z.namelist() if n.endswith(".xml"))
                with z.open(name) as f:
                    for _, el in ET.iterparse(f):
                        if el.tag != "game":
                            continue
                        gid = el.findtext("id") or ""
                        loc = next((l for l in el.findall("locale") if l.get("lang") == "EN"), None)
                        date = el.find("date")
                        inp = el.find("input")
                        rating = el.find("rating")
                        out[gid] = {
                            "title": (loc.findtext("title") if loc is not None else "") or el.get("name", ""),
                            "synopsis": ((loc.findtext("synopsis") if loc is not None else "") or "").strip(),
                            "developer": el.findtext("developer") or "",
                            "publisher": el.findtext("publisher") or "",
                            "date": "-".join(x for x in (date.get("year"), date.get("month"), date.get("day")) if x)
                            if date is not None else "",
                            "genre": (el.findtext("genre") or "").replace(",", ", "),
                            "players": inp.get("players", "") if inp is not None else "",
                            "controls": [(c.get("type"), c.get("required") == "true") for c in inp.findall("control")]
                            if inp is not None else [],
                            "rating": f"{rating.get('type')} {rating.get('value')}" if rating is not None and rating.get("value") else "",
                            "region": el.findtext("region") or "",
                        }
                        el.clear()
            json.dump(out, open(idx, "w", encoding="utf-8"))
        _mem["wiitdb"] = out
        return out


GAMETDB_LANG = {"E": ["US"], "N": ["US"], "J": ["JA"], "K": ["KO"], "Q": ["KO"], "T": ["KO"], "W": ["ZH"],
                "P": ["EN", "FR", "DE", "ES", "IT", "NL"], "D": ["DE", "EN"], "F": ["FR", "EN"], "S": ["ES", "EN"],
                "I": ["IT", "EN"], "H": ["NL", "EN"], "X": ["EN"], "Y": ["EN"], "U": ["AU", "EN"]}
GAMETDB_KIND = {"cover3D": "cover3D", "cover": "cover", "full": "coverfullHQ", "disc": "disc"}


def gametdb_art(gid, kind):
    """Path of a cached GameTDB image (kind: cover3D, cover, full, disc), or None."""
    for lang in GAMETDB_LANG.get(gid[3], ["EN"]) + ["EN", "US", "other"]:
        for k in ([GAMETDB_KIND[kind], "coverfull"] if kind == "full" else [GAMETDB_KIND[kind]]):
            p = cached(f"https://art.gametdb.com/wii/{k}/{lang}/{gid}.png", f"{k}-{lang}-{gid}.png", sub="wii-art")
            if p:
                return p
    return None


CONTROL_NAMES = {"wiimote": "Wii Remote", "nunchuk": "Nunchuk", "classiccontroller": "Classic Controller",
                 "gamecube": "GameCube controller", "balanceboard": "Balance Board", "wiispeak": "Wii Speak",
                 "zapper": "Zapper", "wheel": "Wii Wheel", "motionplus": "Wii MotionPlus", "microphone": "Microphone",
                 "guitar": "Guitar", "drums": "Drums", "dancepad": "Dance mat", "keyboard": "Keyboard",
                 "udraw": "uDraw tablet", "infinitybase": "Disney Infinity base", "skylanders": "Portal of Power"}


def wii_fields(info):
    """GameTDB's info as [label, text] rows for the page."""
    f = []
    if info.get("developer") or info.get("publisher"):
        f.append(["Made by", " / ".join(x for x in (info.get("developer"), info.get("publisher")) if x)])
    if info.get("date"):
        f.append(["Released", info["date"]])
    if info.get("genre"):
        f.append(["Genre", info["genre"]])
    if info.get("players"):
        f.append(["Players", info["players"]])
    if info.get("controls"):
        req = [CONTROL_NAMES.get(t, t) for t, r in info["controls"] if r]
        opt = [CONTROL_NAMES.get(t, t) for t, r in info["controls"] if not r]
        f.append(["Controllers", ", ".join(req) + (f" (optional: {', '.join(opt)})" if opt else "")])
    if info.get("rating"):
        f.append(["Rating", info["rating"]])
    return f


# ---------------------------------------------------------------- N64: the menu's metadata

N64_REPO = "https://raw.githubusercontent.com/n64-tools/n64-flashcart-menu-metadata/main/metadata/"
N64_FILES = ("metadata.ini", "description.txt", "boxart_front.png", "boxart_back.png", "boxart_top.png",
             "boxart_bottom.png", "boxart_left.png", "boxart_right.png", "gamepak_front.png", "gamepak_back.png")


def n64_dir(code):
    """menu/metadata/N/G/E/E for game code NGEE."""
    return "/".join(code[:4])


def n64_meta(code):
    """Downloads a game's metadata folder into the cache: the folder, or None.
    Region E stands in for others when theirs is missing."""
    if len(code) != 4 or not all(c.isalnum() for c in code):
        return None
    for c in ([code] + ([code[:3] + "E"] if code[3] != "E" else [])):
        sub = os.path.join("n64-meta", *c)
        d = cache_dir(sub)
        if os.path.exists(os.path.join(d, ".none")) and time.time() - os.path.getmtime(os.path.join(d, ".none")) < WEEK:
            continue
        if not os.path.exists(os.path.join(d, "metadata.ini")):
            ini = get(N64_REPO + n64_dir(c) + "/metadata.ini")
            if ini is None:
                open(os.path.join(d, ".none"), "w").close()
                continue
            for f in N64_FILES[1:]:
                data = get(N64_REPO + n64_dir(c) + "/" + f)
                if data is not None:
                    open(os.path.join(d, f), "wb").write(data)
            open(os.path.join(d, "metadata.ini"), "wb").write(ini)
        return d
    return None


def read_n64_folder(d):
    """{title, synopsis, fields, cover} from a metadata folder (cache or card)."""
    if not d or not os.path.exists(os.path.join(d, "metadata.ini")):
        return None
    meta = {}
    sec = ""
    for line in open(os.path.join(d, "metadata.ini"), encoding="utf-8", errors="replace"):
        line = line.strip()
        if line.startswith("["):
            sec = line.strip("[]")
        elif "=" in line and not line.startswith(";") and sec == "meta":
            k, v = line.split("=", 1)
            meta[k.strip()] = v.strip()
    syn = ""
    p = os.path.join(d, meta.get("long-desc") or "description.txt")
    if os.path.exists(p):
        syn = open(p, encoding="utf-8", errors="replace").read().strip()
    fields = []
    if meta.get("author"):
        fields.append(["Made by", meta["author"].replace(" | ", " / ")])
    if meta.get("release-date"):
        fields.append(["Released", meta["release-date"]])
    if meta.get("num-players"):
        fields.append(["Players", meta["num-players"]])
    if meta.get("age-rating"):
        fields.append(["Age", meta["age-rating"] + "+"])
    cover = os.path.join(d, "boxart_front.png")
    return {"title": meta.get("name", ""), "synopsis": syn or meta.get("short-desc", ""), "fields": fields,
            "cover": cover if os.path.exists(cover) else ""}


# ---------------------------------------------------------------- Dreamcast: openMenu's databases

OM_META = "https://raw.githubusercontent.com/mrneo240/openMenu_metadb/main/"
OM_IMG = "https://raw.githubusercontent.com/mrneo240/openMenu_imagedb/main/"
OM_REGIONS = [("meta_usa_in", "USA_input", "product_usa.csv"), ("meta_pal_in", "PAL_input", "product_pal.csv"),
              ("meta_jap_in", "JAP_input", "product_jap.csv"), ("meta_ex_in", "EX_input", "product_ex.csv"),
              ("meta_hb_in", "HB_input", "product_hb.csv"), ("meta_aw_in", "AW_NTSC_input", "product_aw.csv")]
OM_ACCESSORIES = {"JUMP": "Rumble Pack", "KEY": "Keyboard", "VGA": "VGA", "MS": "Mouse", "OLE": "Maracas",
                  "RACE": "Racing wheel", "ARC": "Arcade stick", "GUN": "Light gun", "FISH": "Fishing rod",
                  "MIC": "Microphone", "MOD": "Modem", "VMU": "VMU", "PURU": "Rumble Pack", "MOUSE": "Mouse"}


def dc_serial(product):
    """openMenu's key for a disc: the IP.BIN product number without - or spaces."""
    return re.sub(r"[\s\-]", "", product or "").upper()


def _om_catalogue():
    """{serial: (input folder, image name)} from openMenu_imagedb's catalogues."""
    if "om_cat" in _mem:
        return _mem["om_cat"]
    out = {}
    for _, folder, csv in OM_REGIONS:
        p = cached(OM_IMG + "catalogues/" + csv, "om-" + csv, WEEK, sub="dc")
        if not p:
            continue
        for line in open(p, encoding="utf-8", errors="replace"):
            if "," not in line:
                continue
            name, serial = line.rstrip("\n").rsplit(",", 1)
            serial = serial.replace(".pvr", "").strip().upper()
            out.setdefault(serial, (folder, name.replace(".pvr", ".png")))
    _mem["om_cat"] = out
    return out


def dc_info(product):
    """{title?, synopsis, fields, cover} for a disc from openMenu's databases."""
    s = dc_serial(product)
    if not s:
        return None
    keys = [s] + ([s[1:]] if s.startswith("T") and s[1:2].isdigit() else [])
    meta = {}
    for k in keys:
        for mfolder, _, _ in OM_REGIONS:
            p = cached(f"{OM_META}{mfolder}/{k}.txt", f"meta-{mfolder}-{k}.txt", sub="dc")
            if p:
                for line in open(p, encoding="utf-8", errors="replace"):
                    if "=" in line:
                        a, b = line.split("=", 1)
                        meta[a.strip()] = b.strip()
                break
        if meta:
            break
    cover = ""
    cat = _om_catalogue()
    hit = next((cat[k] for k in keys if k in cat), None)
    title = ""
    if hit:
        folder, img = hit
        title = re.sub(r"\s*\([^)]*\)", "", img[:-4]).strip()
        p = cached(OM_IMG + folder + "/" + urllib.parse.quote(img), f"box-{s}.png", sub="dc")
        cover = p or ""
    if not meta and not cover:
        return None
    fields = []
    if meta.get("genre"):
        fields.append(["Genre", meta["genre"]])
    if meta.get("num_players"):
        fields.append(["Players", meta["num_players"]])
    if meta.get("accessories"):
        fields.append(["Works with", ", ".join(OM_ACCESSORIES.get(a, a) for a in meta["accessories"].split("+") if a)])
    if meta.get("vmu_blocks") and meta["vmu_blocks"] != "0":
        fields.append(["VMU blocks", meta["vmu_blocks"]])
    if meta.get("network") == "1":
        fields.append(["Online", "yes"])
    return {"title": title, "synopsis": meta.get("description", ""), "fields": fields, "cover": cover}


OM_DATS = [("BOX.DAT", "https://github.com/mrneo240/openMenu_imagedb/releases/latest/download/BOX.DAT"),
           ("ICON.DAT", "https://github.com/mrneo240/openMenu_imagedb/releases/latest/download/ICON.DAT"),
           ("META.DAT", "https://github.com/mrneo240/openMenu_metadb/releases/latest/download/META.DAT")]


# ---------------------------------------------------------------- PS2

def _libretro_name(name):
    return re.sub(r'[&*/:`<>?\\|"]', "_", name)


def libretro_index(system):
    """{folder: [names]} of a libretro-thumbnails repository (fetched once a
    week through GitHub's API), or {} when it can't be had."""
    key = "lr-" + system
    if key in _mem:
        return _mem[key]
    out = {}
    try:
        p = cached(f"https://api.github.com/repos/libretro-thumbnails/{system}/git/trees/master?recursive=1",
                   f"libretro-{system}.json", WEEK, sub="files")
        if p:
            for e in json.load(open(p, encoding="utf-8")).get("tree", []):
                path = e.get("path", "")
                if path.endswith(".png") and "/" in path:
                    folder, name = path.split("/", 1)
                    out.setdefault(folder, []).append(name[:-4])
    except (OSError, ValueError):
        out = {}
    _mem[key] = out
    return out


def _base(name):
    return re.sub(r"[^a-z0-9]", "", name.split("(")[0].lower())


def libretro_pick(system, folder, wanted):
    """The libretro name that best fits a Redump/No-Intro name: the same
    title, and the most region and version tags in common."""
    names = libretro_index(system).get(folder)
    if not names:
        return _libretro_name(wanted)
    w = _libretro_name(wanted)
    if w in names:
        return w
    base = _base(wanted)
    tags = set(t.strip().lower() for g in re.findall(r"\(([^)]*)\)", wanted) for t in g.split(","))
    best, score = None, -1
    for n in names:
        if _base(n) != base:
            continue
        nt = set(t.strip().lower() for g in re.findall(r"\(([^)]*)\)", n) for t in g.split(","))
        sc = len(tags & nt) * 10 - len(nt - tags)
        if sc > score:
            best, score = n, sc
    return best


def ps2_art(gid, redump_name, kind):
    """Cached image for an OPL game ID. kind: COV (front cover), SCR
    (screenshot), SCR2 (title screen)."""
    if kind == "COV":
        serial = gid.replace("_", "-").replace(".", "")
        for variant in ("default", "3d"):
            p = cached(f"https://raw.githubusercontent.com/xlenore/ps2-covers/main/covers/{variant}/{serial}.jpg",
                       f"cov-{variant}-{serial}.jpg", sub="ps2-art")
            if p:
                return p
        kind_dir = "Named_Boxarts"
    else:
        kind_dir = {"SCR": "Named_Snaps", "SCR2": "Named_Titles"}[kind]
    if not redump_name:
        return None
    n = libretro_pick("Sony_-_PlayStation_2", kind_dir, redump_name)
    if not n:
        return None
    return cached("https://raw.githubusercontent.com/libretro-thumbnails/Sony_-_PlayStation_2/master/"
                  f"{kind_dir}/{urllib.parse.quote(n)}.png", f"{kind_dir}-{n}.png", sub="ps2-art")
