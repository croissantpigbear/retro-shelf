"""Wii and GameCube: discs onto the USB drive the way USB Loader GX and
Nintendont look for them, and xeRAbora's address onto the SD card.

  wbfs/Title [ID6]/ID6.wbfs (.wbf1...)   Wii, split under 4 GB for FAT32
  games/Title [ID6]/game.iso             GameCube (disc2.iso), Nintendont

A Wii disc is written as WBFS partition by partition: every partition but
the update one whole, and the stretch near the start of the disc that
RetroAchievements' hash reads (rcheevos takes each partition's data offset
from the start of the disc). So the written image hashes as the disc does;
that is checked after writing. The WBFS layout is libwbfs's after a trim
(USB Loader GX's own reader opens it). RVZ/WIA go through nodtool (or
Dolphin's dolphin-tool), NKit through nkit2iso: vendor/tools.
"""

import os
import re
import shutil
import struct
import tempfile

from . import common, ra, rahash
from .common import JOB

WBFS_SHIFT = 21
BLK = 1 << WBFS_SHIFT
PER_DISC = 4482                                   # 143432 * 2 Wii sectors in 2 MB blocks
SPLIT = int(os.environ.get("RETRO_SHELF_SPLIT", 4 * 1024 ** 3 - 32 * 1024))
WII_SL, GC_SIZE = 4699979776, 1459978240

STATE = {"src": "", "drive": "", "sd": "", "games": [], "scanned": False, "sdreport": ""}


# ---------------------------------------------------------------- reading discs

def probe(path):
    """A game dict from a disc image, or None."""
    low = path.lower()
    g = {"path": path, "file": os.path.basename(path), "size": 0}
    try:
        if low.endswith((".rvz", ".wia")):
            with open(path, "rb") as f:
                h = f.read(0x58 + 0x80)
            if len(h) < 0xD8 or h[:4] not in (b"RVZ\x01", b"WIA\x01"):
                return None
            g["fmt"] = "RVZ" if h[0] == ord("R") else "WIA"
            g["disc_size"] = struct.unpack(">Q", h[0x24:0x2C])[0]
            hdr = h[0x58:]
            g["size"] = os.path.getsize(path)
        else:
            img = rahash.open_image(path)
            try:
                hdr = img.pread(0, 0x220)
                g["fmt"] = "WBFS" if isinstance(img, rahash.Wbfs) else "ISO"
                g["size"] = sum(os.path.getsize(p) for p in rahash.wbfs_parts(path)) if g["fmt"] == "WBFS" \
                    else os.path.getsize(path)
            finally:
                img.close()
            if hdr[0x200:0x204] == b"NKIT":
                g["fmt"] = "NKit"
            g["disc_size"] = g["size"] if g["fmt"] == "ISO" else 0
    except (OSError, ValueError, struct.error):
        return None
    if len(hdr) < 0x60:
        return None
    if hdr[0x18:0x1C] == b"\x5D\x1C\x9E\xA3":
        g["kind"] = "Wii"
    elif hdr[0x1C:0x20] == b"\xC2\x33\x9F\x3D":
        g["kind"] = "GameCube"
    else:
        return None
    gid = hdr[:6].decode("ascii", "replace")
    if not all(c.isupper() or c.isdigit() for c in gid):
        return None
    g.update(id=gid, disc=hdr[6], rev=hdr[7],
             title=hdr[0x20:0x60].split(b"\0")[0].decode("latin-1").strip())
    if not g["disc_size"]:
        g["disc_size"] = GC_SIZE if g["kind"] == "GameCube" else WII_SL
    return g


def folder_name(g):
    title = g.get("ra_title") or ""
    if not title:
        try:
            from . import meta
            title = meta.wiitdb().get(g["id"], {}).get("title", "")
        except Exception:
            title = ""
    return f"{common.clean_name(title or g['title']) or g['id']} [{g['id']}]"


