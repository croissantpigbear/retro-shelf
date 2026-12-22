"""Shared pieces: settings, drives and what they are formatted as, outside
tools, a job runner the page polls."""

import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- settings

def settings_dir():
    if IS_WIN:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(base, "Retro Shelf")
    elif IS_MAC:
        d = os.path.expanduser("~/Library/Application Support/Retro Shelf")
    else:
        d = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "retro-shelf")
    os.makedirs(d, exist_ok=True)
    return d


def load_json(name, default=None):
    try:
        with open(os.path.join(settings_dir(), name), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def save_json(name, data):
    p = os.path.join(settings_dir(), name)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, p)


_settings_lock = threading.Lock()


def settings():
    with _settings_lock:
        return load_json("settings.json")


def update_settings(**kw):
    with _settings_lock:
        s = load_json("settings.json")
        s.update(kw)
        save_json("settings.json", s)
        return s


# ---------------------------------------------------------------- drives

def _mounts():
    """{mount point: filesystem type} as the system names it."""
    out = {}
    if IS_WIN:
        return out
    try:
        if os.path.exists("/proc/mounts"):
            for line in open("/proc/mounts"):
                p = line.split()
                if len(p) >= 3:
                    out[p[1].replace("\\040", " ")] = p[2]
        else:
            txt = subprocess.run(["/sbin/mount"], capture_output=True, text=True, timeout=5).stdout
            for line in txt.splitlines():
                m = re.match(r"^(.*?) on (.*) \(([^,)]+)", line)
                if m:
                    out[m.group(2)] = m.group(3)
    except Exception:
        pass
    return out


def _win_fs(path):
    root = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
    name = ctypes.create_unicode_buffer(64)
    flags = ctypes.c_ulong(0)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), None, 0, None, None,
                                                      ctypes.byref(flags), name, 64)
    return (name.value if ok else ""), bool(flags.value & 0x80000)


def fs_info(path):
    """{type, free, total, read_only} of the volume path is on."""
    try:
        du = shutil.disk_usage(path)
    except OSError:
        return None
    if os.environ.get("RETRO_SHELF_TEST_FS"):
        return {"type": os.environ["RETRO_SHELF_TEST_FS"], "free": du.free, "total": du.total, "read_only": False}
    ro = False
    if IS_WIN:
        raw, ro = _win_fs(path)
    else:
        mounts = _mounts()
        p = os.path.realpath(path)
        best = ""
        for m in mounts:
            if (p == m or p.startswith(m.rstrip("/") + "/")) and len(m) > len(best):
                best = m
        raw = mounts.get(best, "")
        try:
            ro = bool(os.statvfs(path).f_flag & 1)
        except (OSError, AttributeError):
            pass
    t = raw.lower()
    if t in ("msdos", "vfat", "fat32", "fat"):
        name = "FAT32" if t != "fat" else "FAT16"
    elif t == "exfat":
        name = "exFAT"
    elif "ntfs" in t or t == "fuseblk":
        name = "NTFS"
    elif t == "apfs":
        name = "APFS"
    elif t in ("hfs", "hfsplus"):
        name = "Mac OS Extended"
    elif t.startswith("ext"):
        name = "ext"
    else:
        name = raw or "unknown"
    return {"type": name, "free": du.free, "total": du.total, "read_only": ro}


def verdict(fi, needs):
    """(2 good / 1 works with a caveat / 0 no, why) for a card or drive.
    needs: 'fat32' (the Wii's SD card), 'card' (GDEMU, SC64: FAT32, exFAT
    with a caveat), 'ulgx' (USB Loader GX drive), 'opl' (OPL over USB),
    'any' (a folder on the computer, OPL over the network)."""
    if fi is None:
        return 0, "cannot read it"
    t = fi["type"]
    if fi["read_only"]:
        return 0, f"{t}, and this computer can only read it" + \
            ("; reformat it as FAT32 (macOS does not write NTFS)" if t == "NTFS" else "")
    fat = t in ("FAT32", "FAT16")
    if needs == "any":
        return 2, f"{t}: fine"
    if fat:
        return 2, f"{t}: good"
    if needs == "ulgx":
        if t == "NTFS":
            return 1, "NTFS: works today, but USB Loader GX means to drop NTFS; FAT32 is safer"
        return 0, f"{t}: USB Loader GX cannot read it; reformat as FAT32 (MBR)"
    if needs == "card":
        if t == "exFAT":
            return 1, "exFAT: may work, but FAT32 is the safe choice for this card"
        return 0, f"{t}: reformat the card as FAT32"
    if needs == "opl":
        if t == "exFAT":
            return 1, "exFAT: OPL reads it over USB with its exFAT driver; FAT32 is the safe choice"
        return 0, f"{t}: OPL cannot read it over USB; FAT32 or exFAT, or serve it over the network"
    return 0, f"{t}: the console reads FAT32 cards only; reformat it as FAT32"


