"""Edge-case check for wrapped.build: odd libraries must give a usable result, never a crash.
Run: .venv/bin/python test_edge.py   (offline; needs data/catalog.parquet)
"""
import copy, json
from recommend import load_catalog
from wrapped import build

Y = 2026
IN_Y, OLD = 1780000000, 1700000000   # a 2026 timestamp and a 2023 one
STARDEW, PORTAL2, UNKNOWN = 413150, 620, 999999999

CASES = {
    "one unplayed game, no dates": {"games": [{"appid": STARDEW, "name": "Stardew Valley", "hours": 0}], "wishlist": []},
    "only games missing from the catalog": {"games": [{"appid": UNKNOWN, "name": None, "hours": 12, "last_played": IN_Y}], "wishlist": []},
    "dates, but nothing played this year": {"games": [{"appid": STARDEW, "name": "Stardew Valley", "hours": 40, "last_played": OLD}], "wishlist": []},
    "this year's games all at 0 hours": {"games": [{"appid": STARDEW, "name": "Stardew Valley", "hours": 0, "last_played": IN_Y},
                                                    {"appid": PORTAL2, "name": "Portal 2", "hours": 0, "last_played": IN_Y}], "wishlist": []},
    "one game this year": {"games": [{"appid": STARDEW, "name": "Stardew Valley", "hours": 5, "last_played": IN_Y}], "wishlist": [PORTAL2]},
    "only borrowed games": {"games": [{"appid": STARDEW, "name": "Stardew Valley", "hours": 9, "last_played": IN_Y, "shared": True}], "wishlist": []},
    "wishlist with an unknown game": {"games": [{"appid": PORTAL2, "name": "Portal 2", "hours": 3}], "wishlist": [{"appid": UNKNOWN, "date_added": IN_Y}]},
}

if __name__ == "__main__":
    c, X, vocab = load_catalog()
    for name, user in CASES.items():
        for prices in (None, {}):   # without and with (empty) live prices
            W = build(copy.deepcopy(user), c, X, vocab, Y, *(() if prices is None else (prices, "INR")))
            json.dumps(W)   # must be serialisable
            assert W["hours"] >= 0 and len(W["top3"]) <= 3 and len(W["months"]) == 12, name
            assert all(g["pct"] >= 0 for g in W["genres"]) and isinstance(W["next"], list), name
            assert W["has_dates"] or W["busiest"] is None, name
        print(f"ok  {name}: hours={W['hours']} games={W['n_games']} has_dates={W['has_dates']} top3={len(W['top3'])} genres={len(W['genres'])} next={len(W['next'])} char={bool(W['character']['match'])}")