def find_on_drive(g, drive):
    """Where this disc already is on the drive, or "". Goes by the ID in the
    folder's name, as the loaders do."""
    if not drive:
        return ""
    base = os.path.join(drive, "games" if g["kind"] == "GameCube" else "wbfs")
    try:
        names = os.listdir(base)
    except OSError:
        return ""
    tag = f"[{g['id']}]"
    for n in names:
        d = os.path.join(base, n)
        if tag in n and os.path.isdir(d):
            files = (["disc2.iso"] if g["disc"] else ["game.iso"]) if g["kind"] == "GameCube" \
                else [g["id"] + ".wbfs", g["id"] + ".iso"]
            for f in files:
                if os.path.exists(os.path.join(d, f)):
                    return os.path.join(d, f)
        if g["kind"] == "Wii" and n in (g["id"] + ".wbfs", g["id"] + ".iso"):
            return d
    return ""


def known_titles(g):
    """Every name we have for a game: GameTDB's, the disc's own, and its
    folder's. The disc's alone isn't enough: some hold a working title or
    capitals run together that no list of games has."""
    out = []
    try:
        from . import meta
        out.append(meta.wiitdb().get(g["id"], {}).get("title", ""))
    except Exception:
        pass
    out.append(g.get("title", ""))
    m = re.match(r"(.+?)\s*\[" + re.escape(g["id"]) + r"\]$", os.path.basename(os.path.dirname(g.get("path", ""))))
    if m:
        out.append(m.group(1))
    return [t for t in out if t]


def check_ra(g):
    if g["kind"] != "Wii":
        g["ra"] = {"state": "gc"}
        g["ra_note"] = "GameCube: plays through Nintendont, not tracked yet"
        return
    r = ra.check("wii", g.get("hash", ""), titles=known_titles(g), gid=g["id"], rev=g["rev"], allow_pick=True)
    g["ra"] = r
    g["ra_title"] = r["title"] if r["game"] else ""
    g["ra_note"] = ra.note(r)


def scan(src, drive):
    """Lists the discs in a folder, then hashes each and asks
    RetroAchievements. The list is shown as soon as it is read."""
    games = []
    STATE.update(src=src, drive=drive, games=games, scanned=False, sdreport="")
    found = []
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if root[len(src):].count(os.sep) >= 3:
            dirs[:] = []
        for f in sorted(files):
            if not f.startswith(".") and f.lower().endswith((".wbfs", ".iso", ".gcm", ".rvz", ".wia")):
                found.append(os.path.join(root, f))
    for i, p in enumerate(found):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Reading {os.path.basename(p)}", i, len(found))
        g = probe(p)
        if g is None:
            continue
        g.update(i=len(games), state="found", note="", step="", done=0, total=0, ra={"state": "checking"},
                 ra_note="Checking…", ra_title="", hash="")
        g["dup"] = any(x["id"] == g["id"] and x["disc"] == g["disc"] for x in games)
        g["there"] = find_on_drive(g, drive)
        games.append(g)
    for i, g in enumerate(games):
        if JOB.cancel.is_set():
            break
        if g["dup"]:
            g["ra_note"] = ""
            continue
        if g["kind"] == "Wii" and g["fmt"] in ("ISO", "WBFS"):
            JOB.say(f"Hashing {g['file']}", i, len(games))
            try:
                g["hash"] = rahash.wii(g["path"]) or ""
            except Exception:
                g["hash"] = ""
        JOB.say(f"Asking RetroAchievements about {g['title']}", i, len(games))
        check_ra(g)
    STATE["scanned"] = True
    return f"Found {len(games)} disc{'s' if len(games) != 1 else ''}."


# ---------------------------------------------------------------- writing WBFS

