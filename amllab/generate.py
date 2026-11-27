"""Generate SYNTHETIC payment data for an EFT reporting control exercise (no real clients or transactions).

Two source systems that describe the same thing differently, plus the downstream "EFT feed":
  pay_a_wires.csv      SWIFT MT103-style wire payments (payments system A)
  cust_b_cash.json     custody cash movements (custody system B, different field names)
  eft_feed.csv         the extract the reporting process actually uses (silently misses one sub-ledger)
  listed_persons.csv   fictional listed persons/entities for screening
"""
import csv, json, random, datetime as dt
from pathlib import Path

COUNTRIES = ["CA", "US", "GB", "DE", "FR", "JP", "SG", "HK", "AU", "CH", "IE", "LU"]
FX = {"CAD": 1.0, "USD": 1.38, "EUR": 1.50, "GBP": 1.75, "JPY": 0.0093, "CHF": 1.58}
CCY_BY_COUNTRY = {"CA": "CAD", "US": "USD", "GB": "GBP", "DE": "EUR", "FR": "EUR", "IE": "EUR", "LU": "EUR",
                  "JP": "JPY", "CH": "CHF", "SG": "USD", "HK": "USD", "AU": "USD"}
FUNDS = [f"{a} {b} Fund {n:02d}" for a in ("Maple", "Northern", "Lakeshore", "Granite", "Harbour")
         for b in ("Pension", "Endowment", "Income") for n in (1, 2)]
COUNTERPARTIES = ["Atlas Securities Ltd", "Rhine Custody AG", "Thames Capital plc", "Pacific Rim Holdings",
                  "Alpine Asset Partners", "Lumiere Gestion SA", "Harbourview Trading", "Kestrel Global LLC"]
LISTED = [("Viktor Oranov", "person"), ("Blackwater Shell Trading Co", "entity"), ("Selene Marchetti", "person")]


def bic(rnd):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return "".join(rnd.choice(letters) for _ in range(4)) + rnd.choice(["US", "GB", "DE", "CA", "SG"]) + "2X" + rnd.choice(["", "XXX"])


def wd(start, n):
    """n-th working day from start (Mon-Fri)."""
    d = start
    while n:
        d += dt.timedelta(1)
        if d.weekday() < 5:
            n -= 1
    return d


