"""The page's server: this computer only (127.0.0.1), JSON for the page,
long work in the one job thread."""

import json
import os
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import common, dc, loader, n64, ps2, ra, themes, wii
from .common import JOB

VERSION = "1.10"
WEB = os.path.join(os.path.dirname(common.HERE), "web")
NEEDS = {"wii": ("ulgx", "fat32"), "ps2": ("opl", None), "n64": ("card", None), "dc": ("card", None)}
QUIT = threading.Event()


def _view(c):
    return {"wii": wii.view, "ps2": ps2.view, "n64": n64.view, "dc": dc.view}[c]()


def state(c, sd_now=""):
    """Everything the page needs to draw one console's tab. It asks again and again."""
    user, key, source = ra.credentials()
    target, sd = NEEDS.get(c, ("any", None))
    st = {"version": VERSION, "ra_user": user, "ra_key_set": bool(key), "ra_source": source,
          "job": JOB.state(), "console": c,
          "drives": common.drives_info(target), "sd_drives": common.drives_info(sd) if sd else [],
          "dolphin": common.find_tool("dolphin"), "nkit": common.find_tool("nkit"),
          "settings": {k: v for k, v in common.settings().items() if k != "ra_key"}}
    if c in NEEDS:
        st["view"] = _view(c)
        s = common.settings()
        if c == "wii":
            st["library"] = wii.library_view()
            st["ips"] = common.my_ips()
            sd = sd_now or wii.STATE["sd"] or wii.LIB["sd"] or s.get("wii_sd", "")
            sd = sd if sd and os.path.isdir(sd) else ""
            st["sd_target"] = wii.sd_target(sd) if sd else None
            st["loader"] = loader.status(sd) if sd else None
            st["themes"] = _themes(c, sd)
        elif c == "ps2":
            st["themes"] = _themes(c, ps2.STATE["root"])
        elif c == "n64":
            st["library"] = n64.library_view()
            st["themes"] = _themes(c, n64.LIB["sd"] or s.get("n64_sd", ""))
        elif c == "dc":
            st["library"] = dc.library_view()
            g = s.get("dc_gdmcm", "")
            st["gdmcm"] = {"path": g, "found": bool(themes.gdmcm_theme_dir(g))}
            st["themes"] = _themes(c, g)
    return st


def _themes(c, target):
    out = []
    for t in themes.view(c, target):
        out.append(dict(t, preview=common.img(themes.preview_path(c, t["id"]))))
    return out


def _then_library(fn, lib, *largs):
    def run(*a):
        r = fn(*a)
        if not JOB.cancel.is_set():
            lib(*largs)
        return r
    return run


def check_folder(path, needs, what):
    if not path or not os.path.isdir(path):
        raise RuntimeError(f"Choose the {what}.")
    fi = common.fs_info(path)
    ok, why = common.verdict(fi, needs)
    if ok == 0:
        raise RuntimeError(f"The {what} will not work: {why}")
    return path


