"""Our themes, with a preview each, and where each console's loader wants them.

  PS2        OPL themes: <OPL folder>/THM/thm_<Name>/ (OPL loads THM from
             each device it reads games from). Both need the OPL-RA UDPFS build.
  N64        the n64ra menu itself in two looks: sc64menu.n64 at the root
             of the SummerCart64's card.
  Wii        USB Loader GX themes: apps/usbloader_gx/theme/<Name>.them and
             its pictures in <Name>/ beside it. Made by theme-maker/make_themes.py
             in our USB Loader GX; the RetroAchievements counts' colours and
             the search keys' need that build.
  Dreamcast  openMenu Folders themes: GD MENU Card Manager's
             tools/openMenu/menu_data/theme/FOLDERS_nn; its Save Changes
             puts them on the card.
"""

import os
import shutil
import zipfile

from . import common

D = os.path.join(common.HERE, "data", "themes")
WII_THEMES = os.path.join("apps", "usbloader_gx", "theme")

CATALOGUE = {
    "ps2": [
        {"id": "TrophyNight", "name": "Trophy Night", "desc": "Navy and gold, a game list with cover, info and the "
         "RetroAchievements card. Needs the OPL-RA UDPFS build.", "preview": "opl/preview_TrophyNight.jpg"},
        {"id": "Shelf", "name": "Shelf", "desc": "Covers in a row, the chosen game's description underneath. "
         "Needs the OPL-RA UDPFS build.", "preview": "opl/preview_Shelf.jpg"},
    ],
    "n64": [
        {"id": "trophynight", "name": "Trophy Night", "desc": "The n64ra menu (with achievements), navy and gold.",
         "preview": "n64/preview_TrophyNight.jpg"},
        {"id": "goldrush", "name": "Gold Rush", "desc": "The n64ra menu (with achievements), cream and gold.",
         "preview": "n64/preview_GoldRush.jpg"},
    ],
    "dc": [
        {"id": "FOLDERS_16", "name": "Trophy Night", "desc": "openMenu Folders theme, navy and gold. On the "
         "Dreamcast: Start, Settings, Style: Folders, Theme: TrophyNight.", "preview": "dc/preview_TrophyNight.jpg"},
        {"id": "FOLDERS_17", "name": "Gold Rush", "desc": "openMenu Folders theme, cream and gold. On the "
         "Dreamcast: Start, Settings, Style: Folders, Theme: GoldRush.", "preview": "dc/preview_GoldRush.jpg"},
    ],
    "wii": [
        {"id": "TrophyNight", "name": "Trophy Night", "desc": "USB Loader GX in navy and gold.",
         "preview": "wii/preview_TrophyNight.jpg"},
        {"id": "Shelf", "name": "Shelf", "desc": "USB Loader GX in charcoal and mint.", "preview": "wii/preview_Shelf.jpg"},
        {"id": "GoldRush", "name": "Gold Rush", "desc": "USB Loader GX in cream and gold.",
         "preview": "wii/preview_GoldRush.jpg"},
    ],
}


def preview_path(c, tid):
    t = next((t for t in CATALOGUE.get(c, []) if t["id"] == tid), None)
    return os.path.join(D, t["preview"]) if t else ""


def gdmcm_theme_dir(gdmcm):
    """GD MENU Card Manager's tools/openMenu/menu_data folder, found under
    the folder the user picked (its app folder, or the .app on a Mac)."""
    if not gdmcm or not os.path.isdir(gdmcm):
        return ""
    for root, dirs, _ in os.walk(gdmcm):
        if root[len(gdmcm):].count(os.sep) > 7:
            dirs[:] = []
            continue
        if os.path.basename(root) == "menu_data" and os.path.basename(os.path.dirname(root)).lower() == "openmenu":
            return root
    return ""