def usage(img):
    """2 MB blocks to keep (see the module notes)."""
    used = bytearray(PER_DISC)

    def mark(off, n):
        if n <= 0:
            return
        for b in range(off >> WBFS_SHIFT, min(((off + n - 1) >> WBFS_SHIFT) + 1, PER_DISC)):
            used[b] = 1
    mark(0, 0x50000)
    t = img.pread(0x40000, 32)
    parts = 0
    for grp in range(4):
        count, at = struct.unpack(">II", t[grp * 8:grp * 8 + 8])
        at <<= 2
        if count > 64:
            raise ValueError("the partition table makes no sense")
        for i in range(count):
            poff, ptype = struct.unpack(">II", img.pread(at + i * 8, 8))
            poff <<= 2
            if ptype == 1:
                continue  # the update partition: the loader does not use it
            doff, dsize = struct.unpack(">II", img.pread(poff + 0x2B8, 8))
            doff, dsize = doff << 2, dsize << 2
            if doff == 0 or poff + doff + dsize > PER_DISC << WBFS_SHIFT:
                raise ValueError("a partition reaches past the end of the disc")
            mark(poff, doff + dsize)
            mark(doff, min(dsize // 0x8000, 1024) * 0x8000)  # what RA's hash reads
            parts += 1
    if not parts:
        raise ValueError("the disc has no game partition")
    if isinstance(img, rahash.Wbfs):
        for b in range(1, PER_DISC):
            if used[b] and not img.present(b << WBFS_SHIFT, BLK):
                used[b] = 0
    return used


class SplitWriter:
    """Writes ID.wbfs, going on in ID.wbf1, .wbf2... at SPLIT bytes: FAT32 has no
    room for a file of 4 GB."""
    def __init__(self, base):
        self.base, self.f, self.part, self.at = base, None, 0, 0

    def name(self, part):
        return self.base + (".wbfs" if part == 0 else f".wbf{part}")

    def write(self, data):
        mv = memoryview(data)
        while len(mv):
            end = (self.part + 1) * SPLIT
            if self.f is None or self.at >= end:
                if self.f is not None:
                    self.f.close()
                    self.part += 1
                    end += SPLIT
                self.f = open(self.name(self.part), "wb")
            take = min(len(mv), end - self.at)
            self.f.write(mv[:take])
            self.at += take
            mv = mv[take:]

    def close(self):
        if self.f:
            self.f.close()
            self.f = None

    def remove(self):
        self.close()
        for i in range(10):
            try:
                os.remove(self.name(i))
            except OSError:
                pass


def write_wbfs(g, src, base):
    """Writes a disc image as WBFS: only the blocks the game uses, and at the
    front the table that says where each went."""
    img = rahash.open_image(src)
    w = SplitWriter(base)
    try:
        used = usage(img)
        count = sum(used)
        g["total"], g["done"] = count * BLK, 0
        w.write(bytes(BLK))                       # block 0: header and disc info, written last
        table = [0] * PER_DISC
        k = 0
        for b in range(PER_DISC):
            if not used[b]:
                continue
            if JOB.cancel.is_set():
                raise InterruptedError("stopped")
            data = img.pread(b << WBFS_SHIFT, BLK)
            w.write(data.ljust(BLK, b"\0"))
            k += 1
            table[b] = k
            g["done"] += BLK
        head = bytearray(512 + 9728)
        head[0:4] = b"WBFS"
        head[4:8] = struct.pack(">I", (k + 1) << (WBFS_SHIFT - 9))   # n_hd_sec, as wbfs_trim leaves it
        head[8], head[9], head[12] = 9, WBFS_SHIFT, 1
        head[512:512 + 0x100] = img.pread(0, 0x100)
        head[512 + 0x100:512 + 0x100 + PER_DISC * 2] = struct.pack(f">{PER_DISC}H", *table)
        w.close()
        with open(w.name(0), "r+b") as f:
            f.write(head)
    except BaseException:
        w.remove()
        raise
    finally:
        img.close()


def copy_file(g, src, dst):
    """Copies with progress; nothing is left behind when it is stopped."""
    g["total"], g["done"] = os.path.getsize(src), 0
    try:
        with open(src, "rb") as i, open(dst, "wb") as o:
            while True:
                if JOB.cancel.is_set():
                    raise InterruptedError("stopped")
                b = i.read(BLK)
                if not b:
                    break
                o.write(b)
                g["done"] += len(b)
    except BaseException:
        try:
            os.remove(dst)
        except OSError:
            pass
        raise


def to_iso(g, dst):
    """RVZ/WIA (nodtool or dolphin-tool) or NKit (nkit2iso) to a full ISO."""
    nkit = g["fmt"] == "NKit"
    tool = common.find_tool("nkit" if nkit else "dolphin")
    if not tool:
        raise RuntimeError("this is an NKit image; restoring the full disc needs nkit2iso, which the Mac and "
                           "Windows downloads bring" if nkit else
                           f"this is {g['fmt']}; install Dolphin (it brings dolphin-tool) to unpack it")
    name = os.path.basename(tool).split(".")[0].lower()
    if nkit:
        args = [tool, "-i", g["path"], "-o", dst]
    elif name.startswith("nodtool"):
        args = [tool, "convert", g["path"], dst]
    else:
        args = [tool, "convert", "-i", g["path"], "-o", dst, "-f", "iso"]
    try:
        os.remove(dst)
    except OSError:
        pass
    g["watch"], g["total"] = dst, g["disc_size"]
    ok, words = common.run_tool(args)
    g["watch"] = ""
    if not ok or not os.path.exists(dst) or os.path.getsize(dst) < 0x50000:
        try:
            os.remove(dst)
        except OSError:
            pass
        raise RuntimeError(f"{name} could not unpack it: {words or 'no message'}")


def remember_hash(gid, md5):
    """Tell xeRAbora (its game list) which hash goes with the game ID."""
    if common.IS_WIN:
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or "", "xerabora")
    else:
        base = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "xerabora")
    path = os.path.join(base, "games")
    try:
        os.makedirs(base, exist_ok=True)
        lines = open(path).read().splitlines() if os.path.exists(path) else []
        lines = [l for l in lines if l.split(" ")[0] != gid] + [f"{gid} {md5}"]
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass


