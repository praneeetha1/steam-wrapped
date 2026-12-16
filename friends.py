"""Your friends' wraps, as one JSON: who, friends since, and the same numbers the site shows for you.
Run: .venv/bin/python friends.py <your profile> [year]   -> data/friends.json  (stays local: data/ is not in git)
Only friends whose game details are public come back; the rest are listed under "private".
Drop a friend's localconfig.vdf in data/friends/<their name>/ to get their numbers for the year, not all-time.
"""
import json, os, sys
from datetime import datetime
from probe import STEAM, STEAM_KEY, call
from fetch_user import FetchError, fetch_replays, fetch_user
from recommend import load_catalog
from wrapped import build
from import_localconfig import parse_vdf, apps_from
from server import merge_local

KEEP = ("hours", "n_games", "lifetime_hours", "busiest", "genres", "top3", "top5", "character", "wishlist", "has_dates")


def friends_of(sid):
    st, j = call(f"{STEAM}/ISteamUser/GetFriendList/v1/", {"key": STEAM_KEY, "steamid": sid})
    if st != 200:
        return []   # friend list private, or Steam down
    return sorted(j.get("friendslist", {}).get("friends", []), key=lambda f: f.get("friend_since", 0))


def slim(W):
    out = {k: W.get(k) for k in KEEP}
    out["top3"] = [{"name": g["name"], "hours": g["hours"]} for g in W["top3"]]
    out["top5"] = [{"name": g["name"], "hours": g["hours"]} for g in W.get("top5") or []]
    out["genres"] = [{"name": g["name"], "pct": g["pct"]} for g in W["genres"]]
    c = W["character"]
    out["character"] = {"habit": c["habit"], "match": c["match"]["name"] if c["match"] else None}
    return out


if __name__ == "__main__":
    me = fetch_user(sys.argv[1])
    year = int(sys.argv[2]) if len(sys.argv) > 2 else datetime.now().year
    c, X, vocab = load_catalog()
    out = {"me": me["name"], "year": year, "friends": [], "private": []}
    for f in friends_of(me["steamid"]):
        since = datetime.fromtimestamp(f["friend_since"]).strftime("%Y-%m-%d") if f.get("friend_since") else None
        try:
            u = fetch_user(f["steamid"])
        except FetchError as e:
            out["private"].append({"steamid": f["steamid"], "since": since, "why": str(e)})
            continue
        p = f"data/friends/{u['name']}/localconfig.vdf"   # a friend's own file, if they sent one: gives last-played dates
        if os.path.exists(p):
            merge_local(u, {str(k): v for k, v in apps_from(parse_vdf(open(p, encoding="utf-8", errors="replace").read())).items()})
        u["replay"], u["replay_past"] = fetch_replays(u["steamid"], year)
        W = build(u, c, X, vocab, year)
        out["friends"].append({"name": u["name"], "since": since} | slim(W))
        print(f"{u['name']:24} since {since}  {W['hours']} h  {W['n_games']} games  top: {W['top3'][0]['name'] if W['top3'] else '-'}")
    out["friends"].sort(key=lambda x: -x["hours"])
    json.dump(out, open("data/friends.json", "w"), indent=1)
    print(f"{len(out['friends'])} friends with public games, {len(out['private'])} without -> data/friends.json")
