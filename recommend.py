"""R0: content-based game recommender.

Game vector  = its Steam user tags, weighted by votes (normalised per game) x IDF (generic tags count less).
User profile = sum of owned-game vectors weighted by engagement = log1p(your hours / game's median hours),
               barely-played games pull slightly negative, wishlist games add a small positive pull.
Score        = cosine(profile, game) x sqrt(positive review ratio), then MMR re-rank for variety.

Usage: python recommend.py data/users/<steamid>.json      (from fetch_user.py)
"""
import json, re, sys
import numpy as np
import pandas as pd
import os, pickle

MIN_REVIEWS, MIN_POS_RATIO = 500, 0.70  # ponytail: hard quality gate; hides good niche games, tune later
WISHLIST_W, DROPPED_W = 0.3, -0.3


PACKED = "data/runtime.pkl"


def pack():
    """Build once on a big machine, load small on the host:  .venv/bin/python -c "import recommend; recommend.pack()"
    Re-run after rebuilding the catalog. ponytail: pickle ties the file to the pinned pandas/scipy versions."""
    if os.path.exists(PACKED):
        os.remove(PACKED)
    c, X, vocab = load_catalog()
    c = c.drop(columns=["release_date", "estimated_owners", "short_description"])
    pickle.dump((c, X.astype(np.float32), vocab), open(PACKED, "wb"), protocol=5)


def load_catalog(path="data/catalog.parquet"):
    if os.path.exists(PACKED):
        return pickle.load(open(PACKED, "rb"))   # our own file, built by pack()
    from sklearn.feature_extraction import DictVectorizer   # only needed to build, so the host can skip scikit-learn
    from sklearn.preprocessing import normalize
    c = pd.read_parquet(path)
    c["tags"] = c["tags"].map(json.loads)
    c["n_reviews"] = c.positive + c.negative
    c["pos_ratio"] = c.positive / c.n_reviews.clip(lower=1)
    c = c[c.tags.map(bool)].reset_index(drop=True)
    # per-game: votes / top tag votes, so a 300-vote indie and a 8000-vote hit are comparable
    dv = DictVectorizer()
    X = dv.fit_transform([{t: v / max(tags.values()) for t, v in tags.items()} for tags in c.tags])
    idf = np.log(X.shape[0] / (1 + (X > 0).sum(axis=0).A1))
    X = normalize(X.multiply(idf).tocsr())
    return c, X, np.array(dv.get_feature_names_out())


STOP = {"the", "a", "an", "of", "and", "&", "-", ":"}


def franchise(name):
    """'The Binding of Isaac: Rebirth' -> 'binding isaac'; 'Red Dead Online' -> 'red dead'."""
    words = [w for w in re.sub(r"[^a-z0-9 ]", " ", name.lower()).split() if w not in STOP]
    return " ".join(words[:2])


def engagement(hours, median_h):
    if hours < 1 or (median_h > 0 and hours < 0.1 * median_h):
        return DROPPED_W
    return float(np.log1p(hours / max(median_h, 1)))


def recommend(user, c, X, vocab, k=10, mmr_lambda=0.7):
    row = {a: i for i, a in enumerate(c.appid)}
    weights = {}
    for g in user["games"]:
        if g["appid"] in row:
            weights[row[g["appid"]]] = engagement(g["hours"], c.median_playtime_forever[row[g["appid"]]] / 60)
    wish_ids = [w["appid"] if isinstance(w, dict) else w for w in user.get("wishlist", [])]
    for a in wish_ids:
        if a in row:
            weights.setdefault(row[a], WISHLIST_W)
    idx = list(weights)
    profile = np.asarray(X[idx].T @ np.array([weights[i] for i in idx])).ravel()
    profile = profile / (np.linalg.norm(profile) or 1)

    sim = X @ profile
    score = sim * np.sqrt(c.pos_ratio.values)
    owned = {row[g["appid"]] for g in user["games"] if g["appid"] in row}
    wish = {row[a] for a in wish_ids if a in row}
    ok = (c.n_reviews.values >= MIN_REVIEWS) & (c.pos_ratio.values >= MIN_POS_RATIO)
    ok[list(owned | wish)] = False
    owned_fr = {franchise(c.name[i]) for i in owned}
    ok &= ~c.name.map(franchise).isin(owned_fr).values  # no sequels/spin-offs of owned games
    vr_only = c.categories.map(lambda cs: "VR Only" in cs).values
    if not any(vr_only[i] for i in owned):
        ok &= ~vr_only

    # MMR: trade relevance against similarity to already-picked games
    pool = list(np.argsort(-np.where(ok, score, -1))[:200])
    picks = []
    while pool and len(picks) < k:
        def mmr(i):
            div = max((X[i].multiply(X[j]).sum() for j in picks), default=0)
            return mmr_lambda * score[i] - (1 - mmr_lambda) * div
        best = max(pool, key=mmr)
        picks.append(best)
        pool.remove(best)

    def why(i):
        contrib = X[i].toarray()[0] * profile
        tags = vocab[np.argsort(-contrib)[:3]]
        like = max((j for j in idx if weights[j] > 0), key=lambda j: X[i].multiply(X[j]).sum(), default=None)
        return ", ".join(tags), (c.name[like] if like is not None else "")

    recs = pd.DataFrame([{"game": c.name[i], "score": round(score[i], 3), "because_tags": why(i)[0],
                          "like": why(i)[1], "pos%": round(100 * c.pos_ratio[i])} for i in picks])
    wl = pd.DataFrame([{"game": c.name[i], "fit": round(score[i], 3)} for i in wish], columns=["game", "fit"])
    wl = wl.sort_values("fit", ascending=False)
    top_tags = vocab[np.argsort(-profile)[:8]]
    return recs, wl, list(top_tags)


if __name__ == "__main__":
    assert franchise("The Binding of Isaac: Rebirth") == franchise("The Binding of Isaac") == "binding isaac"
    assert franchise("Red Dead Online") == franchise("Red Dead Redemption 2")
    assert franchise("Monster Hunter: World") != franchise("Monster Train")
    c, X, vocab = load_catalog()
    user = json.load(open(sys.argv[1]))
    recs, wl, tags = recommend(user, c, X, vocab)
    assert not set(recs.game) & {g["name"] for g in user["games"]}, "recommended an owned game"
    print("Your taste:", ", ".join(tags), "\n")
    print(recs.to_string(index=False))
    if len(wl):
        print("\nWishlist, best fit first:\n" + wl.head(10).to_string(index=False))