def install_one(g, drive):
    """Puts one game on the drive: unpacks it when it is packed, writes it, and
    reads the copy back to compare its hash with the original's. What went
    wrong ends up in the game's note."""
    name = folder_name(g)
    tmp = ""
    try:
        if g["kind"] == "Wii":
            src = g["path"]
            if g["fmt"] in ("RVZ", "WIA", "NKit"):
                td = tempfile.gettempdir()
                if shutil.disk_usage(td).free < g["disc_size"] + (64 << 20):
                    raise RuntimeError(f"unpacking needs {g['disc_size'] / 1e9:.1f} GB free on this computer ({td})")
                tmp = os.path.join(td, f"retro-shelf-{g['id']}.iso")
                g["step"] = "Unpacking"
                to_iso(g, tmp)
                src = tmp
                g["step"] = "Checking"
                g["hash"] = rahash.wii(tmp) or ""
                check_ra(g)
                name = folder_name(g)
            need = g["size"] if g["fmt"] == "WBFS" else g["disc_size"]
            if shutil.disk_usage(drive).free < need // 2:
                raise RuntimeError(f"not enough room on the drive ({common.human(shutil.disk_usage(drive).free)} free)")
            d = os.path.join(drive, "wbfs", name)
            os.makedirs(d, exist_ok=True)
            base = os.path.join(d, g["id"])
            g["step"] = "Writing"
            write_wbfs(g, src, base)
            g["step"] = "Checking"
            h = rahash.wii(base + ".wbfs")
            if not h:
                raise RuntimeError("the written image does not read back; try again")
            if g["hash"] and h != g["hash"]:
                raise RuntimeError("the written image hashes differently from the disc; please report this")
            g["hash"] = g["hash"] or h
            r = g["ra"]
            remember_hash(g["id"], r["ra_hash"] if r.get("state") in ("supported", "picked") else g["hash"])
            g["there"] = base + ".wbfs"
            g["note"] = f"wbfs/{name}" + ("" if r.get("state") in ("supported", "picked") else
                                          " (no achievements with this disc)")
        else:
            d = os.path.join(drive, "games", name)
            os.makedirs(d, exist_ok=True)
            dst = os.path.join(d, "disc2.iso" if g["disc"] else "game.iso")
            if g["fmt"] == "ISO":
                g["step"] = "Copying"
                copy_file(g, g["path"], dst)
            elif g["fmt"] == "WBFS":
                raise RuntimeError("a GameCube disc in a WBFS file is not something Nintendont reads")
            else:
                g["step"] = "Unpacking"
                to_iso(g, dst)
            g["there"] = dst
            g["note"] = f"games/{name} (plays through Nintendont)"
        g["state"] = "done"
    except Exception as e:
        g["state"], g["note"] = "failed", str(e)
    finally:
        g["step"], g["watch"] = "", ""
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


# ---------------------------------------------------------------- the SD card

# USB Loader GX RA, our build, has wiira inside: all it needs from us is the
# address of the computer running xeRAbora, in its own settings. (It can also find
# that by itself, so nothing breaks when this was never set.)

