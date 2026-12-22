"""PS2: the OPL folder (DVD/, CD/, CFG/, ART/...), on a USB drive or a
folder UDPFS Server serves.

Add games from a folder (ISO, ZSO, CSO, and CD games as BIN/CUE, turned
into the ISO OPL reads), and keep the library: rename, edit or fetch the
info OPL shows (PS2 OPL CFG Database, libretro, Redump's titles), check
dumps against Redump, compress to ZSO. Every game is checked against
RetroAchievements. Game settings and memory cards are never touched;
changed CFG files are backed up to CFG/info-backup/. This is OPL Library
(udpfs-server) moved into Retro Shelf.
"""

import os
import re
import shutil

from . import common, ra, rahash
from .common import JOB
from .ps2lib import game_info

NAME_MAX = 160                                     # ISO_GAME_NAME_MAX in OPL
BAD_CHARS = '\\/:*?"<>|'
OLD_NAME = re.compile(r"^([A-Z]{4}_\d{3}\.\d{2})\.(.+)$")   # SLUS_202.38.Name.iso
CD_MAX = 750 * 1000 * 1000
INFO_KEYS = ("Title", "Genre", "Release", "Developer", "Publisher", "Description", "PlayersText", "RatingText")

STATE = {"root": "", "games": {}, "src": "", "incoming": [], "scanned": False}


def _cache(name):
    return common.load_json(f"ps2-{name}.json")


