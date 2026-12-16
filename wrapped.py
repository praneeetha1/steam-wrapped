"""Steam Wrapped <year>: user json (fetch_user.py + import_localconfig.py) + catalog -> data/wrapped.json + wrapped.html

Usage: .venv/bin/python wrapped.py data/users/<id>.json [year]

"This year" = games whose last_played falls in the year. Steam gives lifetime hours only, so a game carried
over from last year brings all its hours with it. ponytail: exact per-year hours need Jan-1 snapshots; add when the site runs.
"""
import json, math, sys
from collections import Counter
from datetime import datetime, timezone
import numpy as np
from recommend import load_catalog, recommend, engagement

TAG_GENERIC = {"Singleplayer", "Multiplayer", "Indie", "Action", "Adventure", "Casual", "Simulation", "RPG",
               "Great Soundtrack", "Atmospheric", "Story Rich", "Early Access", "Free to Play", "2D", "3D",
               "Third Person", "Third-Person", "First-Person", "Top-Down", "Isometric", "Side Scroller",
               "Online Co-Op", "Local Co-Op", "Local Multiplayer", "Controller", "Action-Adventure",
               "Realistic", "Stylized", "Colorful", "Cute", "Family Friendly", "Mature", "Nudity", "Violent", "Gore"}

# Habit: 6 archetypes. ponytail: hand rules, swap for clustering once we have >100 users.
HABITS = [
    ("Devotee", "One game owns your heart. Everything else is a side quest.", lambda f: f["top1_share"] >= 0.5),
    ("Collector", "Buying is half the fun. Playing is optional.", lambda f: f["unplayed_pct"] >= 0.4),
    ("Sampler", "A bite of everything, a full meal of nothing.", lambda f: f["avg_ratio"] < 0.4),
    ("Completionist", "You don't stop until the credits roll. Twice.", lambda f: f["avg_ratio"] >= 1.5),
    ("Wanderer", "Cozy today, horror tomorrow. No genre can hold you.", lambda f: f["tag_breadth"] >= 0.6),
    ("Regular", "Steady hours, trusted favourites, no drama.", lambda f: True),
]
TAG2TRAIT = {"Relaxing": ["cozy"], "Farming Sim": ["cozy", "patient"], "Life Sim": ["cozy", "caring"], "Cute": ["cozy"],
             "Horror": ["brave", "dark"], "Survival Horror": ["brave"], "Psychological Horror": ["dark"], "Zombies": ["brave"],
             "Stealth": ["patient", "loner"], "Superhero": ["brave"], "Co-op": ["social"], "Split Screen": ["social"],
             "Party Game": ["social", "chaotic"], "Choices Matter": ["clever", "curious"], "Multiple Endings": ["curious"],
             "Detective": ["clever"], "Mystery": ["curious"], "Puzzle": ["clever"], "Strategy": ["clever", "patient"],
             "Rogue-like": ["stubborn"], "Action Roguelike": ["stubborn"], "Difficult": ["stubborn"], "Souls-like": ["stubborn"],
             "Open World": ["curious"], "Exploration": ["curious"], "Building": ["patient"], "Sandbox": ["playful"],
             "Comedy": ["playful"], "Funny": ["playful"], "Dark": ["dark"], "Competitive": ["chaotic", "brave"],
             "Physics": ["chaotic"], "Emotional": ["caring"], "Story Rich": ["curious"], "Romance": ["caring"]}
HABIT2TRAIT = {"Devotee": ["stubborn", "patient"], "Collector": ["curious"], "Sampler": ["curious", "chaotic"],
               "Completionist": ["stubborn", "patient"], "Wanderer": ["curious", "playful"], "Regular": ["patient"]}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def top_pct(h, med, avg):
    """'Top X% of players'. ponytail: assumes log-normal playtime fitted from median+mean; swap for a real distribution if we get one."""
    if h <= 0 or med <= 0:
        return None
    sigma = math.sqrt(2 * math.log(avg / med)) if avg > med else 1.0
    z = (math.log(h) - math.log(med)) / sigma
    return max(1, round(100 * (1 - 0.5 * (1 + math.erf(z / math.sqrt(2))))))