LOADER = os.path.join("apps", "usbloader_gx")
# Its first versions called the setting WiiboraPC; later ones read that too
# and save it as RAServerIP.
PC_LINE = re.compile(r"(?m)^(RAServerIP|WiiboraPC)[ \t]*=[ \t]*([^\r\n]*)")


def _boot_has(sd, word):
    try:
        with open(os.path.join(sd, LOADER, "boot.dol"), "rb") as f:
            return word in f.read()
    except OSError:
        return False


def has_ra(sd):
    """The USB Loader GX on this card is the RA build, new or old."""
    return _boot_has(sd, b"RAServerIP") or _boot_has(sd, b"WiiboraPC")


def sd_target(sd):
    """The address USB Loader GX's settings on a card send to; "" when it
    looks for the computer itself, None without settings."""
    try:
        text = open(os.path.join(sd, LOADER, "GXGlobal.cfg"), encoding="latin-1", newline="").read()
    except OSError:
        return None
    m = PC_LINE.search(text)
    return m.group(2).strip() if m else ""


def setup_sd(sd, ip=""):
    """Writes this computer's address into USB Loader GX RA's settings on the SD
    card and leaves the rest of the file alone. Returns what to tell the user."""
    if not os.path.exists(os.path.join(sd, LOADER, "boot.dol")):
        return ("USB Loader GX is not on this card (apps/usbloader_gx/boot.dol). "
                "Install USB Loader GX RA with the button under Drives, then do this again.")
    ip = ip or common.my_ip()
    if not ip:
        return "Could not tell this computer's network address: type it in."
    report = []
    if not has_ra(sd):
        report.append("The USB Loader GX on this card is not USB Loader GX RA: achievements need that one. "
                      "The button under Drives installs it.")
    cfg = os.path.join(sd, LOADER, "GXGlobal.cfg")
    text = open(cfg, encoding="latin-1", newline="").read() if os.path.exists(cfg) else ""
    if "USB Loader GX R" not in text:
        report.append("USB Loader GX has not saved its settings on this card yet. Start it once on the Wii: it looks "
                      "for this computer by itself (Settings, RetroAchievements, Find my PC now).")
        return "\n".join(report)
    if PC_LINE.search(text):
        new = PC_LINE.sub(lambda m: f"{m.group(1)} = {ip}", text)
    else:
        name = "RAServerIP" if _boot_has(sd, b"RAServerIP") else "WiiboraPC"
        new = text + ("" if text.endswith("\n") else "\n") + f"{name} = {ip}\n"
    if new != text:
        tmp = cfg + ".new"
        with open(tmp, "w", encoding="latin-1", newline="") as f:
            f.write(new)
        os.replace(tmp, cfg)
    report.append(f"USB Loader GX sends achievements to {ip}. Its other settings are as they were.")
    return "\n".join(report)


def install(drive, sd, sel, ip=""):
    """The Copy button: the selected games onto the drive, then the SD card."""
    games = STATE["games"]
    STATE.update(drive=drive, sd=sd, sdreport="")
    todo = []
    for i in sel:
        if 0 <= i < len(games):
            g = games[i]
            g["there"] = find_on_drive(g, drive)
            if drive and not g["dup"] and not g["there"]:
                g["state"], g["note"] = "waiting", ""
                todo.append(g)
    done = failed = 0
    for n, g in enumerate(todo):
        if JOB.cancel.is_set():
            break
        g["state"] = "working"
        JOB.say(f"Putting {g.get('ra_title') or g['title']} on the drive", n, len(todo))
        install_one(g, drive)
        done += g["state"] == "done"
        failed += g["state"] == "failed"
    for g in todo:
        if g["state"] == "waiting":
            g["state"] = "found"
    if sd and not JOB.cancel.is_set():
        JOB.say("Setting up the SD card")
        try:
            STATE["sdreport"] = setup_sd(sd, ip)
        except Exception as e:
            STATE["sdreport"] = f"Setting up the SD card did not work: {e}"
    parts = []
    if todo:
        parts.append(f"{done} put on the drive")
    if failed:
        parts.append(f"{failed} could not be (see their notes)")
    if sd:
        parts.append("SD card set up")
    return "Finished: " + ", ".join(parts) + "." if parts else "Nothing to do."