def _fresh(cache, path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    c = cache.get(path)
    if c and c[0] == st.st_size and c[1] == int(st.st_mtime):
        return c[2]
    return None


def _store(cache, path, value):
    try:
        st = os.stat(path)
        cache[path] = [st.st_size, int(st.st_mtime), value]
    except OSError:
        pass


# ---------------------------------------------------------------- library

class Game(dict):
    pass


def _files(root, sub, stem):
    d = os.path.join(root, sub)
    fs = [f for f in os.listdir(d) if os.path.splitext(f)[0].lower() == stem.lower()
          and os.path.splitext(f)[1].lower() in game_info.GAME_EXTS]
    fs.sort(key=lambda f: [".iso", ".zso", ".cso"].index(os.path.splitext(f)[1].lower()))
    return fs


def _make(root, sub, fname):
    stem = os.path.splitext(fname)[0]
    m = OLD_NAME.match(stem)
    g = Game(key=f"{sub}/{stem}", sub=sub, stem=stem, prefix=m.group(1) + "." if m else "",
             name=m.group(2) if m else stem, gid=None, info="", redump=None, ra={"state": "checking"},
             ra_note="", hash="")
    _refresh(root, g)
    return g


def _refresh(root, g):
    g["files"] = _files(root, g["sub"], g["stem"])
    d = os.path.join(root, g["sub"])
    g["path"] = os.path.join(d, g["files"][0]) if g["files"] else ""
    g["iso"] = next((os.path.join(d, f) for f in g["files"] if f.lower().endswith(".iso")), "")
    g["fmt"] = " + ".join(os.path.splitext(f)[1][1:].upper() for f in g["files"])
    g["size"] = sum(os.path.getsize(os.path.join(d, f)) for f in g["files"])


def _info_state(root, g):
    if not g["gid"]:
        g["info"] = "no game ID" if g["gid"] is not None else ""
        return
    info = game_info.load_info(root, g["gid"])
    have = [k for k in ("Genre", "Developer", "Release", "Description") if info.get(k)]
    g["info"] = "complete" if len(have) == 4 else (f"{len(have)} of 4 fields" if have else "none")


def open_library(root):
    """Lists the OPL folder at once; game IDs, hashes and RA checks follow
    in the background."""
    STATE.update(root=root, games={})
    for sub in ("DVD", "CD"):
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    for sub, fname, _ in game_info.list_games(root):
        g = _make(root, sub, fname)
        STATE["games"][g["key"]] = g
    common.update_settings(ps2_root=root)
    ids, hashes, red = _cache("ids"), _cache("hashes"), _cache("redump")
    todo = []
    for g in STATE["games"].values():
        g["gid"] = _fresh(ids, g["path"])
        g["hash"] = _fresh(hashes, g["path"]) or ""
        g["redump"] = _fresh(red, g["path"])
        if g["gid"] is None or not g["hash"]:
            todo.append(g)
        _info_state(root, g)
    return todo


def background_ids(todo):
    """Reads the game IDs and hashes that are not known yet, keeps them, and
    asks RetroAchievements about every game."""
    ids, hashes = _cache("ids"), _cache("hashes")
    games = list(STATE["games"].values())
    for i, g in enumerate(todo):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Reading {g['name']}", i, len(todo))
        if g["gid"] is None:
            g["gid"] = game_info.game_id(g["path"]) or ""
            _store(ids, g["path"], g["gid"])
        if not g["hash"]:
            try:
                g["hash"] = rahash.ps2(g["path"]) or ""
            except Exception:
                g["hash"] = ""
            _store(hashes, g["path"], g["hash"])
        _info_state(STATE["root"], g)
    common.save_json("ps2-ids.json", ids)
    common.save_json("ps2-hashes.json", hashes)
    JOB.say("Asking RetroAchievements", 0, len(games))
    for i, g in enumerate(games):
        if JOB.cancel.is_set():
            break
        r = ra.check("ps2", g["hash"], titles=[_clean_stem(g["name"])])
        g["ra"], g["ra_note"] = r, ra.note(r)
        JOB.done = i + 1
    n = len(games)
    return f"{n} game{'s' if n != 1 else ''} in the OPL folder."


def rename(key, new):
    """Renames a game's files (an ISO and its ZSO together), all or none, and
    moves what is remembered about it to the new name."""
    root = STATE["root"]
    g = STATE["games"].get(key)
    if g is None:
        raise RuntimeError("That game is not in the list any more.")
    new = new or ""
    if not new.strip():
        raise RuntimeError("The name cannot be empty.")
    if new != new.strip():
        raise RuntimeError("The name cannot start or end with a space.")
    if len(g["prefix"] + new) > NAME_MAX:
        raise RuntimeError(f"OPL shows names of up to {NAME_MAX} characters.")
    bad = sorted(set(c for c in new if c in BAD_CHARS or ord(c) < 32))
    if bad:
        raise RuntimeError("These characters cannot be in a file name: " + " ".join(bad))
    if new.endswith("."):
        raise RuntimeError("The name cannot end with a dot.")
    d = os.path.join(root, g["sub"])
    for f in os.listdir(d):
        stem, ext = os.path.splitext(f)
        if stem.lower() == (g["prefix"] + new).lower() and stem.lower() != g["stem"].lower() \
                and ext.lower() in game_info.GAME_EXTS:
            raise RuntimeError(f"There is already a game called \"{new}\" in {g['sub']}.")
    done = []
    try:
        for f in g["files"]:
            ext = os.path.splitext(f)[1]
            os.rename(os.path.join(d, f), os.path.join(d, g["prefix"] + new + ext))
            done.append((f, g["prefix"] + new + ext))
    except OSError as e:
        for old, nw in reversed(done):
            try:
                os.rename(os.path.join(d, nw), os.path.join(d, old))
            except OSError:
                pass
        raise RuntimeError(f"Could not rename: {e}. Is the game running from the server, or open elsewhere?")
    old_path = g["path"]
    del STATE["games"][key]
    g["stem"], g["name"] = g["prefix"] + new, new
    g["key"] = f"{g['sub']}/{g['stem']}"
    _refresh(root, g)
    STATE["games"][g["key"]] = g
    for name in ("ids", "hashes", "redump"):
        c = _cache(name)
        if old_path in c:
            c[g["path"]] = c.pop(old_path)
            common.save_json(f"ps2-{name}.json", c)
    return f"Renamed to \"{new}\". In OPL, press Select to refresh the list."


def info_get(key):
    g = STATE["games"].get(key)
    if g is None or not g["gid"]:
        raise RuntimeError("This game's ID is not known (OPL keeps game info per game ID).")
    info = game_info.load_info(STATE["root"], g["gid"])
    return {"gid": g["gid"], "name": g["name"], "info": {k: info.get(k, "") for k in INFO_KEYS}}


def info_save(key, values):
    """Saves the info edited in the page to the .cfg OPL reads. The old file is kept."""
    g = STATE["games"].get(key)
    if g is None or not g["gid"]:
        raise RuntimeError("This game's ID is not known.")
    v = {k: str(values.get(k, "")).strip() for k in ("Title", "Genre", "Release", "Developer", "Publisher",
                                                      "Description")}
    for k, hi in (("Players", 8), ("Rating", 5)):
        t = str(values.get(k + "Text", "")).strip()
        if t and (not t.isdigit() or not 0 <= int(t) <= hi):
            raise RuntimeError(f"{k}: a number from {0 if k == 'Rating' else 1} to {hi}.")
        v[k] = f"{k.lower()}/{t}" if t else ""
        v[k + "Text"] = t
    bdir = game_info.save_info(STATE["root"], g["gid"], v)
    _info_state(STATE["root"], g)
    return f"Saved the info for {g['name']} ({g['gid']})." + (f" The old file is in {bdir}." if bdir else "")


def _pick(keys):
    games = STATE["games"]
    return [games[k] for k in keys if k in games] if keys else list(games.values())


def fetch_info(keys, lang, replace, sources):
    """Fills in the .cfg files from the databases; replace: also what is there."""
    root = STATE["root"]
    games = _pick(keys)
    targets = [(g["sub"], g["files"][0], g["path"]) for g in games if g["files"]]
    if len(sources) > 1:
        JOB.say("Downloading the libretro database (once a week, about 8 MB)…")
    s = game_info.fill(root, lang, replace, cancel=JOB.cancel, games=targets, sources=tuple(sources),
                       progress=lambda i, n, name, st: JOB.say(f"{name}: {st}", i, n))
    for g in games:
        _info_state(root, g)
    text = f"{s['updated']} updated, {s['complete']} already complete, {s['no_entry']} not in any database"
    if s["no_id"]:
        text += f", {s['no_id']} without a game ID"
    if s["errors"]:
        text += f", {s['errors']} could not be downloaded"
    return text + "."


def check_redump(keys, again):
    """Compares games with Redump's list of good dumps. Reads each whole game, so
    the result is kept and only redone with again."""
    games = [g for g in _pick(keys) if again or not g["redump"]]
    if not games:
        return "These games have been checked already (tick 'Check again' to redo them)."
    total = sum(g["size"] for g in games) or 1
    JOB.say("Downloading Redump's list (once a week, about 4 MB)…", 0, total)
    db = game_info.redump_db()
    cache = _cache("redump")
    counts = {"verified": 0, "cd-size": 0, "different": 0, "unknown": 0}
    base = 0
    for g in games:
        if JOB.cancel.is_set():
            break
        if not g["gid"]:
            g["gid"] = game_info.game_id(g["path"]) or ""

        def prog(done, isz, base=base, g=g):
            JOB.say(f"Checking {g['name']}: {done * 100 // max(isz, 1)}%", base + done / max(isz, 1) * g["size"], total)
        try:
            res = game_info.redump_check(g["path"], g["gid"], db, prog, JOB.cancel)
        except Exception as e:
            res = {"state": "error", "text": "could not read", "detail": f"Could not read it: {e}", "name": ""}
        if res["state"] is None:
            break
        g["redump"] = res
        if res["state"] in counts:
            counts[res["state"]] += 1
        _store(cache, g["path"], res)
        common.save_json("ps2-redump.json", cache)
        base += g["size"]
    parts = [f"{counts['verified']} verified"]
    if counts["cd-size"]:
        parts.append(f"{counts['cd-size']} CD games with the right size")
    if counts["different"]:
        parts.append(f"{counts['different']} not matching Redump")
    if counts["unknown"]:
        parts.append(f"{counts['unknown']} not in Redump")
    return "Redump: " + ", ".join(parts) + "."


def compress(keys, delete):
    """ISO to ZSO, checked before it counts. With delete the ISO goes afterwards."""
    try:
        from .ps2lib import zso_tool
    except Exception as e:
        raise RuntimeError(f"The ZSO compressor is not available: {e}")
    games = [g for g in _pick(keys) if g["iso"] and not any(f.lower().endswith(".zso") for f in g["files"])]
    if not games:
        return "Nothing to compress: these games are already ZSO."
    total = sum(os.path.getsize(g["iso"]) for g in games) or 1
    saved, base, n_ok = 0, 0, 0
    for g in games:
        if JOB.cancel.is_set():
            break
        size = os.path.getsize(g["iso"])
        if shutil.disk_usage(STATE["root"]).free < size + (64 << 20):
            return f"{n_ok} compressed; not enough free space for the next one (free some, or tick 'Delete each ISO')."

        def prog(done, sz, phase, base=base, g=g):
            part = done / sz * (0.8 if phase == "compress" else 0.2) + (0.8 if phase == "verify" else 0)
            JOB.say(f"{'Compressing' if phase == 'compress' else 'Checking'} {g['name']}", base + part * sz, total)
        try:
            isz, zsz = zso_tool.compress_iso(g["iso"], progress=prog, cancel=JOB.cancel)
            if delete:
                try:
                    os.remove(g["iso"])
                except OSError:
                    pass
            saved += isz - zsz
            n_ok += 1
        except zso_tool.NotWorthIt:
            pass
        except zso_tool.Cancelled:
            break
        _refresh(STATE["root"], g)
        base += size
    return f"{n_ok} game(s) compressed, {common.human(saved)} saved."


# ---------------------------------------------------------------- adding games

def _bin_of_cue(cue):
    """The data .bin a cue sheet names (first FILE), or ''."""
    try:
        text = open(cue, encoding="latin-1").read()
    except OSError:
        return ""
    m = re.search(r'FILE\s+"([^"]+)"', text) or re.search(r"FILE\s+(\S+)", text)
    return os.path.join(os.path.dirname(cue), m.group(1)) if m else ""


def probe_source(path):
    """An incoming game: {path, file, kind: iso|zso|cso|bin, gid, size, hash, cd}."""
    low = path.lower()
    item = {"path": path, "file": os.path.basename(path)}
    if low.endswith(".cue"):
        b = _bin_of_cue(path)
        if not b or not os.path.exists(b):
            return None
        item.update(kind="bin", data=b, size=os.path.getsize(b))
    elif low.endswith(".bin"):
        item.update(kind="bin", data=path, size=os.path.getsize(path))
    else:
        item.update(kind=low.rsplit(".", 1)[1], data=path, size=os.path.getsize(path))
    if item["kind"] == "bin":
        t = rahash.open_bin_track(item["data"])
        if t is None or t.sector_size == 2048:
            if t:
                t.close()
            return None
        try:
            cnf_sector, _ = rahash.find_file_sector(t, "SYSTEM.CNF")
            cnf = t.read(cnf_sector, 2047).decode("latin-1") if cnf_sector else ""
        finally:
            t.close()
        m = re.search(r"BOOT2\s*=\s*cdrom0:\\*([A-Za-z]{4}[_-]\d{3}\.\d{2})", cnf, re.I)
        if not m:
            return None
        item["gid"] = m.group(1).upper().replace("-", "_")
        item["cd"] = True
        item["hash"] = rahash.ps2(item["data"]) or ""
        item["iso_size"] = item["size"] // t.sector_size * 2048
    else:
        gid = game_info.game_id(path)
        if not gid:
            return None
        item["gid"] = gid
        size = game_info.image_size(path)
        item["iso_size"] = size
        item["cd"] = size <= CD_MAX
        item["hash"] = rahash.ps2(path) or ""
    return item


def scan_source(src):
    """Lists the PS2 discs in a folder that could be added."""
    STATE.update(src=src, incoming=[], scanned=False)
    found = []
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if root[len(src):].count(os.sep) >= 3:
            dirs[:] = []
        cues = {f.lower() for f in files if f.lower().endswith(".cue")}
        for f in sorted(files):
            low = f.lower()
            if f.startswith("."):
                continue
            if low.endswith((".iso", ".zso", ".cso", ".cue")) or \
                    (low.endswith(".bin") and low[:-4] + ".cue" not in cues):
                found.append(os.path.join(root, f))
    have = {g["gid"] for g in STATE["games"].values() if g.get("gid")}
    items = []
    for i, p in enumerate(found):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Reading {os.path.basename(p)}", i, len(found))
        try:
            it = probe_source(p)
        except Exception:
            it = None
        if it is None:
            continue
        stem = os.path.splitext(it["file"])[0]
        it.update(i=len(items), state="found", note="", done=0, total=0, there=it["gid"] in have,
                  dup=any(x["gid"] == it["gid"] for x in items))
        r = ra.check("ps2", it["hash"], titles=[_clean_stem(stem)])
        it["ra"], it["ra_note"] = r, ra.note(r)
        it["name"] = opl_name(r["title"] if r["state"] == "supported" else _clean_stem(stem))
        items.append(it)
        STATE["incoming"] = items
    STATE["scanned"] = True
    return f"Found {len(items)} PS2 game{'s' if len(items) != 1 else ''}."


def _clean_stem(stem):
    """'Game (USA) (En,Fr)' -> 'Game'."""
    s = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", stem).strip()
    return s or stem


def opl_name(title):
    s = common.clean_name(title)
    return s[:NAME_MAX].rstrip(" .") or "Game"


def _bin_to_iso(it, dst):
    """Writes the ISO inside a CD's .bin: the 2048 bytes of data in each sector."""
    t = rahash.open_bin_track(it["data"])
    if t is None:
        raise RuntimeError("could not read the .bin")
    n = it["size"] // t.sector_size
    it["total"], it["done"] = n * 2048, 0
    try:
        with open(dst, "wb") as o:
            chunk = 512
            for s in range(0, n, chunk):
                if JOB.cancel.is_set():
                    raise InterruptedError("stopped")
                k = min(chunk, n - s)
                raw = t.img.pread(s * t.sector_size, k * t.sector_size)
                out = bytearray()
                for j in range(k):
                    a = j * t.sector_size + t.header
                    out += raw[a:a + 2048]
                o.write(out)
                it["done"] += len(out)
    except BaseException:
        try:
            os.remove(dst)
        except OSError:
            pass
        raise
    finally:
        t.close()


def add_games(sel, fetch):
    """Copies the selected discs into the OPL folder, CD or DVD, and checks each
    copy's hash. With fetch it gets their info and art too."""
    root = STATE["root"]
    items = [it for it in STATE["incoming"] if it["i"] in sel and not it["there"] and not it["dup"]]
    added = []
    for n, it in enumerate(items):
        if JOB.cancel.is_set():
            break
        it["state"] = "working"
        JOB.say(f"Adding {it['name']}", n, len(items))
        sub = "CD" if it["cd"] else "DVD"
        ext = ".iso" if it["kind"] in ("iso", "bin") else "." + it["kind"]
        name = it["name"]
        k = 2
        while any(os.path.exists(os.path.join(root, sub, name + e)) for e in game_info.GAME_EXTS):
            name = f"{it['name']} ({k})"
            k += 1
        dst = os.path.join(root, sub, name + ext)
        try:
            need = it.get("iso_size", it["size"]) if it["kind"] == "bin" else it["size"]
            if shutil.disk_usage(root).free < need + (16 << 20):
                raise RuntimeError(f"not enough room ({common.human(shutil.disk_usage(root).free)} free)")
            if it["kind"] == "bin":
                _bin_to_iso(it, dst)
            else:
                it["total"], it["done"] = it["size"], 0
                with open(it["path"], "rb") as i, open(dst, "wb") as o:
                    while True:
                        if JOB.cancel.is_set():
                            raise InterruptedError("stopped")
                        b = i.read(4 << 20)
                        if not b:
                            break
                        o.write(b)
                        it["done"] += len(b)
            if it["hash"] and rahash.ps2(dst) != it["hash"]:
                os.remove(dst)
                raise RuntimeError("the copy does not read back the same; try again")
            it["state"], it["note"] = "done", f"{sub}/{name}{ext}"
            added.append((sub, name + ext, dst))
        except Exception as e:
            try:
                if os.path.exists(dst) and it["state"] != "done":
                    os.remove(dst)
            except OSError:
                pass
            it["state"], it["note"] = "failed", str(e)
    for sub, fname, _ in added:
        g = _make(root, sub, fname)
        STATE["games"][g["key"]] = g
    todo = [g for g in STATE["games"].values() if any(g["path"] == a[2] for a in added)]
    background_ids(todo)
    msg = f"Added {len(added)} game{'s' if len(added) != 1 else ''}."
    if fetch and added and not JOB.cancel.is_set():
        keys = [g["key"] for g in todo]
        try:
            msg += " " + fetch_info(keys, "en", False, ("opl", "libretro", "redump"))
            msg += " " + fetch_art(keys, ["COV", "SCR"], False)
        except Exception as e:
            msg += f" Info and art could not be fetched: {e}"
    for it in STATE["incoming"]:
        it["there"] = it["there"] or it["state"] == "done"
    return msg


def view():
    """What the page shows: the library and the discs that could be added."""
    games = sorted(STATE["games"].values(), key=lambda g: g["name"].lower())
    out = []
    for g in games:
        rd = g.get("redump") or {}
        out.append({"key": g["key"], "name": g["name"], "sub": g["sub"], "fmt": g["fmt"], "size": g["size"],
                    "gid": g["gid"] or "", "info": g["info"], "redump": rd.get("state") or "",
                    "redump_text": rd.get("text", ""), "redump_detail": rd.get("detail", ""),
                    "ra": g["ra"].get("state"), "ra_game": g["ra"].get("game", 0), "ra_note": g["ra_note"],
                    "iso": bool(g["iso"]), "zso": any(f.lower().endswith(".zso") for f in g["files"])} | details(g))
    inc = [{k: it.get(k) for k in ("i", "file", "path", "gid", "name", "size", "cd", "kind", "there", "dup", "state",
                                   "note", "done", "total", "ra_note")} | {"ra": it["ra"].get("state"),
                                                                           "ra_game": it["ra"].get("game", 0)}
           for it in STATE["incoming"]]
    return {"root": STATE["root"], "games": out, "src": STATE["src"], "incoming": inc, "scanned": STATE["scanned"]}


# ---------------------------------------------------------------- art and details

from . import meta  # noqa: E402

ART_KINDS = {"COV": ("Front cover", (140, 200)), "SCR": ("Screenshot", (250, 188)), "SCR2": ("Title screen", (250, 188))}


def art_path(gid, kind):
    for ext in (".jpg", ".png"):
        p = os.path.join(STATE["root"], "ART", f"{gid}_{kind}{ext}")
        if os.path.exists(p):
            return p
    return ""


def details(g):
    """Cover, description and info fields for the page."""
    info = game_info.load_info(STATE["root"], g["gid"]) if g.get("gid") else {}
    f = []
    if info.get("Developer") or info.get("Publisher"):
        f.append(["Made by", " / ".join(x for x in (info.get("Developer"), info.get("Publisher")) if x)])
    for k, label in (("Release", "Released"), ("Genre", "Genre"), ("PlayersText", "Players"), ("RatingText", "Rating")):
        if info.get(k):
            f.append([label, info[k] + ("/5" if k == "RatingText" else "")])
    f.append(["File", f"{g['sub']}/{g['files'][0]}" if g["files"] else ""])
    art = {k: bool(art_path(g["gid"], k)) for k in ART_KINDS} if g.get("gid") else {}
    return {"cover": common.img(art_path(g["gid"], "COV")) if g.get("gid") else "",
            "synopsis": info.get("Description", ""), "fields": f, "art": art,
            "shots": [common.img(art_path(g["gid"], k)) for k in ("SCR", "SCR2") if g.get("gid") and art_path(g["gid"], k)]}


def fetch_art(keys, kinds, replace):
    """Pictures into ART, named and sized as OPL wants them."""
    games = [g for g in _pick(keys) if g.get("gid")]
    if not games:
        return "No games with a game ID to get art for."
    names = {}
    if any(k != "COV" for k in kinds):
        JOB.say("Downloading Redump's list (once a week, about 4 MB)…")
        try:
            db = game_info.redump_db()
            names = {gid: discs[0]["name"] for gid, discs in db["by_id"].items() if discs}
        except OSError:
            pass
    art_dir = os.path.join(STATE["root"], "ART")
    os.makedirs(art_dir, exist_ok=True)
    got = missing = 0
    for i, g in enumerate(games):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Art for {g['name']}", i, len(games))
        for k in kinds:
            have = art_path(g["gid"], k)
            if have and not replace:
                continue
            try:
                src = meta.ps2_art(g["gid"], names.get(g["gid"], ""), k)
            except OSError as e:
                raise RuntimeError(str(e))
            if not src:
                missing += 1
                continue
            if have:
                os.remove(have)
            meta.fit(src, os.path.join(art_dir, f"{g['gid']}_{k}.jpg"), ART_KINDS[k][1])
            got += 1
    return f"{got} picture{'s' if got != 1 else ''} put in ART" + (f"; {missing} not found online" if missing else "") + \
        ". In OPL, turn on Display settings, Display covers."


# ---------------------------------------------------------------- RetroAchievements' names

def ra_plan(keys):
    """[(key, old, new)]: games whose OPL name would become RA's title."""
    out = []
    for g in _pick(keys):
        t = common.ra_title(g.get("ra"))
        new = opl_name(t) if t else ""
        if new and new != g["name"]:
            out.append({"key": g["key"], "old": g["name"], "new": new})
    return out


def ra_apply(keys):
    """Renames games to RetroAchievements' titles, as ra_plan() lists them."""
    done, msgs = 0, []
    plan = ra_plan(keys)
    for i, p in enumerate(plan):
        JOB.say(f"Renaming {p['old']}", i, len(plan))
        try:
            rename(p["key"], p["new"])
            done += 1
        except RuntimeError as e:
            msgs.append(f"{p['old']}: {e}")
    return f"Renamed {done} game{'s' if done != 1 else ''} to RetroAchievements' names." + \
        (" Not renamed: " + "; ".join(msgs[:3]) + ("…" if len(msgs) > 3 else "") if msgs else "") + \
        (" In OPL, press Select to refresh the list." if done else "")