def drives():
    """Mounted removable and external volumes: [{path, name}]."""
    out = []
    if IS_WIN:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        sysd = os.environ.get("SystemDrive", "C:").upper()[:1]
        for i in range(26):
            letter = chr(65 + i)
            if not mask & (1 << i) or letter == sysd:
                continue
            root = f"{letter}:\\"
            t = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root))
            if t not in (2, 3):  # removable, fixed
                continue
            label = ctypes.create_unicode_buffer(64)
            ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), label, 64, None, None, None, None, 0)
            out.append({"path": f"{letter}:\\", "name": f"{label.value or 'Drive'} ({letter}:)"})
        return out
    roots = ["/Volumes"] if IS_MAC else ["/media", "/run/media", "/mnt"]
    user = os.environ.get("USER", "")
    seen = set()
    for r in roots:
        for base in (r, os.path.join(r, user)):
            try:
                names = sorted(os.listdir(base))
            except OSError:
                continue
            for n in names:
                p = os.path.join(base, n)
                if n.startswith(".") or os.path.islink(p) or not os.path.isdir(p) or p in seen:
                    continue
                if not IS_MAC and base == r and n == user:
                    continue
                seen.add(p)
                out.append({"path": p, "name": n})
    return out


def drives_info(needs):
    res = []
    for d in drives():
        fi = fs_info(d["path"])
        if fi is None or fi["total"] == 0:
            continue
        v, why = verdict(fi, needs)
        res.append(dict(d, fs=fi["type"], free=fi["free"], total=fi["total"], ok=v, why=why))
    return res


# ---------------------------------------------------------------- tools

_RUNS = {}


def _runs(path):
    """It starts here: nodtool needs macOS 12, and an old one has Dolphin's."""
    if path not in _RUNS:
        try:
            kw = {"creationflags": 0x08000000} if IS_WIN else {}
            flag = "-version" if "nkit2iso" in os.path.basename(path) else "--help"
            _RUNS[path] = subprocess.run([path, flag], capture_output=True, timeout=20, **kw).returncode == 0
        except (OSError, subprocess.SubprocessError):
            _RUNS[path] = False
    return _RUNS[path]


def find_tool(kind):
    """Path of what unpacks RVZ and WIA ('dolphin': nodtool, or Dolphin's
    dolphin-tool) or NKit ('nkit'), or ''. The downloads bring nodtool and
    nkit2iso along (vendor/tools); an installed one is the fallback."""
    env = os.environ.get("RETRO_SHELF_DOLPHIN_TOOL" if kind == "dolphin" else "RETRO_SHELF_NKIT2ISO")
    if env and os.path.exists(env):
        return env
    own = ("nodtool" if kind == "dolphin" else "nkit2iso") + (".exe" if IS_WIN else "")
    if IS_WIN or IS_MAC:
        for p in (os.path.join(HERE, "bin", own),
                  os.path.join(os.path.dirname(HERE), "vendor", "tools", "win" if IS_WIN else "mac", own)):
            if os.path.isfile(p) and _runs(p):
                return p
    if kind == "dolphin":
        names = ["nodtool", "dolphin-tool", "DolphinTool"]
        places = ["/Applications/Dolphin.app/Contents/MacOS/dolphin-tool",
                  os.path.expanduser("~/Applications/Dolphin.app/Contents/MacOS/dolphin-tool"),
                  "/opt/homebrew/bin/dolphin-tool", "/usr/local/bin/dolphin-tool",
                  r"C:\Program Files\Dolphin-x64\DolphinTool.exe", r"C:\Program Files\Dolphin-x64\dolphin-tool.exe",
                  r"C:\Program Files\Dolphin\DolphinTool.exe"]
    else:
        names = ["nkit2iso"]
        places = ["/opt/homebrew/bin/nkit2iso", "/usr/local/bin/nkit2iso"]
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    for p in places:
        if os.path.exists(p):
            return p
    return ""


def run_tool(args):
    """(ok, last words) of a command run without a shell."""
    try:
        kw = {"creationflags": 0x08000000} if IS_WIN else {}
        r = subprocess.run(args, capture_output=True, text=True, errors="replace", **kw)
        words = (r.stdout + r.stderr).strip().splitlines()
        return r.returncode == 0, " ".join(words[-3:])[-400:]
    except OSError as e:
        return False, str(e)