def view():
    """What the page shows of the Add games tab."""
    out = []
    for g in STATE["games"]:
        done = g["done"]
        if g.get("watch"):
            try:
                done = os.path.getsize(g["watch"])
            except OSError:
                pass
        out.append({k: g.get(k) for k in ("i", "id", "kind", "fmt", "disc", "rev", "size", "file", "path", "title",
                                          "ra_title", "ra_note", "there", "dup", "state", "step", "note", "total")}
                   | {"done": done, "folder": folder_name(g), "ra": g["ra"].get("state"),
                      "ra_game": g["ra"].get("game", 0)})
    return {"src": STATE["src"], "drive": STATE["drive"], "sd": STATE["sd"], "scanned": STATE["scanned"],
            "sdreport": STATE["sdreport"], "games": out}


# ---------------------------------------------------------------- what is on the drive

from . import meta  # noqa: E402

LIB = {"drive": "", "sd": "", "games": [], "loaded": False, "note": ""}
ULGX_ART = {"cover3D": "images", "cover": "images/2D", "full": "images/full", "disc": "images/disc"}


def _drive_games(drive):
    """The Wii and GameCube games on a drive, by their folders."""
    out = []
    for sub, kind in (("wbfs", "Wii"), ("games", "GameCube")):
        base = os.path.join(drive, sub)
        try:
            names = sorted(os.listdir(base), key=str.lower)
        except OSError:
            continue
        for n in names:
            if n.startswith("."):
                continue
            p = os.path.join(base, n)
            files = []
            if os.path.isdir(p):
                files = [os.path.join(p, f) for f in sorted(os.listdir(p))
                         if not f.startswith(".") and f.lower().endswith((".wbfs", ".iso", ".gcm", ".ciso"))]
            elif n.lower().endswith((".wbfs", ".iso")):
                files = [p]
            for f in files:
                g = probe(f)
                if g:
                    g["folder"] = os.path.relpath(f, drive)
                    out.append(g)
    return out


def sd_art(sd, gid, kinds=("cover", "cover3D", "full", "disc")):
    """{kind: path} of the art USB Loader GX has on the card for a game."""
    out = {}
    if sd:
        for k in kinds:
            p = os.path.join(sd, "apps", "usbloader_gx", ULGX_ART[k], gid + ".png")
            if os.path.exists(p):
                out[k] = p
    return out


def _cached_cover(gid):
    d = meta.cache_dir("wii-art")
    for lang in meta.GAMETDB_LANG.get(gid[3], ["EN"]) + ["EN", "US", "other"]:
        p = os.path.join(d, f"cover-{lang}-{gid}.png")
        if os.path.exists(p):
            return p
    return ""


def open_library(drive, sd):
    """The games already on the drive, with GameTDB's info and whether
    RetroAchievements has them."""
    LIB.update(drive=drive, sd=sd, games=[], loaded=False, note="")
    JOB.say("Reading the drive")
    games = _drive_games(drive)
    try:
        JOB.say("Getting GameTDB's game list (once a week, about 2 MB)")
        db = meta.wiitdb()
    except OSError as e:
        db, LIB["note"] = {}, f"No game info: {e}"
    for g in games:
        info = db.get(g["id"], {})
        g["info"] = info
        g["key"] = g["folder"]
    LIB["games"] = games
    for i, g in enumerate(games):
        if JOB.cancel.is_set():
            break
        g["ra"] = {"state": "checking"}
        if g["kind"] == "Wii":
            JOB.say(f"Checking {g['info'].get('title') or g['title']}", i, len(games))
            g["hash"] = common.cached_hash("wii", g["path"], rahash.wii)
        check_ra(g)
    LIB["loaded"] = True
    n = len(games)
    return f"{n} game{'s' if n != 1 else ''} on the drive."


