"""EFT reporting controls: reconcile -> de-duplicate -> validate -> auto-correct -> reportability -> STR indicators -> screening.

Rules are a SIMPLIFIED model of large-value EFT reporting for practice purposes; they are not the official
FINTRAC report schema or validation rules.
"""
import csv, json, re, datetime as dt
from collections import defaultdict
from pathlib import Path
from .generate import FX, COUNTRIES, wd

THRESHOLD_CAD = 10_000
REPORT_DAYS = 5                       # working days after the transaction to submit the report
B_FIELDS = {"txn_id": "ref", "settle_time": "value_ts", "dr_cr": "direction", "amt": "amount", "ccy": "currency",
            "remitter": "ordering_name", "remitter_addr": "ordering_address", "remitter_ctry": "ordering_country",
            "payee": "beneficiary_name", "payee_addr": "beneficiary_address", "payee_ctry": "beneficiary_country",
            "remitter_bank": "ordering_bic", "payee_bank": "beneficiary_bic"}
COUNTRY_FIX = {"canada": "CA", "united states": "US", "usa": "US", "u.k.": "GB", "uk": "GB", "united kingdom": "GB"}
BIC_RE = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")
REASONS = {
    "R01": "Ordering client name missing", "R02": "Beneficiary name missing", "R03": "Invalid country code",
    "R04": "Address missing", "R05": "Invalid date/time format", "R06": "Invalid amount format",
    "R07": "Invalid BIC format", "R08": "Duplicate transaction reference",
}
MANUAL = {"R01", "R02", "R04"}        # need information from the business; cannot be fixed by rules


# ---------- load and reconcile ----------
def load_sources(data):
    data = Path(data)
    a = [dict(r, source="PAY-A") for r in csv.DictReader(open(data / "pay_a_wires.csv"))]
    b = []
    for r in json.load(open(data / "cust_b_cash.json")):
        m = {B_FIELDS.get(k, k): v for k, v in r.items()}
        m["direction"] = "IN" if m["direction"] == "CR" else "OUT"
        m["source"] = "CUST-B"
        b.append(m)
    feed = list(csv.DictReader(open(data / "eft_feed.csv")))
    return a, b, feed


def reconcile(a, b, feed):
    """Completeness control: every EFT in a source system must appear in the reporting feed."""
    in_feed = {r["ref"] for r in feed}
    missing = [r for r in a + b if r["ref"] not in in_feed]
    by_cause = defaultdict(int)
    for r in missing:
        by_cause[f"{r['source']} / sub-ledger {r.get('subledger', 'n/a')}"] += 1
    source_refs = {r["ref"] for r in a + b}
    return dict(source_count=len(source_refs), feed_count=len(in_feed & source_refs),
                completeness_pct=round(100 * len(in_feed & source_refs) / len(source_refs), 2),
                missing=missing, missing_by_cause=dict(by_cause))


# ---------- validation and correction ----------
def validate(r, seen):
    errs = []
    if not r["ordering_name"].strip(): errs.append("R01")
    if not r["beneficiary_name"].strip(): errs.append("R02")
    if r["ordering_country"] not in COUNTRIES or r["beneficiary_country"] not in COUNTRIES: errs.append("R03")
    if not r["ordering_address"].strip() or not r["beneficiary_address"].strip(): errs.append("R04")
    try:
        dt.datetime.fromisoformat(r["value_ts"])
    except ValueError:
        errs.append("R05")
    try:
        if float(r["amount"]) <= 0: errs.append("R06")
    except ValueError:
        errs.append("R06")
    if not (BIC_RE.match(r["ordering_bic"]) and BIC_RE.match(r["beneficiary_bic"])): errs.append("R07")
    if r["ref"] in seen: errs.append("R08")
    return errs


