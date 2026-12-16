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
    out = []
    for row in re.findall(r'<tr[^>]*class="wallet_table_row[^"]*"[^>]*>(.*?)</tr>', page, re.S):
        items_html = re.search(r'<td[^>]*class="wht_items[^"]*"[^>]*>(.*?)</td>', row, re.S)
        divs = re.findall(r'<div([^>]*)>(.*?)</div>', items_html.group(1), re.S) if items_html else []
        items = [text(d) for a, d in divs if text(d)]
        refund = "wth_item_refunded" in row   # a refund is a negative line: exact even when only part of a bundle came back
        if refund:
            items = [i for i in (re.sub(r"\s*Refund$", "", i) for i in items) if i] or ["Refund"]
        elif cell(row, "wht_wallet_change").startswith("+"):
            continue   # wallet top-up: counted when it is spent (a refund to the wallet also shows as +, but is kept)
        total = money(cell(row, "wht_total"))
        if not total or not items:
            continue
        orig = money(cell(row, "wht_original_price"))
        date = cell(row, "wht_date")
        year = re.search(r"\d{4}", date)
        amt = -total[0] if refund else total[0]
        out.append({"date": date, "year": int(year.group(0)) if year else 0, "items": items, "total": amt, "sym": total[1],
                    "orig": orig[0] if orig and not refund else amt, "refund": refund, "gift": "Gift" in cell(row, "wht_type")})
    gone = {i for p in out if p["refund"] for i in p["items"]}
    for p in out:   # a purchase whose games were all refunded later: not a "first game", no savings
        p["returned"] = not p["refund"] and all(i in gone for i in p["items"])
    return out


def use_history(rows, year):
    yr = [p for p in rows if p["year"] == year]
    kept = [p for p in yr if not p["refund"] and not p["returned"]]   # still owned (or given away as a gift)
    mine = [p for p in kept if not p["gift"]]
    return {"yr": yr, "first": mine[-1] if mine else None, "sym": rows[0]["sym"] if rows else "", "all": sum(p["total"] for p in rows),
            "year": sum(p["total"] for p in yr), "yFull": sum(max(p["orig"], p["total"]) for p in kept) + sum(p["total"] for p in yr if p["refund"] or p["returned"]),
            "ySaved": sum(max(0, p["orig"] - p["total"]) for p in kept)}


if __name__ == "__main__":
    assert money("₹ 2,497") == (2497.0, "₹") and money("1.234,50€")[0] == 1234.5 and money("$0.99")[0] == 0.99
    _r = parse_history('''<tr class="wallet_table_row "><td class="wht_date">1 Jun, 2026</td><td class="wht_items "><div>A</div><div>B</div></td><td class="wht_total ">₹ 300</td><td class="wht_wallet_change"></td></tr>
<tr class="wallet_table_row "><td class="wht_date">2 Jun, 2026</td><td class="wht_items "><div>B</div><div class="wth_item_refunded">Refund</div></td><td class="wht_total ">₹ 100</td><td class="wht_wallet_change">+₹ 100</td></tr>
<tr class="wallet_table_row "><td class="wht_date">3 Jun, 2026</td><td class="wht_items "></td><td class="wht_total ">₹ 500</td><td class="wht_wallet_change">+₹ 500</td></tr>''')
    assert [p["total"] for p in _r] == [300.0, -100.0] and _r[1]["items"] == ["B"] and _r[1]["refund"], _r   # partial refund counts, top-up skipped
    _h = use_history(_r, 2026); assert _h["year"] == 200 and _h["first"]["items"] == ["A", "B"], _h
    rows = parse_history(open(sys.argv[1], encoding="utf-8", errors="replace").read())
    h = use_history(rows, int(sys.argv[2]) if len(sys.argv) > 2 else 2026)
    print(json.dumps({k: h[k] for k in ("sym", "year", "yFull", "ySaved", "all")}), f"purchases: {len(rows)} all time, {len(h['yr'])} this year")
    for p in h["yr"][::-1]:
        print(f"  {p['date']:14} {p['sym']} {p['total']:>8,.0f}  {'REFUND ' if p['refund'] else 'GIFT ' if p['gift'] else 'returned ' if p['returned'] else ''}{', '.join(p['items'])}")
