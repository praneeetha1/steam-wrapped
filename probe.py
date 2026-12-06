"""v0 feasibility probe: what can we actually read for ONE Steam user (yourself)?

Usage:
  export STEAM_API_KEY=...   # https://steamcommunity.com/dev/apikey
  export ITAD_API_KEY=...    # optional, https://isthereanydeal.com/apps/my/
  python3 probe.py <steamid64 | custom-url-name | profile URL>

Prints a summary and writes probe_report.json next to this file. Stdlib only.
"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

STEAM = "https://api.steampowered.com"
STORE = "https://store.steampowered.com/api"
ITAD = "https://api.isthereanydeal.com"

# Load KEY=value lines from .env next to this file; real env vars win.
_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(_p):
    for _line in open(_p):
        _k, _sep, _v = _line.strip().partition("=")
        if _sep and not _k.startswith("#"):
            os.environ.setdefault(_k.strip().removeprefix("export "), _v.strip().strip("'\""))

STEAM_KEY = os.environ.get("STEAM_API_KEY", "")
ITAD_KEY = os.environ.get("ITAD_API_KEY", "")


def call(url, params=None, body=None):
    """Returns (status, parsed_json_or_error_text). Never prints the URL (it contains keys)."""
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "steam-wrapped-probe/0.1",
                                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:200]
    except Exception as e:  # timeouts, DNS, bad JSON
        return None, repr(e)[:200]


def parse_user(s):
    """-> ('id', steamid64) or ('vanity', name)."""
    s = s.strip().rstrip("/")
    if m := re.search(r"/profiles/(\d{17})", s):
        return "id", m.group(1)
    if m := re.search(r"/id/([^/]+)", s):
        return "vanity", m.group(1)
    if re.fullmatch(r"7656\d{13}", s):
        return "id", s
    return "vanity", s


def ts(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d") if t else None


def main(user_arg):
    if not STEAM_KEY:
        sys.exit("Set STEAM_API_KEY first.")
    R = {}  # report: probe name -> result dict

    # 1. Resolve id
    kind, val = parse_user(user_arg)
    if kind == "vanity":
        st, j = call(f"{STEAM}/ISteamUser/ResolveVanityURL/v1/", {"key": STEAM_KEY, "vanityurl": val})
        if st != 200 or j.get("response", {}).get("success") != 1:
            sys.exit(f"Could not resolve '{val}': {st} {j}")
        val = j["response"]["steamid"]
    sid = val

    # 2. Profile visibility (3 = public)
    st, j = call(f"{STEAM}/ISteamUser/GetPlayerSummaries/v2/", {"key": STEAM_KEY, "steamids": sid})
    p = (j.get("response", {}).get("players") or [{}])[0] if st == 200 else {}
    R["profile"] = {"ok": bool(p), "status": st, "visibility": p.get("communityvisibilitystate"),
                    "account_created": ts(p.get("timecreated"))}

    # 3. Owned games + lifetime playtime
    st, j = call(f"{STEAM}/IPlayerService/GetOwnedGames/v1/",
                 {"key": STEAM_KEY, "steamid": sid, "include_appinfo": 1, "include_played_free_games": 1})
    games = j.get("response", {}).get("games", []) if st == 200 else []
    games.sort(key=lambda g: -g.get("playtime_forever", 0))
    R["owned_games"] = {
        "ok": bool(games), "status": st, "count": len(games),
        "fields": sorted(games[0].keys()) if games else [],
        "total_hours": round(sum(g.get("playtime_forever", 0) for g in games) / 60, 1),
        "never_played_pct": round(100 * sum(g.get("playtime_forever", 0) == 0 for g in games) / len(games), 1) if games else None,
        "with_last_played_date": sum(bool(g.get("rtime_last_played")) for g in games),
        "top5": [(g.get("name"), round(g.get("playtime_forever", 0) / 60, 1)) for g in games[:5]],
    }

    # 4. Recently played (last 2 weeks)
    st, j = call(f"{STEAM}/IPlayerService/GetRecentlyPlayedGames/v1/", {"key": STEAM_KEY, "steamid": sid})
    R["recently_played"] = {"ok": st == 200, "status": st, "count": j.get("response", {}).get("total_count") if st == 200 else None}

    # 5. Achievements with unlock times (top 5 played games) -> history proxy
    ach = []
    for g in games[:5]:
        st, j = call(f"{STEAM}/ISteamUserStats/GetPlayerAchievements/v1/",
                     {"key": STEAM_KEY, "steamid": sid, "appid": g["appid"]})
        a = j.get("playerstats", {}).get("achievements", []) if st == 200 else []
        times = [x["unlocktime"] for x in a if x.get("achieved")]
        ach.append({"game": g.get("name"), "status": st, "total": len(a), "unlocked": len(times),
                    "first": ts(min(times)) if times else None, "last": ts(max(times)) if times else None})
        time.sleep(0.3)
    R["achievements"] = {"ok": any(x["unlocked"] for x in ach), "per_game": ach}

    # 6. Friends (only if friends list is public)
    st, j = call(f"{STEAM}/ISteamUser/GetFriendList/v1/", {"key": STEAM_KEY, "steamid": sid})
    R["friends"] = {"ok": st == 200, "status": st, "count": len(j.get("friendslist", {}).get("friends", [])) if st == 200 else None}

    # 7. Wishlist
    st, j = call(f"{STEAM}/IWishlistService/GetWishlist/v1/", {"steamid": sid})
    wl = j.get("response", {}).get("items", []) if st == 200 else []
    R["wishlist"] = {"ok": st == 200, "status": st, "count": len(wl), "fields": sorted(wl[0].keys()) if wl else []}

    # 8. Store details: INR price + genres/categories (one app per call)
    sample = [w["appid"] for w in wl[:3]] or [g["appid"] for g in games[:3]]
    store = []
    for appid in sample:
        st, j = call(f"{STORE}/appdetails", {"appids": appid, "cc": "in", "l": "english"})
        d = j.get(str(appid), {}).get("data", {}) if st == 200 else {}
        store.append({"appid": appid, "status": st, "name": d.get("name"),
                      "price_inr": d.get("price_overview", {}).get("final_formatted"),
                      "genres": [x["description"] for x in d.get("genres", [])][:4],
                      "has_categories": bool(d.get("categories"))})
        time.sleep(1.5)  # store endpoint throttles hard (~200 req / 5 min)
    R["store_details"] = {"ok": any(s["name"] for s in store), "sample": store}

    # 9. SteamSpy user tags (for recommendations)
    if sample:
        st, j = call("https://steamspy.com/api.php", {"request": "appdetails", "appid": sample[0]})
        tags = list(j.get("tags", {}).keys())[:8] if st == 200 and isinstance(j.get("tags"), dict) else []
        R["steamspy_tags"] = {"ok": bool(tags), "status": st, "appid": sample[0], "tags": tags}

    # 10. ITAD price history (endpoint paths from memory: unverified, that's what this checks)
    if ITAD_KEY and sample:
        st, j = call(f"{ITAD}/lookup/id/shop/61/v1", {"key": ITAD_KEY}, [f"app/{a}" for a in sample])
        ids = [v for v in (j.values() if isinstance(j, dict) else []) if v]
        itad = {"lookup_status": st, "lookup_found": len(ids)}
        if ids:
            for country in ("IN", "US"):
                st, h = call(f"{ITAD}/games/history/v2",
                             {"key": ITAD_KEY, "id": ids[0], "country": country, "shops": 61, "since": "2010-01-01T00:00:00Z"})
                rows = h if isinstance(h, list) else []
                itad[f"history_{country}"] = {"status": st, "entries": len(rows),
                                              "oldest": min((r.get("timestamp", "") for r in rows), default=None),
                                              "sample": rows[:1] or (h if not rows else None)}
            st, lo = call(f"{ITAD}/games/historylow/v1", {"key": ITAD_KEY, "country": "IN"}, ids[:3])
            itad["historylow_status"] = st
        R["itad"] = {"ok": any(itad.get(f"history_{c}", {}).get("entries") for c in ("IN", "US")), **itad}
    else:
        R["itad"] = {"ok": None, "note": "skipped: set ITAD_API_KEY"}

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe_report.json")
    with open(out, "w") as f:
        json.dump(R, f, indent=2, default=str)
    for k, v in R.items():
        mark = {True: "OK  ", False: "FAIL", None: "SKIP"}[v.get("ok")]
        print(f"[{mark}] {k}: {json.dumps({x: y for x, y in v.items() if x != 'ok'}, default=str)[:300]}")
    print(f"\nFull report: {out}")


if __name__ == "__main__":
    assert parse_user("76561198000000000") == ("id", "76561198000000000")
    assert parse_user("https://steamcommunity.com/profiles/76561198000000000/") == ("id", "76561198000000000")
    assert parse_user("https://steamcommunity.com/id/gaben") == ("vanity", "gaben")
    assert parse_user("gaben") == ("vanity", "gaben")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
