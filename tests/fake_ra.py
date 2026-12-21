"""A stand-in for RetroAchievements' Web API: API_GetGameList (with
hashes) and API_GetGameHashes, from a JSON file:
  {"19": [{"ID": 1, "Title": "...", "NumAchievements": 5, "Hashes": [...],
           "Named": [["md5", "Name (USA) (En,Fr)"], ...]}], ...}
    python3 tests/fake_ra.py PORT GAMES.json"""
import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

DB = json.load(open(sys.argv[2]))


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if q.get("y", [""])[0] != "KEY":
            return self.reply({"message": "unauthorized"}, 401)
        if u.path.endswith("API_GetGameList.php"):
            rows = DB.get(q["i"][0], [])
            return self.reply([{k: v for k, v in r.items() if k != "Named" and (k != "Hashes" or q.get("h") == ["1"])}
                               for r in rows])
        if u.path.endswith("API_GetGameHashes.php"):
            gid = int(q["i"][0])
            for rows in DB.values():
                for r in rows:
                    if r["ID"] == gid:
                        return self.reply({"Results": [{"MD5": h, "Name": n} for h, n in r.get("Named", [])]})
            return self.reply({"Results": []})
        self.reply({}, 404)


HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