def match_character(games, tag_w, habit, total):
    pool = json.load(open("characters.json"))
    user = {}
    for t, w in tag_w.items():
        for tr in TAG2TRAIT.get(t, []):
            user[tr] = user.get(tr, 0) + w
    for tr in HABIT2TRAIT[habit]:
        user[tr] = user.get(tr, 0) + 0.15 * sum(user.values())
    best = None
    for g in games:
        entry = pool.get(str(g["appid"]))
        if not entry or g["hours"] < 1:
            continue
        for name, traits in entry["characters"].items():
            score = sum(user.get(tr, 0) for tr in traits) * (0.5 + g["hours"] / total)
            if best is None or score > best[0]:
                best = (score, name, entry["game"], [tr for tr in traits if user.get(tr, 0) > 0][:3],
                        entry.get("images", {}).get(name), g["appid"])
    return best and {"name": best[1], "game": best[2], "traits": best[3], "image": best[4], "appid": best[5]}


def genre_share(games, k=5):
    """Steam genres ranked by share of hours. A game's hours are split evenly across its genres.
    Games the catalog doesn't know count towards the total but are never ranked as a genre called "Other"."""
    share, members = Counter(), {}
    tot = sum(g["hours"] for g in games) or 1
    for g in games:
        gs = g.get("genres") or ["Other"]
        for x in gs:
            share[x] += g["hours"] / len(gs)
            members.setdefault(x, []).append(g)
    return [{"name": x, "pct": round(100 * h / tot),
             "games": [{"name": g["name"], "hours": g["hours"]} for g in sorted(members[x], key=lambda g: -g["hours"])[:5]]}
            for x, h in [kv for kv in share.most_common() if kv[0] != "Other"][:k]]


def ts_year(t):
    return datetime.fromtimestamp(t, timezone.utc).year if t else None