def action(c, a, b):
    """Returns (status, json)."""
    sel = [int(x) for x in b.get("sel", []) if str(x).lstrip("-").isdigit()]
    keys = list(b.get("keys", []))
    if a == "theme":
        target = {"wii": b.get("sd", ""), "ps2": ps2.STATE["root"], "n64": b.get("sd") or n64.LIB["sd"],
                  "dc": common.settings().get("dc_gdmcm", "")}.get(c, "")
        if JOB.busy():
            raise RuntimeError("Wait for the running job to finish.")
        return {"msg": themes.install(c, b.get("id", ""), target)}
    if a in ("ra_plan", "ra_names"):
        mod = {"wii": wii, "ps2": ps2, "n64": n64, "dc": dc}[c]
        if a == "ra_plan":
            return {"plan": mod.ra_plan(keys)}
        if c == "ps2":
            return JOB.start(c, "Renaming", mod.ra_apply, keys)
        lib = {"wii": lambda: wii.open_library(wii.LIB["drive"], wii.LIB["sd"]),
               "n64": lambda: n64.open_library(n64.LIB["sd"]), "dc": lambda: dc.open_library(dc.LIB["sd"])}[c]
        return JOB.start(c, "Renaming", _then_library(mod.ra_apply, lib), keys)
    if c == "wii":
        if a in ("loader", "loader_back"):
            sd = check_folder(b.get("sd", ""), "fat32", "SD card")
            wii.STATE["sd"] = sd
            common.update_settings(wii_sd=sd)
            if a == "loader_back":
                return JOB.start(c, "Putting back the earlier USB Loader GX", loader.restore, sd)
            return JOB.start(c, "Installing USB Loader GX RA", loader.install, sd)
        if a == "library":
            drive, sd = b.get("drive", ""), b.get("sd", "")
            if not os.path.isdir(drive):
                raise RuntimeError("Choose the USB drive.")
            common.update_settings(wii_drive=drive, wii_sd=sd)
            return JOB.start(c, "Reading the drive", wii.open_library, drive, sd)
        if a == "art":
            if not wii.LIB["drive"]:
                raise RuntimeError("Open the drive first.")
            if b.get("sd"):
                wii.LIB["sd"] = b["sd"]
            return JOB.start(c, "Getting info and art", wii.fetch_art, keys, b.get("kinds", []), bool(b.get("info")),
                             bool(b.get("replace")))
        if a == "scan":
            src = b.get("src", "").strip()
            if not os.path.isdir(src):
                raise RuntimeError(f"No such folder: {src}")
            common.update_settings(wii_src=src, wii_drive=b.get("drive", ""), wii_sd=b.get("sd", ""))
            return JOB.start(c, "Looking for discs", wii.scan, src, b.get("drive", ""))
        if a == "install":
            drive, sd = b.get("drive", ""), b.get("sd", "")
            if sel:
                check_folder(drive, "ulgx", "USB drive")
            if sd:
                check_folder(sd, "fat32", "SD card")
            ip = (b.get("ip") or "").strip()
            if sd and ip and not common.valid_ip(ip):
                raise RuntimeError(f"Not an address: {ip} (four numbers, like 192.168.1.20)")
            common.update_settings(wii_drive=drive, wii_sd=sd, wii_ip=ip)
            if drive:
                return JOB.start(c, "Setting up", _then_library(wii.install, wii.open_library, drive, sd),
                                 drive, sd, sel, ip)
            return JOB.start(c, "Setting up", wii.install, drive, sd, sel, ip)
    elif c == "ps2":
        if a == "open":
            root = check_folder(b.get("root", "").strip(), "opl", "OPL folder")
            todo = ps2.open_library(root)
            return JOB.start(c, "Reading the games", ps2.background_ids, todo)
        if not ps2.STATE["root"]:
            raise RuntimeError("Open your OPL folder first.")
        if a == "scan":
            src = b.get("src", "").strip()
            if not os.path.isdir(src):
                raise RuntimeError(f"No such folder: {src}")
            common.update_settings(ps2_src=src)
            return JOB.start(c, "Looking for PS2 games", ps2.scan_source, src)
        if a == "add":
            return JOB.start(c, "Adding games", ps2.add_games, sel, bool(b.get("fetch", True)))
        if a == "rename":
            if JOB.busy():
                raise RuntimeError("Wait for the running job to finish.")
            return {"msg": ps2.rename(b.get("key", ""), b.get("name", ""))}
        if a == "info_get":
            return ps2.info_get(b.get("key", ""))
        if a == "info_save":
            return {"msg": ps2.info_save(b.get("key", ""), b.get("info", {}))}
        if a == "fetch":
            src = ["opl"] + (["libretro"] if b.get("libretro", True) else []) + (["redump"] if b.get("redump", True) else [])
            return JOB.start(c, "Fetching info", ps2.fetch_info, keys, "fr" if b.get("lang") == "fr" else "en",
                             bool(b.get("replace")), src)
        if a == "redump":
            return JOB.start(c, "Checking against Redump", ps2.check_redump, keys, bool(b.get("again")))
        if a == "art":
            return JOB.start(c, "Getting art", ps2.fetch_art, keys, [k for k in b.get("kinds", []) if k in ps2.ART_KINDS],
                             bool(b.get("replace")))
        if a == "compress":
            return JOB.start(c, "Compressing", ps2.compress, keys, bool(b.get("delete")))
    elif c == "n64":
        if a == "library":
            sd = check_folder(b.get("sd", ""), "card", "SD card")
            common.update_settings(n64_sd=sd)
            return JOB.start(c, "Reading the card", n64.open_library, sd)
        if a == "meta":
            if not n64.LIB["sd"]:
                raise RuntimeError("Open the card first.")
            return JOB.start(c, "Getting info and box art", n64.fetch_meta, keys, bool(b.get("replace")))
        if a == "scan":
            src = b.get("src", "").strip()
            if not os.path.isdir(src):
                raise RuntimeError(f"No such folder: {src}")
            common.update_settings(n64_src=src, n64_sd=b.get("sd", ""), n64_folder=b.get("folder", "N64"))
            return JOB.start(c, "Looking for ROMs", n64.scan, src, b.get("sd", ""), b.get("folder", "N64"))
        if a == "install":
            sd = check_folder(b.get("sd", ""), "card", "SD card")
            folder = common.clean_name(b.get("folder", "N64") or "N64") or "N64"
            common.update_settings(n64_sd=sd, n64_folder=folder)
            return JOB.start(c, "Copying", _then_library(n64.install, n64.open_library, sd), sd, folder, sel, False)
    elif c == "dc":
        if a == "library":
            sd = check_folder(b.get("sd", ""), "card", "SD card")
            common.update_settings(dc_sd=sd)
            return JOB.start(c, "Reading the card", dc.open_library, sd)
        if a == "gdmcm":
            p = b.get("path", "").strip()
            common.update_settings(dc_gdmcm=p)
            if not themes.gdmcm_theme_dir(p):
                raise RuntimeError("No tools/openMenu/menu_data inside that folder: choose GD MENU Card Manager's own folder.")
            return {"msg": "GD MENU Card Manager found."}
        if a == "openmenu":
            return JOB.start(c, "Updating openMenu's art and info", dc.update_openmenu,
                             common.settings().get("dc_gdmcm", ""))
        if a == "scan":
            src = b.get("src", "").strip()
            if not os.path.isdir(src):
                raise RuntimeError(f"No such folder: {src}")
            common.update_settings(dc_src=src, dc_sd=b.get("sd", ""))
            return JOB.start(c, "Looking for discs", dc.scan, src, b.get("sd", ""))
        if a == "install":
            sd = check_folder(b.get("sd", ""), "card", "SD card")
            common.update_settings(dc_sd=sd)
            return JOB.start(c, "Copying", _then_library(dc.install, dc.open_library, sd), sd, sel)
    raise RuntimeError("unknown request")