def installed(c, tid, target):
    """Whether this theme is there, and is the version we have."""
    if not target:
        return False
    if c == "wii":
        p = os.path.join(target, WII_THEMES, tid)
        if not os.path.isfile(p + ".them") or not os.path.isdir(p):
            return False
        with zipfile.ZipFile(os.path.join(D, "wii", f"{tid}.zip")) as z:
            return open(p + ".them", "rb").read() == z.read(f"{tid}.them")
    if c == "ps2":
        return os.path.isfile(os.path.join(target, "THM", f"thm_{tid}", "conf_theme.cfg"))
    if c == "n64":
        p = os.path.join(target, "sc64menu.n64")
        src = os.path.join(D, "n64", f"sc64menu-{tid}.n64")
        return os.path.exists(p) and os.path.getsize(p) == os.path.getsize(src) and \
            open(p, "rb").read() == open(src, "rb").read()
    if c == "dc":
        md = gdmcm_theme_dir(target)
        if not md:
            return False
        ini = os.path.join(md, "theme", tid, "THEME.INI")
        return os.path.exists(ini) and open(ini, "rb").read() == open(os.path.join(D, "dc", tid, "THEME.INI"), "rb").read()
    return False


def install(c, tid, target):
    """Puts a theme where the console's loader looks for it. target is the SD
    card, the OPL folder or GD MENU Card Manager's folder."""
    if c == "wii":
        if not target or not os.path.isdir(target):
            raise RuntimeError("Choose the SD card first.")
        if not os.path.isfile(os.path.join(target, "apps", "usbloader_gx", "boot.dol")):
            raise RuntimeError("USB Loader GX is not on this card. Install it with the button under Drives.")
        if not any(t["id"] == tid for t in CATALOGUE["wii"]):
            raise RuntimeError("No such theme.")
        dst = os.path.join(target, WII_THEMES)
        os.makedirs(dst, exist_ok=True)
        with zipfile.ZipFile(os.path.join(D, "wii", f"{tid}.zip")) as z:
            # the .them last: a copy cut short then does not show as installed
            for n in sorted(z.namelist(), key=lambda n: n.endswith(".them")):
                if n == f"{tid}.them" or (n.startswith(f"{tid}/") and ".." not in n):
                    z.extract(n, dst)
        return "Installed on the SD card. In USB Loader GX: Settings, Theme Menu."
    if c == "ps2":
        if not target or not os.path.isdir(target):
            raise RuntimeError("Open your OPL folder first.")
        thm = os.path.join(target, "THM")
        os.makedirs(thm, exist_ok=True)
        with zipfile.ZipFile(os.path.join(D, "opl", f"thm_{tid}.zip")) as z:
            for n in z.namelist():
                if n.startswith(f"thm_{tid}/") and ".." not in n:
                    z.extract(n, thm)
        return f"Installed in THM/thm_{tid}. In OPL: Settings, Display settings, Theme."
    if c == "n64":
        if not target or not os.path.isdir(target):
            raise RuntimeError("Choose the SD card first.")
        dst = os.path.join(target, "sc64menu.n64")
        kept = dst + ".before-n64ra"
        if os.path.exists(dst) and not os.path.exists(kept) and not any(
                installed("n64", t["id"], target) for t in CATALOGUE["n64"]):
            shutil.copyfile(dst, kept)
        shutil.copyfile(os.path.join(D, "n64", f"sc64menu-{tid}.n64"), dst)
        return "The n64ra menu is on the card (sc64menu.n64)" + \
            (f"; your old menu is kept as {os.path.basename(kept)}." if os.path.exists(kept) else ".")
    if c == "dc":
        md = gdmcm_theme_dir(target)
        if not md:
            raise RuntimeError("Choose GD MENU Card Manager's folder first (the one with tools/openMenu inside).")
        dst = os.path.join(md, "theme", tid)
        if os.path.exists(dst) and not installed("dc", tid, target):
            kept = dst + ".before-retro-shelf"
            if not os.path.exists(kept):
                shutil.move(dst, kept)
            else:
                shutil.rmtree(dst)
        shutil.copytree(os.path.join(D, "dc", tid), dst, dirs_exist_ok=True)
        return (f"Copied to GD MENU Card Manager ({tid}). Press Save Changes there with the GDEMU card in, then on "
                "the Dreamcast pick it under Start, Settings.")
    raise RuntimeError("no themes for this console yet")


def view(c, target):
    return [dict(t, installed=installed(c, t["id"], target)) for t in CATALOGUE.get(c, [])]
