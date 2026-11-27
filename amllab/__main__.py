"""python -m amllab [--generate]"""
import argparse, json
from pathlib import Path
from . import controls, report
from .generate import generate


def main(argv=None):
    ap = argparse.ArgumentParser(prog="amllab", description="EFT reporting controls on synthetic payment data")
    ap.add_argument("--data", default="sample_data")
    ap.add_argument("--out", default="output")
    ap.add_argument("--generate", action="store_true", help="regenerate the synthetic data first")
    a = ap.parse_args(argv)
    if a.generate:
        generate(a.data)
    out = Path(a.out); out.mkdir(exist_ok=True)
    res = controls.run(a.data)
    m = controls.metrics(res)
    report.excel(res, m, out / "EFT_Reporting_Controls.xlsx")
    report.dashboard(res, m, out / "dashboard.html")
    (out / "metrics.json").write_text(json.dumps(m, indent=2))
    print(f"Sources: {m['transactions_in_sources']} EFTs | feed completeness {m['feed_completeness_pct']}% | "
          f"{m['missing_from_feed_recovered']} missing recovered ({m['reportable_recovered_from_gap']} reportable)")
    print(f"Reportable: {m['reportable_efts']} ({m['reportable_single']} single >= 10,000 CAD, {m['reportable_24h_rule']} 24-hour rule)")
    print(f"Rejections: {m['would_be_rejected']} ({m['rejection_rate_before_pct']}%) -> auto-corrected {m['auto_corrected']}, "
          f"manual {m['manual_review']} ({m['rejection_rate_after_pct']}%), duplicates suppressed {m['duplicates_suppressed']}")
    print(f"Investigations: {m['str_indicators']} STR indicators, {m['listed_person_matches']} listed-person matches")
    print(f"Outputs: {out}/EFT_Reporting_Controls.xlsx, {out}/dashboard.html")


if __name__ == "__main__":
    main()