def autocorrect(r):
    """Deterministic fixes for formatting problems. Returns (fixed_row, list_of_changes)."""
    f, changes = dict(r), []
    for k in ("ordering_country", "beneficiary_country"):
        v = f[k].strip()
        new = COUNTRY_FIX.get(v.lower(), v.upper())
        if new != f[k]:
            changes.append(f"{k}: '{f[k]}' -> '{new}'"); f[k] = new
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})(T.*)$", f["value_ts"])
    if m:
        new = f"{m.group(3)}-{m.group(2)}-{m.group(1)}{m.group(4)}"
        changes.append(f"value_ts: '{f['value_ts']}' -> '{new}'"); f["value_ts"] = new
    if "," in f["amount"]:
        new = f["amount"].replace(",", "")
        changes.append(f"amount: '{f['amount']}' -> '{new}'"); f["amount"] = new
    for k in ("ordering_bic", "beneficiary_bic"):
        new = f[k].strip().upper()
        if new != f[k]:
            changes.append(f"{k}: '{f[k]}' -> '{new}'"); f[k] = new
    return f, changes


def cad(r):
    return float(r["amount"]) * FX[r["currency"]]


def party(r):
    return r["ordering_name"] if r["direction"] == "OUT" else r["beneficiary_name"]


def ts(r):
    return dt.datetime.fromisoformat(r["value_ts"])


# ---------- reportability ----------
def reportable(rows):
    """International EFTs of 10,000 CAD or more, plus smaller EFTs that total 10,000+ within 24 hours (24-hour rule)."""
    out = {}
    for r in rows:
        intl = r["ordering_country"] != "CA" or r["beneficiary_country"] != "CA"
        if intl and cad(r) >= THRESHOLD_CAD:
            out[r["ref"]] = "single >= 10,000"
    small = defaultdict(list)
    for r in rows:
        intl = r["ordering_country"] != "CA" or r["beneficiary_country"] != "CA"
        if intl and cad(r) < THRESHOLD_CAD:
            small[(party(r), r["direction"])].append(r)
    for grp in small.values():
        grp.sort(key=ts)
        for i, r in enumerate(grp):
            window = [x for x in grp[i:] if ts(x) - ts(r) <= dt.timedelta(hours=24)]
            if len(window) > 1 and sum(cad(x) for x in window) >= THRESHOLD_CAD:
                for x in window:
                    out.setdefault(x["ref"], "24-hour rule aggregate")
    return out


# ---------- suspicious-transaction indicators (for analyst investigation, not automatic reporting) ----------
def str_indicators(rows):
    flags = []
    by_party = defaultdict(list)
    for r in rows:
        by_party[(party(r), r["direction"])].append(r)
    for (p, d), grp in by_party.items():
        near = sorted([r for r in grp if 9000 <= cad(r) < THRESHOLD_CAD], key=ts)
        for i, r in enumerate(near):
            window = [x for x in near[i:] if ts(x) - ts(r) <= dt.timedelta(hours=24)]
            if len(window) >= 2:
                flags.append(dict(indicator="Possible structuring: repeated amounts just below 10,000 CAD within 24h",
                                  party=p, refs=[x["ref"] for x in window], total_cad=round(sum(cad(x) for x in window), 2)))
                break
    ins = defaultdict(list)
    for r in rows:
        if r["direction"] == "IN" and cad(r) >= 100_000:
            ins[r["beneficiary_name"]].append(r)
    for r in rows:
        if r["direction"] == "OUT" and cad(r) >= 100_000:
            for i in ins.get(r["ordering_name"], []):
                gap = ts(r) - ts(i)
                if dt.timedelta(0) < gap <= dt.timedelta(hours=48) and abs(cad(r) - cad(i)) / cad(i) <= 0.02:
                    flags.append(dict(indicator="Rapid pass-through: funds received and sent out (within 2%) in 48h",
                                      party=r["ordering_name"], refs=[i["ref"], r["ref"]], total_cad=round(cad(r), 2)))
    return flags


# ---------- listed person / entity screening ----------
SUFFIXES = {"co", "ltd", "inc", "llc", "plc", "sa", "ag", "corp", "limited"}


def norm_name(n):
    toks = re.sub(r"[^a-z0-9 ]", " ", n.lower()).split()
    return " ".join(sorted(t for t in toks if t not in SUFFIXES))


