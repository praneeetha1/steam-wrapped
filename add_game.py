"""Log a game you played outside your library (family sharing, another PC, console) by name.
Usage: .venv/bin/python add_game.py <steamid> "It Takes Two" 18
"""
import json, sys
import pandas as pd

sid, name, hours = sys.argv[1], sys.argv[2], float(sys.argv[3])
c = pd.read_parquet("data/catalog.parquet")
hit = c[c.name.str.lower() == name.lower()]
if hit.empty:
    hit = c[c.name.str.contains(name, case=False, regex=False)]
if hit.empty:
    sys.exit(f"'{name}' not in catalog")
g = hit.assign(n=hit.positive + hit.negative).sort_values("n", ascending=False).iloc[0]

path = f"data/users/{sid}.json"
u = json.load(open(path))
u["games"] = [x for x in u["games"] if x["appid"] != int(g.appid)]
u["games"].append({"appid": int(g.appid), "name": g["name"], "hours": hours, "hours_2weeks": 0, "shared": True, "manual": True})
json.dump(u, open(path, "w"), indent=1)
print(f"added {g['name']} ({hours} h) -> {path}")
