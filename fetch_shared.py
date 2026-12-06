"""Pull ALL family-shared games with your real playtime (needs your own logged-in token, not the API key).

1. Logged in to Steam in a browser, open https://store.steampowered.com/pointssummary/ajaxgetasyncconfig
2. Put the webapi_token value in .env as STEAM_TOKEN=...   (expires in ~24 h, never paste it in chat)
3. python3 fetch_shared.py <steamid64>

Or, no token: on https://store.steampowered.com/account/familymanagement open DevTools > Network, reload,
filter "GetSharedLibraryApps", save the response as data/shared_raw.json, then
   python3 fetch_shared.py <steamid64> data/shared_raw.json
"""
import json, os, sys
from probe import STEAM, call

sid = sys.argv[1]
if len(sys.argv) > 2:  # saved GetSharedLibraryApps response from the browser's Network tab (no token needed)
    j = json.load(open(sys.argv[2]))
else:
    TOKEN = os.environ.get("STEAM_TOKEN", "")
    if not TOKEN:
        sys.exit("Give a saved JSON path, or set STEAM_TOKEN in .env (see docstring).")
    st, j = call(f"{STEAM}/IFamilyGroupsService/GetFamilyGroupForUser/v1/", {"access_token": TOKEN, "steamid": sid})
    fam = j.get("response", {}).get("family_groupid") if st == 200 else None
    if not fam:
        sys.exit(f"No family group found: {st} {str(j)[:200]}")
    st, j = call(f"{STEAM}/IFamilyGroupsService/GetSharedLibraryApps/v1/",
                 {"access_token": TOKEN, "family_groupid": fam, "include_own": 0, "include_excluded": 0, "language": "english"})
    if st != 200:
        sys.exit(f"API error {st}: {str(j)[:200]}")
apps = j.get("response", j).get("apps", [])
if not apps:
    sys.exit(f"No shared apps: {st} {str(j)[:200]}")
print("raw sample:", {k: v for k, v in apps[0].items() if k not in ("img_icon_hash", "capsule_filename")})

# rt_playtime unit check: Steam uses minutes here (Batman 32.7 h ~ 1962). Flag if it looks like seconds.
unit = 60
if max(a.get("rt_playtime", 0) for a in apps) > 60 * 24 * 365:
    unit = 3600
    print("!! rt_playtime looks like seconds, using /3600")

path = f"data/users/{sid}.json"
u = json.load(open(path))
mine = {g["appid"]: g for g in u["games"]}
added = []
for a in apps:
    if a.get("rt_playtime", 0) <= 0 or sid in map(str, a.get("owner_steamids", [])):
        continue
    g = {"appid": a["appid"], "name": a.get("name"), "hours": round(a["rt_playtime"] / unit, 1),
         "hours_2weeks": mine.get(a["appid"], {}).get("hours_2weeks", 0), "shared": True,
         "last_played": a.get("rt_last_played")}
    if a["appid"] not in mine or mine[a["appid"]].get("shared"):
        mine[a["appid"]] = g
        added.append(f"{g['name']} {g['hours']}h")
u["games"] = list(mine.values())
json.dump(u, open(path, "w"), indent=1)
print(f"{len(added)} shared games with playtime -> {path}\n" + "\n".join(added))
