"""Draft website server. Stdlib only, local use.
Run:  .venv/bin/python server.py      then open http://localhost:8765   (needs Steam access, e.g. mobile data)

GET  /             -> site.html
POST /api/wrapped  -> {"profile": "<url|id|name>", "local": {appid: {hours, hours_2weeks, last_played}}}  (local is optional,
                      parsed in the browser from localconfig.vdf) -> wrapped JSON, or {"error": code}
Nothing is stored. Hosted: set PORT (binds 0.0.0.0) and STEAM_API_KEY in the environment.
"""
import json, os, re, sys, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from fetch_user import FetchError, fetch_user
from prices import get_prices
from recommend import load_catalog
from wrapped import build

MAX_BODY = 2_000_000
LIMIT, WINDOW, DAILY = 8, 600, 5000   # per visitor per 10 minutes; whole site per day (Steam allows 100k key calls a day)
_hits = {}   # ip -> recent request times.  ponytail: in memory, one process; move to redis if there is ever more than one worker


def allowed(ip, now=None):
    """Rate limit: True if this visitor (and the site as a whole today) may make another request."""
    now = now or time.time()
    if len(_hits) > 50_000:   # forget everyone rather than grow without bound
        _hits.clear()
    day = _hits.setdefault("*", [])
    day[:] = [t for t in day if now - t < 86400]
    mine = _hits.setdefault(ip, [])
    mine[:] = [t for t in mine if now - t < WINDOW]
    if len(mine) >= LIMIT or len(day) >= DAILY:
        return False
    mine.append(now); day.append(now)
    return True


def merge_local(user, local):
    """Add family-shared games + last-played dates from the browser-parsed localconfig. Owned hours stay from the API."""
    mine = {g["appid"]: g for g in user["games"]}
    for k, p in list(local.items())[:5000]:
        try:
            appid, hours, lp = int(k), float(p.get("hours", 0)), int(p.get("last_played", 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if not (0 < hours < 200_000):
            continue
        if appid in mine and not mine[appid].get("shared"):
            if lp:
                mine[appid]["last_played"] = lp
        else:
            mine[appid] = {"appid": appid, "name": mine.get(appid, {}).get("name"), "hours": round(hours, 1),
                           "hours_2weeks": 0, "shared": True, "last_played": lp}
    user["games"] = list(mine.values())


class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?")[0] != "/":
            return self.send(404, {"error": "not_found"})
        self.send(200, open("site.html").read().replace("__DEMO__", "null").encode(), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path != "/api/wrapped":
            return self.send(404, {"error": "not_found"})
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= MAX_BODY:
            return self.send(413, {"error": "too_big"})
        # ponytail: trusts the host's proxy header; a visitor who fakes it only dodges their own limit, the daily cap still holds
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        if not allowed(ip):
            return self.send(200, {"error": "rate"})
        try:
            req = json.loads(self.rfile.read(n))
            profile = str(req["profile"]).strip()[:200]
            local = req.get("local") or {}
            assert profile and isinstance(local, dict)
        except Exception:
            return self.send(400, {"error": "bad_request"})
        try:
            user = fetch_user(profile)
        except FetchError as e:
            return self.send(200, {"error": str(e)})
        merge_local(user, local)
        # country: Steam profile, else the browser's language region, else US
        lang = re.search(r"-([A-Za-z]{2})\b", self.headers.get("Accept-Language", ""))
        cc = user.get("country") or (lang.group(1) if lang else "us")
        ids = [g["appid"] for g in user["games"]] + [w["appid"] for w in user["wishlist"]]
        prices, currency = get_prices(ids, cc)
        now = datetime.now()
        year = now.year if now.month >= 3 else now.year - 1   # in January and February people still want last year's wrap
        # Off until we know the Year in Review data respects each player's Replay sharing setting (private / friends / public):
        # the site must never show a Replay its owner hasn't shared. Turn back on once the privacy_state values are mapped.
        # user["replay"], user["replay_past"] = fetch_replays(user["steamid"], year)   # from fetch_user
        try:
            W = build(user, C, X, VOCAB, year, *((prices, currency) if currency else ()))
        except Exception as e:   # never leave the page hanging on a library we didn't foresee
            sys.stderr.write(f"build failed: {e!r}\n")
            return self.send(200, {"error": "server"})
        W["player"] = user.get("name")
        W["has_local"] = bool(local)
        self.send(200, W)

    def log_message(self, fmt, *args):  # keep profile URLs out of the console
        sys.stderr.write(f"{self.command} {self.path.split('?')[0]} {args[1] if len(args) > 1 else ''}\n")


if __name__ == "__main__":
    u = {"games": [{"appid": 1, "name": "A", "hours": 5}]}
    merge_local(u, {"1": {"hours": 99, "last_played": 7}, "2": {"hours": 3, "last_played": 8}, "x": {"hours": 1}, "3": "bad", "4": {"hours": -1}})
    g = {x["appid"]: x for x in u["games"]}
    assert g[1]["hours"] == 5 and g[1]["last_played"] == 7 and g[2]["shared"] and set(g) == {1, 2}
    assert all(allowed("t", 1000 + i) for i in range(LIMIT)) and not allowed("t", 1010) and allowed("t", 1000 + WINDOW + LIMIT)
    _hits.clear()
    print("loading catalog…")
    C, X, VOCAB = load_catalog()
    hosted = "PORT" in os.environ
    port = int(os.environ["PORT"]) if hosted else int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0" if hosted else "127.0.0.1", port), H).serve_forever()
