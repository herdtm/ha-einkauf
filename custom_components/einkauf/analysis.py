"""Turn stored receipts into what the sensors and the card show. Pure function, runs in the executor.

Rules
* Amounts are item amounts minus their discounts; deposits ("Pfand") are left out; cancelled receipts too.
* Category of an item: household assignment → general keyword rule → "neu" (not assigned yet).
* Ø month = mean of the last 12 full months that have receipts (the running month is not part of it).
* The group rows add up exactly to the month total.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from .categories import rules
from .categories.taxonomy import GROUPS, UNASSIGNED, group, main_code, sub_name
from .models import Receipt
from .store import item_key


@dataclass
class Account:
    """What the analysis needs to know about an account (from its config subentry)."""

    account_id: str
    provider: str
    chain: str
    person: str


def months_back(month: str, n: int) -> list[str]:
    """['2026-11', '2026-10', …] newest first."""
    y, m = int(month[:4]), int(month[5:7])
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def classify(provider: str, key: str, name: str, assignments: dict[tuple[str, str], str]) -> tuple[str, str]:
    """(code, source) – source is 'household', 'rule' or 'none'."""
    code = assignments.get((provider, key))
    if code:
        return code, "household"
    code = rules.match(name)
    if code:
        return code, "rule"
    return UNASSIGNED.code, "none"


def analyse(receipts: list[Receipt], accounts: dict[str, Account], assignments: dict[tuple[str, str], str],
            today: date, lang: str = "de", month: str | None = None, person: str | None = None,
            top_items: int = 60, last_receipts: int = 8, logos: dict[str, str] | None = None) -> dict:
    """Everything for one month (default: the running one), optionally for one person only."""
    only_month = month is not None
    month = month or today.strftime("%Y-%m")
    year = month[:4]
    logos = logos or {}
    persons = sorted({a.person for a in accounts.values()})
    per_month: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))      # month → code → €
    chains_month: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))   # month → chain → €
    persons_month: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))  # month → person → €
    month_items: dict[str, dict] = defaultdict(lambda: {"euro": 0.0, "count": 0, "code": None})
    unassigned: dict[tuple[str, str], dict] = {}
    rows: list[dict] = []
    open_euro = 0.0
    for r in receipts:
        acc = accounts.get(r.account or "")
        if r.cancelled or acc is None:
            continue
        m = (r.date or "")[:7]
        receipt_net = 0.0
        for item in r.items:
            if item.kind == "deposit":
                continue
            euro = item.net
            persons_month[m][acc.person] += euro
            if person and acc.person != person:
                continue
            key = item_key(item)
            code, source = classify(r.provider, key, item.name, assignments)
            if source == "none":
                open_euro += euro
                u = unassigned.setdefault((r.provider, key), {"provider": r.provider, "key": key, "name": item.name,
                                                              "chain": acc.chain, "euro": 0.0, "count": 0})
                u["euro"] += euro
                u["count"] += 1
            per_month[m][code] += euro
            chains_month[m][acc.chain] += euro
            receipt_net += euro
            if m == month:
                a = month_items[item.name]
                a["euro"] += euro
                a["count"] += 1
                a["code"] = code
        if person and acc.person != person:
            continue
        rows.append({"date": r.date, "chain": acc.chain, "provider": r.provider, "person": acc.person,
                     "total": r.total, "store": r.store_name, "items": len(r.items), "net": round(receipt_net, 2),
                     "saved": r.saved, "logo": logos.get(acc.chain)})

    def mains(values: dict[str, float]) -> dict[str, float]:
        out: dict[str, float] = defaultdict(float)
        for code, euro in values.items():
            out[main_code(code)] += euro
        return out

    past = months_back(month, 13)[1:]                       # 12 full months before the shown one
    with_data = [m for m in past if per_month.get(m)] or past
    avg_main: dict[str, float] = defaultdict(float)
    for m in with_data:
        for h, euro in mains(per_month[m]).items():
            avg_main[h] += euro / len(with_data)
    current = per_month.get(month, {})
    current_main = mains(current)
    groups = []
    for h in sorted(set(current_main) | set(avg_main), key=lambda h: -current_main.get(h, 0)):
        g = group(h)
        subs = [{"code": f"{h}.{s}", "name": sub_name(f"{h}.{s}", lang), "euro": round(current[f"{h}.{s}"], 2)}
                for s in (GROUPS[h].subs if h in GROUPS else {}) if current.get(f"{h}.{s}")]
        if subs and current.get(h):
            subs.append({"code": h, "name": "ohne Untergruppe" if lang.startswith("de") else "no sub-group",
                         "euro": round(current[h], 2)})
        groups.append({"code": h, "name": g.name(lang), "color": g.color, "icon": g.icon,
                       "euro": round(current_main.get(h, 0), 2), "average": round(avg_main.get(h, 0), 2),
                       "subs": subs})
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in rows:
        counts[(row["date"] or "")[:7]][row["chain"]] += 1
    history = [{"month": m, "euro": round(sum(per_month.get(m, {}).values()), 2),
                "groups": {h: round(e, 2) for h, e in mains(per_month.get(m, {})).items()},
                "chains": {k: round(v, 2) for k, v in chains_month.get(m, {}).items()},
                "persons": {k: round(v, 2) for k, v in persons_month.get(m, {}).items()},
                "receipts": sum(counts.get(m, {}).values())}
               for m in reversed(months_back(month, 12))]
    twelve = set(months_back(month, 12))
    stores: dict[str, dict] = {}
    for row in rows:
        m = (row["date"] or "")[:7]
        s = stores.setdefault(row["chain"], {"chain": row["chain"], "logo": logos.get(row["chain"]), "month": 0.0,
                                             "year": 0.0, "twelve": 0.0, "receipts_year": 0, "receipts_twelve": 0,
                                             "total": 0.0, "receipts_total": 0, "saved_year": 0.0, "branches": {},
                                             "persons": defaultdict(float)})
        e = row["net"]
        s["total"] += e
        s["receipts_total"] += 1
        if m == month:
            s["month"] += e
        if m[:4] == year and m <= month:
            s["year"] += e
            s["receipts_year"] += 1
            s["saved_year"] += row.get("saved") or 0
            s["persons"][row["person"]] += e
            b = s["branches"].setdefault(row["store"] or "?", {"name": row["store"] or "?", "year": 0.0, "receipts": 0})
            b["year"] += e
            b["receipts"] += 1
        if m in twelve:
            s["twelve"] += e
            s["receipts_twelve"] += 1
    store_list = []
    for s in sorted(stores.values(), key=lambda x: -x["twelve"]):
        store_list.append({
            **{k: round(v, 2) if isinstance(v, float) else v for k, v in s.items()
               if k not in ("branches", "persons")},
            "per_receipt": round(s["twelve"] / s["receipts_twelve"], 2) if s["receipts_twelve"] else None,
            "persons": {p: round(v, 2) for p, v in sorted(s["persons"].items(), key=lambda x: -x[1])},
            "branches": sorted(({"name": b["name"], "year": round(b["year"], 2), "receipts": b["receipts"]}
                                for b in s["branches"].values()), key=lambda b: -b["year"]),
        })

    def total(ms) -> float:
        return round(sum(sum(per_month[m].values()) for m in ms if m in per_month), 2)

    prev_year = str(int(year) - 1)
    to_month = month[5:7]
    rows.sort(key=lambda b: b["date"] or "", reverse=True)
    month_rows = [b for b in rows if (b["date"] or "").startswith(month)]
    names = {h: g.name(lang) for h, g in GROUPS.items()} | {UNASSIGNED.code: UNASSIGNED.name(lang)}
    return {
        "month": month,
        "person": person,
        "persons": persons,
        "total": round(sum(current.values()), 2),
        "previous_month": total([past[0]]),
        "average": round(sum(sum(per_month[m].values()) for m in with_data) / len(with_data), 2),
        "year": total([m for m in per_month if m.startswith(year) and m <= month]),
        "previous_year_to_month": total([m for m in per_month if m.startswith(prev_year) and m[5:7] <= to_month]),
        "previous_year": total([m for m in per_month if m.startswith(prev_year)]),
        "chains": {k: round(v, 2) for k, v in sorted(chains_month.get(month, {}).items(), key=lambda x: -x[1])},
        "groups": groups,
        "history": history,
        "items": [{"name": n, "euro": round(a["euro"], 2), "count": a["count"], "code": main_code(a["code"] or "?"),
                   "group": names.get(main_code(a["code"] or "?"), names["?"])}
                  for n, a in sorted(month_items.items(), key=lambda x: -x[1]["euro"])[:top_items]],
        "receipts": month_rows if only_month else rows[:last_receipts],
        "stores": store_list,
        "last_purchase": rows[0]["date"] if rows else None,
        "unassigned": round(open_euro, 2),
        "unassigned_items": sorted(({**u, "euro": round(u["euro"], 2)} for u in unassigned.values()),
                                   key=lambda u: -u["euro"])[:40],
    }