def fetch_art(keys, kinds, info, replace):
    """Covers, and with info GameTDB's game list, onto the SD card where USB
    Loader GX looks for them. What is there stays unless replace is set."""
    sd = LIB["sd"]
    if not sd:
        raise RuntimeError("Choose the SD card: USB Loader GX keeps its art and game info there.")
    games = [g for g in LIB["games"] if not keys or g["key"] in keys]
    base = os.path.join(sd, "apps", "usbloader_gx")
    os.makedirs(base, exist_ok=True)
    msgs = []
    if info:
        JOB.say("Getting GameTDB's game list")
        meta.wiitdb(fresh=True)
        import zipfile
        with zipfile.ZipFile(meta.wiitdb_path()) as z:
            name = next(n for n in z.namelist() if n.endswith(".xml"))
            with z.open(name) as f, open(os.path.join(base, "wiitdb.xml"), "wb") as o:
                shutil.copyfileobj(f, o)
        for g in LIB["games"]:
            g["info"] = meta.wiitdb().get(g["id"], {})
        msgs.append("game info (wiitdb.xml) updated")
    got = missing = 0
    for i, g in enumerate(games):
        if JOB.cancel.is_set():
            break
        JOB.say(f"Art for {g['info'].get('title') or g['title']}", i, len(games))
        for k in kinds:
            dst = os.path.join(base, ULGX_ART[k], g["id"] + ".png")
            if os.path.exists(dst) and not replace:
                continue
            try:
                src = meta.gametdb_art(g["id"], k)
            except OSError as e:
                raise RuntimeError(str(e))
            if not src:
                missing += 1
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            got += 1
    msgs.append(f"{got} picture{'s' if got != 1 else ''} put on the card" +
                (f", {missing} GameTDB doesn't have" if missing else ""))
    return "Done: " + "; ".join(msgs) + "."


def library_view():
    """What the page shows of the Library tab."""
    out = []
    for g in LIB["games"]:
        info = g.get("info") or {}
        art = sd_art(LIB["sd"], g["id"])
        cover = art.get("cover") or art.get("cover3D") or _cached_cover(g["id"])
        r = g.get("ra", {})
        out.append({"key": g["key"], "id": g["id"], "kind": g["kind"], "title": info.get("title") or g["title"],
                    "sub": " · ".join(x for x in (g["id"], g["kind"], g["fmt"], common.human(g["size"])) if x),
                    "cover": common.img(cover), "synopsis": info.get("synopsis", ""),
                    "fields": meta.wii_fields(info) + [["File", g["folder"]]],
                    "art": {k: bool(v) for k, v in art.items()},
                    "ra": r.get("state"), "ra_note": g.get("ra_note", ""), "ra_game": r.get("game", 0)})
    out.sort(key=lambda x: x["title"].lower())
    return {"drive": LIB["drive"], "sd": LIB["sd"], "loaded": LIB["loaded"], "note": LIB["note"], "games": out}


# ---------------------------------------------------------------- RetroAchievements' names

def ra_plan(keys):
    """Game folders (wbfs/Title [ID6]) that would take RA's title. USB
    Loader GX lists games by GameTDB's titles; the folder is what you see
    on the drive."""
    out = []
    for g in LIB["games"]:
        if keys and g["key"] not in keys:
            continue
        t = common.ra_title(g.get("ra"))
        if not t:
            continue
        d = os.path.dirname(g["path"])
        if os.path.normpath(d) == os.path.normpath(os.path.join(LIB["drive"], "wbfs")):
            continue                      # a loose file, not in a game folder
        new = f"{common.clean_name(t)} [{g['id']}]"
        if new != os.path.basename(d):
            out.append({"key": g["key"], "old": os.path.basename(d), "new": new})
    return out


def ra_apply(keys):
    """Renames game folders to RetroAchievements' titles, as ra_plan() lists them."""
    done, msgs = 0, []
    plan = ra_plan(keys)
    for i, p in enumerate(plan):
        g = next(x for x in LIB["games"] if x["key"] == p["key"])
        d = os.path.dirname(g["path"])
        dst = os.path.join(os.path.dirname(d), p["new"])
        JOB.say(f"Renaming {p['old']}", i, len(plan))
        if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(d):
            msgs.append(f"{p['new']} is already there")
            continue
        try:
            os.rename(d, dst)
            done += 1
        except OSError as e:
            msgs.append(f"{p['old']}: {e}")
    return f"Renamed {done} game folder{'s' if done != 1 else ''} to RetroAchievements' names." + \
        (" Not renamed: " + "; ".join(msgs[:3]) if msgs else "")
