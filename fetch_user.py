"""Fetch a user's library + wishlist from Steam (needs Steam access, e.g. mobile data).
Usage: python3 fetch_user.py <profile URL | steamid64 | custom name>   -> data/users/<steamid>.json
"""
import json, os, sys
from datetime import datetime, timezone
from probe import STEAM, STEAM_KEY, call, parse_user


class FetchError(Exception):
    """code is one of: not_found, private, steam_down"""


def fetch_user(arg):
    kind, sid = parse_user(arg)
    if kind == "vanity":
        st, j = call(f"{STEAM}/ISteamUser/ResolveVanityURL/v1/", {"key": STEAM_KEY, "vanityurl": sid})
        if st != 200:
            raise FetchError("steam_down")
        if j.get("response", {}).get("success") != 1:
            raise FetchError("not_found")
        sid = j["response"]["steamid"]

    st, j = call(f"{STEAM}/ISteamUser/GetPlayerSummaries/v2/", {"key": STEAM_KEY, "steamids": sid})
    if st != 200:
        raise FetchError("steam_down")
    players = j.get("response", {}).get("players") or []
    if not players:
        raise FetchError("not_found")

    st, j = call(f"{STEAM}/IPlayerService/GetOwnedGames/v1/",
                 {"key": STEAM_KEY, "steamid": sid, "include_appinfo": 1, "include_played_free_games": 1})
    if st != 200:
        raise FetchError("steam_down")
    games = [{"appid": g["appid"], "name": g.get("name"), "hours": round(g.get("playtime_forever", 0) / 60, 1),
              "hours_2weeks": round(g.get("playtime_2weeks", 0) / 60, 1)} | ({"last_played": g["rtime_last_played"]} if g.get("rtime_last_played") else {})
             for g in j.get("response", {}).get("games", [])]
    if not games:  # public profiles with hidden game details return an empty response
        raise FetchError("private")

    # Family Sharing: borrowed games never appear in owned games, but recently played (2 weeks) includes them.
    st, j = call(f"{STEAM}/IPlayerService/GetRecentlyPlayedGames/v1/", {"key": STEAM_KEY, "steamid": sid})
    owned = {g["appid"] for g in games}
    for g in (j.get("response", {}).get("games", []) if st == 200 else []):
        if g["appid"] not in owned:
            games.append({"appid": g["appid"], "name": g.get("name"), "hours": round(g.get("playtime_forever", 0) / 60, 1),
                          "hours_2weeks": round(g.get("playtime_2weeks", 0) / 60, 1), "shared": True})

    st, j = call(f"{STEAM}/IWishlistService/GetWishlist/v1/", {"steamid": sid})
    wishlist = [{"appid": w["appid"], "date_added": w.get("date_added"), "priority": w.get("priority", 0)}
                for w in sorted(j.get("response", {}).get("items", []) if st == 200 else [], key=lambda w: w.get("priority", 0))]
    return {"steamid": sid, "name": players[0].get("personaname"), "country": players[0].get("loccountrycode"), "games": games, "wishlist": wishlist}


def fetch_replay(sid, year):
    """Steam Replay (Year in Review): exact playtime per game and per month for `year`. Undocumented endpoint behind the
    store's Replay page; None when it isn't out yet (mid-December), the profile hides it, or the call fails.
    ponytail: undocumented, may change without notice; callers fall back to the last-played estimate."""
    try:
        st, j = call(f"{STEAM}/ISaleFeatureService/GetUserYearInReview/v1/", {"key": STEAM_KEY, "steamid": sid, "year": year})
        p = j["response"]["stats"]["playtime_stats"]
        T = p["total_stats"]["total_playtime_seconds"]
    except Exception:
        return None
    if st != 200 or not T:
        return None
    games = {g["appid"]: g["total_playtime_percentagex100"] / 1e4 * T / 3600 for g in p.get("game_summary", [])}
    games |= {g["appid"]: g["stats"]["total_playtime_seconds"] / 3600 for g in p.get("games", [])}   # top 10 come exact to the second
    months = [0.0] * 12
    for m in p.get("months", []):
        months[datetime.fromtimestamp(m["rtime_month"], timezone.utc).month - 1] = m["stats"]["total_playtime_seconds"] / 3600
    return {"hours": T / 3600, "games": {a: round(h, 1) for a, h in games.items()}, "months": [round(h, 1) for h in months],
            "sessions": p["total_stats"].get("total_sessions"), "streak": p.get("playtime_streak", {}).get("longest_consecutive_days"),
            "new": sum(bool(g.get("new_this_year")) for g in p.get("game_summary", []))}


def fetch_replays(sid, year, first=2022):
    """This year's Replay (exact, or None before Steam publishes it) and the hours per game from every earlier Replay,
    which turn lifetime hours into an estimate for this year: lifetime - hours already counted in past years."""
    past = {}
    for y in range(first, year):   # Replay starts in 2022
        for a, h in ((fetch_replay(sid, y) or {}).get("games") or {}).items():
            past[a] = past.get(a, 0) + h
    return fetch_replay(sid, year), past


if __name__ == "__main__":
    u = fetch_user(sys.argv[1])
    os.makedirs("data/users", exist_ok=True)
    out = f"data/users/{u['steamid']}.json"
    # Keep shared games seen in earlier fetches once they drop out of the 2-week window (hours never go down).
    if os.path.exists(out):
        seen = {g["appid"]: g for g in json.load(open(out))["games"] if g.get("shared")}
        now = {g["appid"] for g in u["games"]}
        u["games"] += [g | {"hours_2weeks": 0} for a, g in seen.items() if a not in now]
    json.dump(u, open(out, "w"), indent=1)
    shared = [g["name"] for g in u["games"] if g.get("shared")]
    print(f"{len(u['games'])} games ({len(shared)} via family sharing: {shared}), {len(u['wishlist'])} wishlist -> {out}")