def build(user, c, X, vocab, year, prices=None, currency="USD"):
    """prices: {appid: {"full", "discount"}} from prices.get_prices in `currency`; without it, catalog USD prices."""
    row = {a: i for i, a in enumerate(c.appid)}
    allg = sorted(user["games"], key=lambda g: -g["hours"])
    for g in allg:
        g["year"] = ts_year(g.get("last_played") or g.get("rtime_last_played"))
        i = row.get(g["appid"])
        if i is None:  # too new/obscure for the catalog: still counts for hours, games and months
            g.update(name=g.get("name") or f"app {g['appid']}", median_h=0, top_pct=None, price=0.0, tags=[],
                     image=None, tag_share=[], genres=[])
            continue
        g["name"] = g.get("name") or c.name[i]
        g["median_h"] = round(c.median_playtime_forever[i] / 60, 1)
        g["top_pct"] = top_pct(g["hours"], g["median_h"], c.average_playtime_forever[i] / 60)
        g["price"] = float(c.price[i])
        g["tags"] = [t for t in c.tags[i] if t not in TAG_GENERIC][:3]
        g["image"] = c.header_image[i]
        top5 = sorted(c.tags[i].items(), key=lambda kv: -kv[1])[:5]
        g["tag_share"] = [[t, round(100 * v / sum(v for _, v in top5))] for t, v in top5]
        gen = c.genres[i]
        g["genres"] = [x for x in (json.loads(gen) if isinstance(gen, str) else list(gen)) if x not in ("Free to Play", "Early Access")]

    if prices is not None:
        for g in allg:
            g["price"] = prices.get(g["appid"], {}).get("full", 0.0)

    lifetime = sum(g["hours"] for g in user["games"])
    R = user.get("replay")   # Steam's own Year in Review: exact hours per game for the year
    exact = bool(R)
    if exact:
        mine = {g["appid"]: g for g in allg}
        games = [mine.get(a) or {"appid": a, "name": c.name[row[a]] if a in row else f"app {a}", "hours": 0, "median_h": 0, "top_pct": None,
                                 "price": 0.0, "tags": [], "image": c.header_image[row[a]] if a in row else None, "tag_share": [],
                                 "genres": [], "shared": True} for a in R["games"]]
        # year hours drive every list; lifetime hours stay for "Top X% of players", ghosted and the first-game screen
        games = sorted((g | {"life": g["hours"], "hours": R["games"][g["appid"]]} for g in games), key=lambda g: -g["hours"])
        has_dates = True
    else:
        has_dates = any(g["year"] for g in allg)
        games = [g for g in allg if g["year"] == year] if has_dates else allg
        P = user.get("replay_past")
        if has_dates and P:   # before Steam publishes the year: lifetime minus what earlier Replays already counted
            games = sorted((g | {"life": g["hours"], "hours": round(max(0.0, g["hours"] - P.get(g["appid"], 0)), 1)} for g in games),
                           key=lambda g: -g["hours"])
            games = [g for g in games if g["hours"] >= 0.1]
        if has_dates and not any(g["hours"] > 0 for g in games):   # nothing played this year: show the all-time version instead of an empty one
            has_dates, games = False, allg
    ranked = [g for g in games if g["hours"] > 0]              # top lists never show a game with no playtime
    total = R["hours"] if exact else sum(g["hours"] for g in games)
    played = [g for g in games if g["hours"] >= 1]

    tag_w = {}
    for g in played:
        if g["appid"] not in row:
            continue
        w = max(engagement(g["hours"], g["median_h"]), 0)
        tags = c.tags[row[g["appid"]]]
        top_votes = max(tags.values())
        for t, v in tags.items():
            if t not in TAG_GENERIC:
                tag_w[t] = tag_w.get(t, 0) + w * v / top_votes
    taste = sorted(tag_w.items(), key=lambda kv: -kv[1])[:6]
    tsum = sum(v for _, v in taste) or 1
    taste = [{"tag": t, "pct": round(100 * v / tsum)} for t, v in taste]

    feats = {"top1_share": games[0]["hours"] / total if games and total else 0,
             "unplayed_pct": sum(g["hours"] < 1 for g in games) / max(len(games), 1),
             "avg_ratio": float(np.mean([g["hours"] / g["median_h"] for g in played if g["median_h"]] or [0])),
             "tag_breadth": len(tag_w) / max(10 * len(played), 1)}
    habit = next((n, d) for n, d, rule in HABITS if rule(feats))
    match = match_character(games, tag_w, habit[0], total or 1)
    if match and match["appid"] in row:
        match["game_image"] = c.header_image[row[match["appid"]]]  # official store banner, fallback when no portrait is set

    if exact:   # hours played in each month
        months = Counter({i + 1: h for i, h in enumerate(R["months"]) if h})
    else:       # estimate: games counted in the month they were last played
        months = Counter(datetime.fromtimestamp(g["last_played"], timezone.utc).month for g in games if g.get("last_played")) if has_dates else Counter()
    life = lambda g: g.get("life", g["hours"])
    ghosted = [g for g in games if g["median_h"] and 0.5 <= life(g) < 0.3 * g["median_h"]]
    ghosted.sort(key=lambda g: life(g) / g["median_h"])

    paid = [g for g in games if not g.get("shared")]
    value = sum(g["price"] for g in paid)
    best = min((g for g in paid if g["price"] > 0 and g["hours"] >= 1), key=lambda g: g["price"] / g["hours"], default=None)

    wl = [w if isinstance(w, dict) else {"appid": w} for w in user.get("wishlist", [])]
    wl_dated = [w for w in wl if w.get("date_added")]
    oldest = min(wl_dated, key=lambda w: w["date_added"], default=None)
    wishlist = {"count": len(wl), "added_this_year": sum(ts_year(w["date_added"]) == year for w in wl_dated) if wl_dated else None,
                "oldest": {"name": c.name[row[oldest["appid"]]] if oldest["appid"] in row else None,
                           "since": datetime.fromtimestamp(oldest["date_added"], timezone.utc).strftime("%b %Y")} if oldest else None,
                "value": round(sum(prices.get(w["appid"], {}).get("full", 0) for w in wl) if prices is not None
                               else sum(float(c.price[row[w["appid"]]]) for w in wl if w["appid"] in row)),
                "on_sale": sum(prices.get(w["appid"], {}).get("discount", 0) > 0 for w in wl) if prices is not None else None}

    try:
        known = any(g["appid"] in row and g["hours"] >= 1 for g in user["games"]) or any(w["appid"] in row for w in wl)
        if not known:   # nothing to build a taste from: no picks beats random picks
            raise LookupError
        recs, _, _ = recommend(user, c, X, vocab, k=3)
        nxt = recs[["game", "because_tags"]].to_dict("records")
    except Exception:   # a library the recommender can't profile (nothing it knows): the page shows a fallback line
        nxt = []
    m = c.loc[c.name.isin([r["game"] for r in nxt]), ["name", "header_image"]]
    img = dict(zip(m.name, m.header_image))
    for r in nxt:
        r["image"] = img.get(r["game"])
    t = [x["tag"] for x in taste] + ["Gamer"] * 3
    return {
        "year": year, "exact_year": exact, "has_dates": has_dates,
        # exact: Steam's own numbers; past: lifetime minus earlier Replays (top games near exact, total a little high);
        # estimate: lifetime hours of every game played this year (total can be far too high)
        "hours_mode": "exact" if exact else "past" if has_dates and user.get("replay_past") else "estimate",
        "sessions": R and R["sessions"], "streak": R and R["streak"], "new_games": R and R["new"],
        "hours": round(total), "days": round(total / 24, 1), "episodes": round(total / 0.4), "lifetime_hours": round(lifetime),
        "n_games": len(games), "n_serious": sum(g["hours"] >= 10 for g in games), "n_shared": sum(bool(g.get("shared")) and g["price"] > 0 for g in games),   # free games, demos and playtests aren't "borrowed"
        "top3": [{k: g[k] for k in ("name", "hours", "top_pct", "tags", "tag_share", "image")} | {"share": round(100 * g["hours"] / total)} for g in ranked[:3]],
        "top5": [{k: g[k] for k in ("name", "hours", "image")} for g in ranked[:5]],
        "genres": genre_share(ranked),
        "played": [[g["name"], g["hours"], g["image"]] for g in allg],  # lets the page give hours for the first purchase of the year
        "months": [round(months.get(m, 0), 1) for m in range(1, 13)], "busiest": MONTHS[max(months, key=months.get) - 1] if months else None,
        "taste": taste,
        "character": {"match": match, "habit": habit[0], "habit_line": habit[1]},
        "currency": currency,
        "receipt": {"value": round(value), "cost_per_hour": round(value / sum(g["hours"] for g in paid), 2) if paid and sum(g["hours"] for g in paid) else None,
                    "unplayed": sum(g["hours"] < 1 for g in games),
                    "items": [{"name": g["name"], "price": round(g["price"], 2), "hours": g["hours"]}
                              for g in sorted(paid, key=lambda g: -g["price"]) if g["price"] > 0],
                    "best_value": {"name": best["name"], "per_hour": round(best["price"] / best["hours"], 2)} if best else None},
        "wishlist": wishlist,
        "ghosted": [{"name": g["name"], "hours": life(g), "median_h": g["median_h"]} for g in ghosted[:3]],
        "title": f"{t[0]} {t[1]}: The {t[2]} Chronicles",
        "next": nxt,
    }


if __name__ == "__main__":
    assert top_pct(10, 10, 20) == 50 and top_pct(1000, 10, 20) == 1 and top_pct(0, 10, 20) is None
    assert ts_year(1767225600) == 2026 and ts_year(0) is None
    gs = genre_share([{"name": "x", "hours": 3, "genres": ["A", "B"]}, {"name": "y", "hours": 1, "genres": ["A"]}, {"name": "z", "hours": 4, "genres": []}])
    assert [(x["name"], x["pct"]) for x in gs] == [("A", 31), ("B", 19)] and gs[0]["games"][0]["name"] == "x", gs   # z is unknown: in the total, not ranked
    c, X, vocab = load_catalog()
    user = json.load(open(sys.argv[1]))
    year = int(sys.argv[2]) if len(sys.argv) > 2 else datetime.now().year
    W = build(user, c, X, vocab, year)
    json.dump(W, open("data/wrapped.json", "w"), indent=1)
    print(json.dumps({k: W[k] for k in ("year", "hours", "n_games", "n_serious", "n_shared", "busiest", "character", "ghosted", "wishlist", "title")}, indent=1))
    print("-> data/wrapped.json (catalog USD prices; the site uses live local prices)")