def generate(out_dir="sample_data", seed=11):
    rnd = random.Random(seed)
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    start = dt.date(2026, 10, 1)
    days = [d for d in (start + dt.timedelta(i) for i in range(31)) if d.weekday() < 5]

    def txn(ref, day, hour, direction, amt, ccy, client, cpty, cpty_country):
        ordering = (client, "100 King St W, Toronto ON", "CA") if direction == "OUT" else (cpty, f"{rnd.randint(1,99)} Market St", cpty_country)
        benef = (cpty, f"{rnd.randint(1,99)} Harbour Rd", cpty_country) if direction == "OUT" else (client, "100 King St W, Toronto ON", "CA")
        return dict(ref=ref, value_ts=f"{day.isoformat()}T{hour:02d}:{rnd.randint(0,59):02d}", direction=direction,
                    amount=f"{amt:.2f}", currency=ccy,
                    ordering_name=ordering[0], ordering_address=ordering[1], ordering_country=ordering[2],
                    beneficiary_name=benef[0], beneficiary_address=benef[1], beneficiary_country=benef[2],
                    ordering_bic=bic(rnd), beneficiary_bic=bic(rnd))

    a_rows, b_rows, n = [], [], 0
    for day in days:
        for _ in range(rnd.randint(32, 44)):
            n += 1
            country = rnd.choice(COUNTRIES)
            ccy = CCY_BY_COUNTRY[country]
            cad = rnd.choice([rnd.uniform(500, 9000), rnd.uniform(10000, 2_500_000), rnd.uniform(10000, 400_000)])
            to_a = rnd.random() < 0.7
            t = txn(f"{'PA' if to_a else 'CB'}{n:06d}", day, rnd.randint(8, 17), rnd.choice(["IN", "OUT"]), cad / FX[ccy], ccy,
                    rnd.choice(FUNDS), rnd.choice(COUNTERPARTIES), country)
            (a_rows if to_a else b_rows).append(t)

    # 24-hour rule and structuring pattern: one client sends 3 x ~9,500 CAD to the same place within 24 hours
    d0 = days[8]
    for i, (dd, h) in enumerate([(d0, 10), (d0, 15), (wd(d0, 1), 9)]):
        a_rows.append(txn(f"PA9{i:05d}", dd, h, "OUT", rnd.uniform(9300, 9900), "CAD", "Granite Income Fund 02",
                          "Kestrel Global LLC", "US"))
    # Pass-through pattern: money in, then almost the same amount out within 48 hours
    d1 = days[14]
    a_rows.append(txn("PA990010", d1, 11, "IN", 742_000 / 1.38, "USD", "Harbour Endowment Fund 01", "Pacific Rim Holdings", "HK"))
    a_rows.append(txn("PA990011", wd(d1, 1), 14, "OUT", 735_500 / 1.38, "USD", "Harbour Endowment Fund 01", "Alpine Asset Partners", "CH"))
    # Listed-person payments (names written differently from the list)
    a_rows.append(txn("PA990020", days[5], 13, "IN", 54_000 / 1.75, "GBP", "Maple Pension Fund 01", "ORANOV, Viktor", "GB"))
    b_rows.append(txn("CB990021", days[11], 10, "OUT", 210_000 / 1.38, "USD", "Northern Income Fund 02", "Blackwater Shell Trading Co.", "SG"))

    # Data-quality defects that cause regulator rejections (some fixable automatically, some not)
    defects = [("ordering_country", "Canada"), ("beneficiary_country", "United States"), ("beneficiary_country", "u.k."),
               ("value_ts", None), ("amount", None), ("beneficiary_bic", None),
               ("beneficiary_name", ""), ("ordering_address", ""), ("beneficiary_address", "")]
    pool = [r for r in a_rows + b_rows if not r["ref"].startswith(("PA99", "CB99"))]
    for i, r in enumerate(rnd.sample(pool, 63)):
        field, val = defects[i % len(defects)]
        if field == "value_ts":
            d = r["value_ts"][:10]; val = f"{d[8:10]}/{d[5:7]}/{d[0:4]}" + r["value_ts"][10:]
        elif field == "amount":
            val = f"{float(r['amount']):,.2f}"
        elif field == "beneficiary_bic":
            val = " " + r["beneficiary_bic"].lower() + " "
        r[field] = val
    dup = dict(rnd.choice(pool)); a_rows.append(dup)   # duplicate submission of the same wire

    fields = list(a_rows[0])
    with open(out / "pay_a_wires.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(a_rows)

    # Custody system B uses different field names (integration mapping needed)
    rename = {"ref": "txn_id", "value_ts": "settle_time", "direction": "dr_cr", "amount": "amt", "currency": "ccy",
              "ordering_name": "remitter", "ordering_address": "remitter_addr", "ordering_country": "remitter_ctry",
              "beneficiary_name": "payee", "beneficiary_address": "payee_addr", "beneficiary_country": "payee_ctry",
              "ordering_bic": "remitter_bank", "beneficiary_bic": "payee_bank"}
    for i, r in enumerate(b_rows):
        r["subledger"] = "FX" if i % 6 == 0 else "CASH"
    with open(out / "cust_b_cash.json", "w") as f:
        json.dump([{rename.get(k, k): (("CR" if v == "IN" else "DR") if k == "direction" else v) for k, v in r.items()}
                   for r in b_rows], f, indent=1)

    # The existing EFT feed: built upstream from both systems but MISSES custody sub-ledger "FX"
    feed = a_rows + [r for r in b_rows if r["subledger"] != "FX"]
    with open(out / "eft_feed.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields + ["source"], extrasaction="ignore")
        w.writeheader()
        for r in feed:
            w.writerow({**r, "source": "PAY-A" if r["ref"].startswith("PA") else "CUST-B"})

    with open(out / "listed_persons.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["name", "type"]); w.writerows(LISTED)
    return out


if __name__ == "__main__":
    print("Synthetic data written to", generate())
