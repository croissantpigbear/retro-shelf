"""USB Loader GX RA onto the Wii's SD card: what is there now, installing
or updating it, and putting back what was there before.

Our build is in shelf/data/loader/ (boot.dol, icon.png, meta.xml, as built
by usbloadergx-ra). Only those three files of apps/usbloader_gx are ever
written: settings, covers and themes stay. The loader keeps its start
options (which IOS, SD mode) in meta.xml, so those are carried over. An
ordinary USB Loader GX is kept in apps/usbloader_gx/before-ra; the Homebrew
Channel does not look in folders that deep.
"""

import os
import re
import shutil

from . import common

SRC = os.path.join(common.HERE, "data", "loader")
DIR = os.path.join("apps", "usbloader_gx")
KEPT = "before-ra"
FILES = ("icon.png", "meta.xml", "boot.dol")    # the program last: a copy cut short leaves the old one
ARGS = re.compile(rb"<(disabled_)?arguments>.*?</(disabled_)?arguments>", re.S)
_seen = {}                                      # boot.dol by path, size and date: what it is


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _version(folder):
    try:
        m = re.search(rb"<version>\s*(.*?)\s*</version>", _read(os.path.join(folder, "meta.xml")), re.S)
    except OSError:
        return ""
    return m.group(1).decode("utf-8", "replace") if m else ""


def _ra_number(version):
    m = re.search(r"ra(\d+)", version)
    return int(m.group(1)) if m else 0


def _kind(dol):
    """'' no program, 'ours' the one in this Retro Shelf, 'ra' another of our
    builds, 'stock' any other USB Loader GX."""
    try:
        s = os.stat(dol)
    except OSError:
        return ""
    key = (dol, s.st_size, s.st_mtime_ns)
    if key not in _seen:
        b = _read(dol)
        if b == _read(os.path.join(SRC, "boot.dol")):
            k = "ours"
        else:
            k = "ra" if b"RAServerIP" in b or b"WiiboraPC" in b else "stock"
        _seen.clear()
        _seen[key] = k
    return _seen[key]


def status(sd):
    """For the page. state: none, stock, older, newer or current."""
    new = _version(SRC)
    out = {"state": "none", "version": "", "new": new, "kept": ""}
    if not sd or not os.path.isdir(sd):
        return None
    d = os.path.join(sd, DIR)
    try:
        kind = _kind(os.path.join(d, "boot.dol"))
    except OSError:                             # pulled out while reading
        return None
    if not kind:
        return out
    out["version"] = _version(d)
    if kind == "ours":
        out["state"] = "current"
    elif kind == "stock":
        out["state"] = "stock"
    else:
        out["state"] = "newer" if _ra_number(out["version"]) > _ra_number(new) else "older"
    if kind != "stock" and os.path.isfile(os.path.join(d, KEPT, "boot.dol")):
        out["kept"] = _version(os.path.join(d, KEPT)) or "unknown version"
    return out


def _put(data, dst):
    """Whole or not at all, and read back."""
    tmp = dst + ".new"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if _read(tmp) != data:
            raise RuntimeError(f"{os.path.basename(dst)} did not read back from the card as written. "
                               "The card may be failing; nothing was replaced by it.")
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _meta_with(meta, old):
    """meta.xml with the start options of the one on the card."""
    m = ARGS.search(old)
    return ARGS.sub(lambda _: m.group(0), meta, count=1) if m else meta


def install(sd):
    """Puts USB Loader GX RA on the card or updates it. An ordinary USB Loader GX
    is kept first; a newer RA one is left alone."""
    d = os.path.join(sd, DIR)
    st = status(sd)
    if st is None:
        raise RuntimeError("Choose the SD card first.")
    if st["state"] == "newer":
        raise RuntimeError(f"The card has a newer one ({st['version']}) than this Retro Shelf brings ({st['new']}).")
    need = sum(os.path.getsize(os.path.join(SRC, f)) for f in FILES) * (2 if st["state"] == "stock" else 1)
    if shutil.disk_usage(sd).free < need + 1024 * 1024:
        raise RuntimeError(f"Not enough room on the SD card: it needs {common.human(need)}.")
    os.makedirs(d, exist_ok=True)
    if st["state"] == "stock":
        kept = os.path.join(d, KEPT)
        os.makedirs(kept, exist_ok=True)
        for f in FILES:
            if os.path.isfile(os.path.join(d, f)):
                _put(_read(os.path.join(d, f)), os.path.join(kept, f))
    for f in FILES:
        data = _read(os.path.join(SRC, f))
        dst = os.path.join(d, f)
        if f == "meta.xml" and os.path.isfile(dst):
            data = _meta_with(data, _read(dst))
        _put(data, dst)
    said = f"USB Loader GX RA {st['new']} is on the SD card."
    if st["state"] == "none":
        return said + " Open it from the Homebrew Channel."
    said += " Your settings, covers and themes are as they were."
    if st["state"] == "stock":
        said += f" The one that was there is kept in apps/usbloader_gx/{KEPT}."
    return said


def restore(sd):
    """Puts back the USB Loader GX that install() kept."""
    st = status(sd)
    if not st or not st["kept"]:
        raise RuntimeError("There is no earlier USB Loader GX kept on this card.")
    d = os.path.join(sd, DIR)
    for f in FILES:
        src = os.path.join(d, KEPT, f)
        if os.path.isfile(src):
            data = _read(src)
            if f == "meta.xml" and os.path.isfile(os.path.join(d, f)):
                data = _meta_with(data, _read(os.path.join(d, f)))
            _put(data, os.path.join(d, f))
    return f"The USB Loader GX from before is back ({st['kept']}). It has no RetroAchievements."
