"""What RetroAchievements knows: each console's games with their hashes
(one request per console, kept a day), and a game's named hashes (which
disc versions its set supports). Uses the RA Web API: a username and the
Web API key from retroachievements.org/settings. A key saved by xeRAbora
is picked up when Retro Shelf has none of its own."""

import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import common

API = os.environ.get("RETRO_SHELF_TEST_WEB", "https://retroachievements.org/API/")
CONSOLES = {"wii": 19, "gc": 16, "ps2": 21, "psx": 12, "n64": 2, "dc": 40}
DAY = 86400
_lock = threading.Lock()
_mem = {}
_last = [0.0]


def credentials():
    s = common.settings()
    user, key = s.get("ra_user", ""), s.get("ra_key", "")
    if user and key:
        return user, key, "Retro Shelf"
    # xeRAbora keeps them in its config folder
    if common.IS_WIN:
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or "", "xerabora")
    else:
        base = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "xerabora")
    try:
        u = open(os.path.join(base, "credentials")).readline().strip()
        k = open(os.path.join(base, "apikey")).readline().strip()
        if u and k:
            return u, k, "xeRAbora"
    except OSError:
        pass
    return "", "", ""


def have_key():
    return bool(credentials()[1])


def _get(endpoint, query):
    user, key, _ = credentials()
    if not key:
        raise RuntimeError("no Web API key")
    url = f"{API}{endpoint}?z={urllib.parse.quote(user)}&y={urllib.parse.quote(key)}&{query}"
    # RA refuses more than a few requests a second: pace them, wait after a refusal
    for attempt in range(5):
        with _lock:
            wait = _last[0] + 0.4 - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "RetroShelf/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError("RetroAchievements refused the username and Web API key")
            if e.code != 429 and attempt >= 1:
                raise
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt >= 2:
                raise
        time.sleep(3 * (attempt + 1))
    raise RuntimeError("RetroAchievements did not answer")


def _cached(name, max_age, fetch):
    """What fetch() returned, from memory or the cache folder while it is
    younger than max_age seconds."""
    if name in _mem and time.time() - _mem[name][0] < max_age:
        return _mem[name][1]
    path = os.path.join(common.settings_dir(), "ra-cache", name + ".json")
    try:
        if time.time() - os.path.getmtime(path) < max_age:
            data = json.load(open(path, encoding="utf-8"))
            _mem[name] = (time.time(), data)
            return data
    except (OSError, ValueError):
        pass
    data = fetch()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(data, open(path, "w", encoding="utf-8"))
    _mem[name] = (time.time(), data)
    return data


def console_games(console):
    """[{id, title, ach, hashes:[md5]}] for games with achievements."""
    cid = CONSOLES[console]

    def fetch():
        rows = _get("API_GetGameList.php", f"i={cid}&f=1&h=1")
        return [{"id": r.get("ID"), "title": r.get("Title", ""), "ach": r.get("NumAchievements", 0),
                 "hashes": [h.lower() for h in (r.get("Hashes") or [])]} for r in rows if isinstance(r, dict)]
    return _cached(f"games-{cid}", DAY, fetch)


def game_hashes(game_id):
    """[(md5, name)] RA lists for a game: which disc versions its set supports."""
    def fetch():
        j = _get("API_GetGameHashes.php", f"i={game_id}")
        return [[r.get("MD5", "").lower(), r.get("Name", "")] for r in j.get("Results", [])]
    return [tuple(x) for x in _cached(f"hashes-{game_id}", DAY, fetch)]


def squash(title):
    """Title reduced to letters and digits: 'Last Story, The' == 'The Last Story'."""
    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    words = [w for w in re.split(r"[^a-z0-9]+", t) if w and w != "the"]
    return "".join(words)


def plain_dump(name):
    """'Title (Region) (En,Fr) (Rev 1)': a plain dump, not a translation or hack."""
    groups = re.findall(r"\(([^)]*)\)", name)
    if not groups:
        return False
    for g in groups[1:]:
        if g.startswith("Rev ") or g.startswith("Disc "):
            continue
        if not re.fullmatch(r"[A-Z][a-z](,[A-Z][a-z])+", g):
            return False
    return not re.search(r"\.(wbfs|iso)", name, re.I)


def supported_list(names):
    out = []
    for n in names:
        if not plain_dump(n):
            continue
        m = re.search(r"\(([^)]*)\)", n)
        rev = re.search(r"\(Rev [^)]*\)", n)
        s = m.group(1) + (" " + rev.group(0) if rev else "")
        if s not in out:
            out.append(s)
    return "; ".join(out)


WII_REGION = {"E": "(USA", "N": "(USA", "J": "(Japan", "K": "(Korea", "Q": "(Korea", "T": "(Korea", "W": "(Taiwan"}


def check(console, md5, titles=(), gid=None, rev=0, allow_pick=False):
    """What RA says about one game:
    {state: supported|picked|other|none|unchecked, game, title, label, ra_hash, supported, why}
    picked: the image's hash is not RA's, but RA has a hash for the same
    disc (a Wii WBFS that left out the update partition)."""
    res = {"state": "unchecked", "game": 0, "title": "", "label": "", "ra_hash": "", "supported": "", "why": ""}
    if not have_key():
        res["why"] = "no Web API key"
        return res
    try:
        games = console_games(console)
    except Exception as e:
        res["why"] = str(e)
        return res
    md5 = (md5 or "").lower()
    game = None
    if md5:
        game = next((g for g in games if md5 in g["hashes"]), None)
        if game:
            res.update(state="supported", game=game["id"], title=game["title"], ra_hash=md5)
    if game is None:
        want = [w for w in (squash(t) for t in titles if t) if w]
        # RA joins a game's regional titles with " | ": any of them will do
        for w in want:                      # the first title given is the surest
            game = next((g for g in games if "[Subset" not in g["title"] and not g["title"].startswith("~")
                         and w in [squash(t) for t in [g["title"]] + g["title"].split(" | ")]), None)
            if game:
                break
        if game is None:
            res["state"] = "none"
            return res
        res.update(game=game["id"], title=game["title"])
    try:
        named = game_hashes(game["id"])
    except Exception as e:
        if res["state"] == "unchecked":
            res["why"] = str(e)
        return res
    res["supported"] = supported_list([n for _, n in named])
    if res["state"] == "supported":
        res["label"] = next((n for h, n in named if h == md5), "")
        return res
    if allow_pick and gid:
        region = WII_REGION.get(gid[3], "(Europe")
        picks = []
        for h, n in named:
            if region not in n or not plain_dump(n):
                continue
            has_rev = "(Rev " in n
            if (rev == 0 and has_rev) or (rev and f"(Rev {rev})" not in n):
                continue
            picks.append((h, n))
        if len(picks) == 1:
            res.update(state="picked", ra_hash=picks[0][0], label=picks[0][1])
            return res
    res["state"] = "other"
    return res


def note(r, console_name=""):
    """The result of check() in words, for the page."""
    s = r["state"]
    if s == "supported":
        return f"RetroAchievements supports this dump{' (' + r['label'] + ')' if r['label'] else ''}"
    if s == "picked":
        return f"RetroAchievements supports this version ({r['label']})"
    if s == "other":
        return "Not a version RetroAchievements supports" + (f"; it supports: {r['supported']}" if r["supported"] else "")
    if s == "none":
        return "No RetroAchievements set found"
    if r.get("why") == "no Web API key":
        return "Not checked: add your RetroAchievements Web API key in Settings"
    return "Not checked" + (f": {r['why']}" if r.get("why") else "")
