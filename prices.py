"""Today's Steam store prices in a country's currency. One request prices up to 100 games.
ponytail: in-memory cache, lost on restart and not shared between processes; move to a file/redis when there is more than one worker.
"""
import re, time
from probe import call

TTL = 24 * 3600
_cache = {}  # (cc, appid) -> (fetched_at, {"full": float, "discount": int, "currency": str} | None)


def get_prices(appids, cc):
    """-> ({appid: {"full", "discount"}}, currency code or None). Free or unavailable games are simply absent."""
    cc = cc.lower() if re.fullmatch(r"[A-Za-z]{2}", cc or "") else "us"
    now = time.time()
    todo = [a for a in dict.fromkeys(appids) if now - _cache.get((cc, a), (0,))[0] > TTL]
    for i in range(0, len(todo), 100):
        batch = todo[i:i + 100]
        st, j = call("https://store.steampowered.com/api/appdetails",
                     {"appids": ",".join(map(str, batch)), "cc": cc, "filters": "price_overview"})
        if st != 200 or not isinstance(j, dict):
            break  # Steam busy: leave the rest unpriced, caller falls back
        for a in batch:
            po = (j.get(str(a)) or {}).get("data")
            po = po.get("price_overview") if isinstance(po, dict) else None
            _cache[(cc, a)] = (now, {"full": po["initial"] / 100, "discount": po.get("discount_percent", 0),
                                     "currency": po["currency"]} if po else None)
    out = {a: _cache[(cc, a)][1] for a in appids if _cache.get((cc, a), (0, None))[1]}
    currency = next((p["currency"] for p in out.values()), None)
    return out, currency


if __name__ == "__main__":
    p, cur = get_prices([413150, 291550], "in")  # Stardew (paid), Brawlhalla (free)
    assert cur == "INR" and p[413150]["full"] > 0 and 291550 not in p, (p, cur)
    t = time.time(); get_prices([413150, 291550], "in"); assert time.time() - t < 0.05, "second call should be cached"
    print(p, cur)
