"""Merge playtime from the Steam client's localconfig.vdf (covers family-shared games) into a user file.

File lives at  Windows: C:\\Program Files (x86)\\Steam\\userdata\\<n>\\config\\localconfig.vdf
               Mac:     ~/Library/Application Support/Steam/userdata/<n>/config/localconfig.vdf
Usage: python3 import_localconfig.py <steamid64> data/localconfig.vdf
"""
import json, re, sys
from datetime import datetime, timezone

TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def parse_vdf(text):
    """Minimal Valve KeyValues parser -> nested dict."""
    stack, cur, key = [], {}, None
    for s, b in TOKEN.findall(text):
        if b == "{":
            new = {}
            cur[key] = new
            stack.append(cur)
            cur, key = new, None
        elif b == "}":
            cur = stack.pop()
        elif key is None:
            key = s
        else:
            cur[key], key = s, None
    return cur


def apps_from(vdf):
    root = next(iter(vdf.values()))
    apps = root.get("Software", {}).get("Valve", {}).get("Steam", {}).get("apps", {})
    out = {}
    for appid, v in apps.items():
        if not appid.isdigit() or not isinstance(v, dict):
            continue
        mins = int(v.get("Playtime", 0) or 0)
        if mins > 0:
            out[int(appid)] = {"hours": round(mins / 60, 1), "hours_2weeks": round(int(v.get("Playtime2wks", 0) or 0) / 60, 1),
                               "last_played": int(v.get("LastPlayed", 0) or 0)}
    return out


if __name__ == "__main__":
    demo = parse_vdf('"Root" { "Software" { "Valve" { "Steam" { "apps" { "10" { "Playtime" "90" "LastPlayed" "5" } "x" "y" } } } } }')
    assert apps_from(demo) == {10: {"hours": 1.5, "hours_2weeks": 0.0, "last_played": 5}}
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sid, path = sys.argv[1], sys.argv[2]
    local = apps_from(parse_vdf(open(path, encoding="utf-8", errors="replace").read()))
    user_path = f"data/users/{sid}.json"
    u = json.load(open(user_path))
    mine = {g["appid"]: g for g in u["games"]}
    added, updated = [], 0
    for appid, p in local.items():
        if appid in mine and not mine[appid].get("shared"):
            if p["last_played"]:
                mine[appid]["last_played"] = p["last_played"]
            continue  # owned: API hours are authoritative
        g = mine.get(appid, {"appid": appid, "name": None, "shared": True})
        if g.get("name") is None:
            added.append(appid)
        g.update(p)
        mine[appid] = g
        updated += 1
    u["games"] = list(mine.values())
    json.dump(u, open(user_path, "w"), indent=1)
    print(f"{len(local)} launched apps in localconfig | {updated} shared games merged | {len(added)} new without names (wrapped.py fills from catalog): {added}")