def screen(rows, listed_path):
    listed = {norm_name(r["name"]): r["name"] for r in csv.DictReader(open(listed_path))}
    hits = []
    for r in rows:
        for side in ("ordering_name", "beneficiary_name"):
            key = norm_name(r[side])
            if key and key in listed:
                hits.append(dict(ref=r["ref"], matched_name=r[side], listed_name=listed[key], side=side,
                                 amount_cad=round(cad(r), 2), action="Escalate: freeze review and listed person property report"))
    return hits


# ---------- run everything ----------
def run(data="sample_data"):
    a, b, feed = load_sources(data)
    rec = reconcile(a, b, feed)
    working = [dict(r) for r in feed] + [dict(r, recovered=True) for r in rec["missing"]]

    seen, records = set(), []
    for r in working:
        initial = validate(r, seen)
        seen.add(r["ref"])
        if "R08" in initial:
            records.append(dict(row=r, fixed=r, initial=initial, remaining=["R08"], changes=[], outcome="duplicate suppressed"))
            continue
        fixed, changes = autocorrect(r)
        remaining = validate(fixed, set())
        outcome = "clean" if not initial else ("auto-corrected" if not remaining else "manual review")
        records.append(dict(row=r, fixed=fixed, initial=initial, remaining=remaining, changes=changes, outcome=outcome))

    usable = [x["fixed"] for x in records if x["outcome"] != "duplicate suppressed" and not ({"R05", "R06"} & set(x["remaining"]))]
    rep = reportable(usable)
    as_of = wd(max(ts(r).date() for r in usable), 1)
    for x in records:
        ref = x["fixed"]["ref"]
        x["reportable"] = rep.get(ref, "") if x["outcome"] != "duplicate suppressed" else ""
        if x["reportable"]:
            due = wd(ts(x["fixed"]).date(), REPORT_DAYS)
            x["due"] = due.isoformat()
            x["at_risk"] = x["outcome"] == "manual review" and (due - as_of).days <= 2
        x["recovered"] = bool(x["row"].get("recovered"))

    flags = str_indicators(usable)
    hits = screen(usable, Path(data) / "listed_persons.csv")
    return dict(reconciliation=rec, records=records, str_flags=flags, screening=hits, as_of=as_of.isoformat())


def metrics(res):
    recs = res["records"]
    rep = [x for x in recs if x["reportable"]]
    reasons = defaultdict(int)
    for x in rep:
        for c in x["initial"]:
            reasons[c] += 1
    init_rej = sum(1 for x in rep if x["initial"])
    manual = [x for x in rep if x["outcome"] == "manual review"]
    rec = res["reconciliation"]
    return {
        "transactions_in_sources": rec["source_count"],
        "feed_completeness_pct": rec["completeness_pct"],
        "missing_from_feed_recovered": len(rec["missing"]),
        "missing_by_cause": rec["missing_by_cause"],
        "reportable_efts": len(rep),
        "reportable_single": sum(1 for x in rep if x["reportable"].startswith("single")),
        "reportable_24h_rule": sum(1 for x in rep if x["reportable"].startswith("24-hour")),
        "reportable_recovered_from_gap": sum(1 for x in rep if x["recovered"]),
        "duplicates_suppressed": sum(1 for x in recs if x["outcome"] == "duplicate suppressed"),
        "would_be_rejected": init_rej,
        "rejection_rate_before_pct": round(100 * init_rej / len(rep), 1),
        "auto_corrected": sum(1 for x in rep if x["outcome"] == "auto-corrected"),
        "manual_review": len(manual),
        "rejection_rate_after_pct": round(100 * len(manual) / len(rep), 1),
        "manual_at_risk_of_deadline": sum(1 for x in manual if x.get("at_risk")),
        "rejection_reasons": {f"{c} {REASONS[c]}": n for c, n in sorted(reasons.items(), key=lambda kv: -kv[1])},
        "str_indicators": len(res["str_flags"]),
        "listed_person_matches": len(res["screening"]),
        "as_of": res["as_of"],
    }