def my_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # nothing is sent
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def my_ips():
    """This computer's IPv4 addresses on its networks, the one with the
    default route first."""
    out = []
    first = my_ip()
    if first:
        out.append(first)
    try:
        for a in socket.gethostbyname_ex(socket.gethostname())[2]:
            if a not in out:
                out.append(a)
    except OSError:
        pass
    if IS_MAC or not IS_WIN:
        try:
            txt = subprocess.run(["/sbin/ifconfig"] if os.path.exists("/sbin/ifconfig") else ["ip", "-4", "addr"],
                                 capture_output=True, text=True, timeout=5).stdout
            for a in re.findall(r"inet (?:addr:)?(\d+\.\d+\.\d+\.\d+)", txt):
                if a not in out:
                    out.append(a)
        except (OSError, subprocess.SubprocessError):
            pass
    return [a for a in out if not a.startswith("127.") and not a.startswith("169.254.")]


def valid_ip(a):
    p = (a or "").strip().split(".")
    return len(p) == 4 and all(x.isdigit() and 0 <= int(x) <= 255 and str(int(x)) == x for x in p)


def clean_name(title, keep_colon=False):
    """A title as a FAT file or folder name."""
    out = []
    for c in title:
        if c == ":" and not keep_colon:
            while out and out[-1] == " ":
                out.pop()
            out.append(" -")
        elif ord(c) < 32 or c in '/\\?*"<>|:':
            out.append(" ")
        else:
            out.append(c)
    s = re.sub(r"\s+", " ", "".join(out)).strip().rstrip(".").strip()
    return s


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000


# ---------------------------------------------------------------- jobs

class Job:
    """One long task at a time, run in a thread; the page polls state()."""

    def __init__(self):
        self.lock = threading.RLock()
        self.thread = None
        self.cancel = threading.Event()
        self.label = ""
        self.msg = ""
        self.done = 0
        self.total = 0
        self.console = ""
        self.finished = ""

    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, console, label, fn, *args):
        with self.lock:
            if self.busy():
                return False
            self.cancel.clear()
            self.console, self.label, self.msg, self.finished = console, label, label + "…", ""
            self.done = self.total = 0

            def wrap():
                try:
                    r = fn(*args)
                    self.finished = r or "Done."
                except Exception as e:  # report, don't die silently
                    import traceback
                    traceback.print_exc()
                    self.finished = f"Stopped: {e}"
                if self.cancel.is_set() and not self.finished.startswith("Stopped"):
                    self.finished += " (stopped)"
                self.msg = self.finished
            self.thread = threading.Thread(target=wrap, daemon=True)
            self.thread.start()
            return True

    def say(self, msg, done=None, total=None):
        self.msg = msg
        if done is not None:
            self.done = done
        if total is not None:
            self.total = total

    def state(self):
        return {"busy": self.busy(), "console": self.console, "label": self.label, "msg": self.msg,
                "done": self.done, "total": self.total}


JOB = Job()


# ---------------------------------------------------------------- images and cached hashes

import urllib.parse as _up

IMAGES = set()


def img(path):
    """A URL the page can show the image at (only images handed out here are served)."""
    if not path or not os.path.isfile(path):
        return ""
    p = os.path.abspath(path)
    IMAGES.add(p)
    return "/api/img?p=" + _up.quote(p) + "&t=" + str(int(os.path.getmtime(p)))


_hash_lock = threading.Lock()


def cached_hash(console, path, fn):
    """A RetroAchievements hash, kept per file (size and time) so a drive
    reads quickly the second time."""
    try:
        st = os.stat(path)
    except OSError:
        return ""
    name = f"hashes-{console}.json"
    with _hash_lock:
        c = load_json(name)
        hit = c.get(path)
        if hit and hit[0] == st.st_size and hit[1] == int(st.st_mtime):
            return hit[2]
    try:
        h = fn(path) or ""
    except Exception:
        h = ""
    with _hash_lock:
        c = load_json(name)
        c[path] = [st.st_size, int(st.st_mtime), h]
        save_json(name, c)
    return h


def ra_title(r):
    """RetroAchievements' title for a game it recognised (this dump, or
    the same game in another version), else ''."""
    if r and r.get("state") in ("supported", "picked", "other") and r.get("game"):
        return re.sub(r"\s*\[Subset - .*\]$", "", r.get("title") or "").strip()
    return ""