def ls(path):
    """One folder's subfolders, and how many disc images it has, for our own
    folder picker."""
    path = path or os.path.expanduser("~")
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    dirs, discs = [], 0
    try:
        for n in sorted(os.listdir(path), key=str.lower):
            if n.startswith("."):
                continue
            p = os.path.join(path, n)
            if os.path.isdir(p):
                dirs.append(n)
            elif n.lower().endswith((".iso", ".wbfs", ".rvz", ".wia", ".zso", ".cso", ".cue", ".z64", ".n64", ".v64",
                                     ".gdi", ".cdi", ".gcm")):
                discs += 1
    except OSError:
        pass
    return {"path": path, "parent": parent, "dirs": dirs[:2000], "discs": discs, "sep": os.sep}


class Handler(BaseHTTPRequestHandler):
    server_version = "RetroShelf"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _local(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "this computer only"})
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            return self._send(200, open(os.path.join(WEB, "index.html"), "rb").read(), "text/html; charset=utf-8")
        if u.path == "/icon.png":
            return self._send(200, open(os.path.join(WEB, "icon.png"), "rb").read(), "image/png")
        if u.path == "/api/img":
            p = q.get("p", [""])[0]
            if p in common.IMAGES and os.path.isfile(p):
                ext = p.lower().rsplit(".", 1)[-1]
                return self._send(200, open(p, "rb").read(), "image/png" if ext == "png" else "image/jpeg")
            return self._send(404, {"error": "not found"})
        if u.path == "/api/state":
            return self._send(200, state(q.get("c", ["wii"])[0], q.get("sd", [""])[0]))
        if u.path == "/api/ls":
            return self._send(200, ls(q.get("path", [""])[0]))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        # Only the page itself: a custom header can't come from another site's form.
        if not self._local() or self.headers.get("X-Retro-Shelf") != "1":
            return self._send(403, {"error": "this computer only"})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            b = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad request"})
        parts = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        try:
            if parts == ["api", "stop"]:
                JOB.cancel.set()
                return self._send(200, {"ok": True})
            if parts == ["api", "quit"]:
                JOB.cancel.set()
                QUIT.set()
                return self._send(200, {"ok": True})
            if parts == ["api", "settings"]:
                kw = {}
                if "ra_user" in b:
                    kw["ra_user"] = b["ra_user"].strip()
                if "ra_key" in b and b["ra_key"].strip():
                    kw["ra_key"] = b["ra_key"].strip()
                common.update_settings(**kw)
                ra._mem.clear()
                return self._send(200, {"ok": True})
            if len(parts) == 3 and parts[0] == "api":
                r = action(parts[1], parts[2], b)
                if r is False:
                    return self._send(409, {"error": "Busy: wait for the running job to finish, or press Stop."})
                if r is True:
                    return self._send(200, {"ok": True})
                return self._send(200, r)
        except RuntimeError as e:
            return self._send(409, {"error": str(e)})
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})
        self._send(404, {"error": "not found"})


def serve(port=18290):
    """Starts the server on the first free port from port on."""
    for p in range(port, port + 20):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("no free port")
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]
