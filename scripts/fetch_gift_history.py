"""Build a small, minimised donor gift-history file from the KDD Cup 1998 data.

Source: Parsa, I. (1998). KDD Cup 1998 [Dataset]. UCI Machine Learning
Repository. https://doi.org/10.24432/C5401H  (CC BY 4.0)

The original holds real mailing history of a national veterans organisation with
names already removed. It still carries age, income, postcode, religion-related
and neighbourhood fields. None of those are read here. What is kept:
  gift month and amount, number of appeals received, major-donor code.
Record numbers are replaced with new ones in shuffled order.

Run where the UCI archive is reachable:  python scripts/fetch_gift_history.py
"""
from __future__ import annotations

import csv
import io
import json
import random
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "demo"
URLS = [
    "https://archive.ics.uci.edu/static/public/129/kdd+cup+1998+data.zip",
    "https://kdd.ics.uci.edu/databases/kddcup98/epsilon_mirror/cup98lrn.zip",
]
GIFTS = range(3, 25)
KEEP = ["MDMAUD", "NUMPROM", "NGIFTALL", "RAMNTALL", "FISTDATE", "LASTDATE"]
MAJOR, OTHER, SEED = 120, 280, 1998


def open_csv() -> io.TextIOBase:
    for url in URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "prospect-map research"})
            blob = urllib.request.urlopen(req, timeout=180).read()
            print("downloaded", url, len(blob))
        except Exception as exc:                       # try the mirror
            print("failed", url, exc)
            continue
        z = zipfile.ZipFile(io.BytesIO(blob))
        names = z.namelist()
        inner = next((n for n in names if n.lower().endswith("cup98lrn.zip")), None)
        if inner:
            z = zipfile.ZipFile(io.BytesIO(z.read(inner)))
            names = z.namelist()
        text = next(n for n in names if n.lower().endswith("cup98lrn.txt"))
        return io.TextIOWrapper(z.open(text), encoding="latin-1")
    raise SystemExit("no source reachable")


def month(code: str) -> str | None:
    """YYMM -> YYYY-MM"""
    code = code.strip()
    if not code.isdigit() or len(code) != 4 or not 1 <= int(code[2:]) <= 12:
        return None
    return f"19{code[:2]}-{code[2:]}"


def main() -> None:
    major, other = [], []
    profile = Counter()
    for row in csv.DictReader(open_csv()):
        gifts, problems = [], []
        for n in GIFTS:
            amount, when = row[f"RAMNT_{n}"].strip(), row[f"RDATE_{n}"].strip()
            if not amount and not when:
                continue
            m = month(when)
            if not m:
                problems.append("gift_without_valid_date"); continue
            if not amount:
                problems.append("date_without_amount"); continue
            gifts.append([m, round(float(amount), 2)])
        rec = {k: row[k].strip() for k in KEEP}
        is_major = rec["MDMAUD"] not in ("XXXX", "")
        life = float(rec["RAMNTALL"] or 0)
        listed = sum(g[1] for g in gifts)
        if listed > life + 0.01:
            problems.append("listed_gifts_exceed_lifetime_total")
        if int(rec["NGIFTALL"] or 0) > len(gifts):
            problems.append("lifetime_count_exceeds_listed_gifts")
        if not month(rec["FISTDATE"]):
            problems.append("first_gift_date_missing")
        if len({g[0] for g in gifts}) < len(gifts):
            problems.append("several_gifts_same_month")
        profile["records"] += 1
        profile["major_donor_code"] += is_major
        profile.update(set(problems))
        (major if is_major else other).append({
            "gifts": sorted(gifts), "appeals_received": int(rec["NUMPROM"] or 0),
            "lifetime_gifts": int(rec["NGIFTALL"] or 0), "lifetime_usd": life,
            "first_gift": month(rec["FISTDATE"]), "last_gift": month(rec["LASTDATE"]),
            "major_code": rec["MDMAUD"] if is_major else None, "problems": sorted(set(problems))})
    rng = random.Random(SEED)
    sample = rng.sample(major, min(MAJOR, len(major))) + rng.sample(other, OTHER)
    rng.shuffle(sample)
    for i, s in enumerate(sample, 1):
        s["record"] = f"R{i:04d}"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "gift_history.json").write_text(json.dumps({
        "source": "Parsa, I. (1998). KDD Cup 1998. UCI ML Repository. doi:10.24432/C5401H",
        "licence": "CC BY 4.0", "fields_kept": ["gift month", "gift amount"] + KEEP,
        "profile_of_full_file": dict(profile), "sample": sample}, indent=0) + "\n")
    print(json.dumps(dict(profile), indent=1))


if __name__ == "__main__":
    main()
