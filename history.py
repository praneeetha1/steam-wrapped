"""Read a saved Steam Purchase History page the same way the site does (site.html parseHistory/useHistory), in Python.
Run: .venv/bin/python history.py <saved page.html> [year]   -> prints the year's receipt numbers; names, dates and amounts only.
Payment methods on the page are never read or printed.
"""
import html, json, re, sys

TAG = re.compile(r"<[^>]+>")
text = lambda s: re.sub(r"\s+", " ", html.unescape(TAG.sub("", s))).strip()


def cell(row, cls):
    m = re.search(rf'<(td|span|div)[^>]*class="{cls}[^"]*"[^>]*>(.*?)</\1>', row, re.S)   # the page puts class after other attributes
    return text(m.group(2)) if m else ""


def money(t):
    m = re.search(r"\d[\d.,\s]*\d|\d", t)
    if not m:
        return None
    n = re.sub(r"\s", "", m.group(0))
    dec = re.search(r"[.,]\d{2}$", n)
    n = (n[:-3].replace(".", "").replace(",", "") + "." + n[-2:]) if dec else n.replace(".", "").replace(",", "")
    return float(n), t.replace(m.group(0), "").replace("-", "").replace("+", "").strip()


def parse_history(page):
    refunded, out = set(), []
    for row in re.findall(r'<tr[^>]*class="wallet_table_row[^"]*"[^>]*>(.*?)</tr>', page, re.S):
        items_html = re.search(r'<td[^>]*class="wht_items[^"]*"[^>]*>(.*?)</td>', row, re.S)
        divs = re.findall(r'<div([^>]*)>(.*?)</div>', items_html.group(1), re.S) if items_html else []
        items = [text(d) for a, d in divs if "refunded" not in a and text(d)]
        if "wth_item_refunded" in row:
            refunded.update(items)
            continue
        if cell(row, "wht_wallet_change").startswith("+"):
            continue   # wallet top-up: counted when it is spent
        total = money(cell(row, "wht_total"))
        if not total or not items:
            continue
        orig = money(cell(row, "wht_original_price"))
        date = cell(row, "wht_date")
        year = re.search(r"\d{4}", date)
        out.append({"date": date, "year": int(year.group(0)) if year else 0, "items": items, "total": total[0], "sym": total[1],
                    "orig": orig[0] if orig else total[0]})
    return [p for p in out if not all(i in refunded for i in p["items"])]


def use_history(rows, year):
    yr = [p for p in rows if p["year"] == year]
    return {"yr": yr, "first": yr[-1] if yr else None, "sym": rows[0]["sym"] if rows else "", "all": sum(p["total"] for p in rows),
            "year": sum(p["total"] for p in yr), "yFull": sum(max(p["orig"], p["total"]) for p in yr),
            "ySaved": sum(max(0, p["orig"] - p["total"]) for p in yr)}


if __name__ == "__main__":
    assert money("₹ 2,497") == (2497.0, "₹") and money("1.234,50€")[0] == 1234.5 and money("$0.99")[0] == 0.99
    rows = parse_history(open(sys.argv[1], encoding="utf-8", errors="replace").read())
    h = use_history(rows, int(sys.argv[2]) if len(sys.argv) > 2 else 2026)
    print(json.dumps({k: h[k] for k in ("sym", "year", "yFull", "ySaved", "all")}), f"purchases: {len(rows)} all time, {len(h['yr'])} this year")
    for p in h["yr"][::-1]:
        print(f"  {p['date']:14} {p['sym']} {p['total']:>8,.0f}  {', '.join(p['items'])}")
