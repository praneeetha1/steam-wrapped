"""Stream data/games.json (FronkonGames Steam dataset, ~1 GB) into a slim data/catalog.parquet.
Source: https://huggingface.co/datasets/FronkonGames/steam-games-dataset
"""
import json
import ijson
import pandas as pd

KEEP = ["name", "release_date", "price", "positive", "negative", "estimated_owners",
        "median_playtime_forever", "average_playtime_forever", "short_description", "header_image"]

rows = []
with open("data/games.json", "rb") as f:
    for appid, g in ijson.kvitems(f, ""):
        r = {"appid": int(appid), **{k: g.get(k) for k in KEEP}}
        r["genres"] = list(g.get("genres") or [])
        r["categories"] = list(g.get("categories") or [])
        r["tags"] = json.dumps(g.get("tags") or {})  # {tag: votes}; JSON string keeps parquet simple
        rows.append(r)

df = pd.DataFrame(rows)
for c in ["price"]:
    df[c] = df[c].astype(float)
for c in ["positive", "negative", "median_playtime_forever", "average_playtime_forever"]:
    df[c] = df[c].astype(int)
df.to_parquet("data/catalog.parquet", index=False)
print(df.shape, "| with tags:", (df.tags != "{}").sum())
