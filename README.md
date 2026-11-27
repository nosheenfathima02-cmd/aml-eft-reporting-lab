# AML EFT Reporting Controls Lab

A data-quality and control framework for **large-value electronic funds transfer (EFT) reporting** in Canada. It takes payment data from two source systems and:

1. **Reconciles** the sources against the reporting feed to prove completeness, and recovers anything missing.
2. **Determines which EFTs are reportable**: international EFTs of 10,000 CAD or more, plus smaller transfers that together reach 10,000 CAD within 24 hours (the **24-hour rule**).
3. **Validates** each report before submission, predicting what the regulator would reject and why.
4. **Auto-corrects** formatting problems and resubmits them; sends items needing business information to a **manual queue** with due dates.
5. Flags **suspicious-transaction indicators** for analyst investigation (structuring, rapid pass-through).
6. **Screens** parties against a listed persons/entities list, matching names despite different word order and punctuation.
7. Produces an **Excel workbook** for the AML team and committee, plus an HTML dashboard.

> All data is **synthetic** (fictional funds, counterparties and listed names, generated with a fixed seed). The validation rules are a **simplified practice model** of EFT reporting, not the official FINTRAC report schema.

![Dashboard](docs/dashboard.png)

## Results on the sample month

```
Sources: 842 EFTs | feed completeness 94.77% | 44 missing recovered (30 reportable)
Reportable: 574 (526 single >= 10,000 CAD, 48 24-hour rule)
Rejections: 38 (6.6%) -> auto-corrected 23, manual 15 (2.6%), duplicates suppressed 1
Investigations: 5 STR indicators, 2 listed-person matches
```

- **Completeness:** the reporting feed silently missed the custody system's FX sub-ledger. Reconciliation found all 44 missing EFTs, 30 of which had to be reported. Without this control, those reports would never have been filed.
- **Rejections:** 38 reports would have been rejected (6.6%). Rules fixed 23 automatically (country names to ISO codes, date and amount formats, BIC formatting). The other 15 (missing names or addresses) went to a manual queue with due dates, bringing the rejection rate down to 2.6%. The top cause was **missing address** (11).
- **Investigations:** both planted patterns were found: structuring (3 payments of about 9,500 CAD within 24 hours) and a pass-through (742k in, 735k out within 48 hours). Three further pass-through alerts are coincidental matches in the random data; that is how real alerts work, so every indicator goes to an analyst for review rather than being reported automatically.
- **Screening:** both listed-name payments were caught, even though they were written as `ORANOV, Viktor` and with `Co.`.

## The Excel workbook (`output/EFT_Reporting_Controls.xlsx`)

| Sheet | Purpose |
|---|---|
| Committee Summary | Metrics for the AML Committee (completeness, rejection rate before and after, timeliness, investigations), with a rejection-reason chart |
| Reportable EFTs | Every reportable EFT with its basis (single or 24-hour rule), CAD equivalent, due date (5 working days) and outcome |
| Auto-Corrected | Each correction applied, as an audit trail |
| Manual Review | Open issues, due dates, overdue and at-risk flags, and the next action |
| Feed Reconciliation | EFTs that were missing from the feed, with their source and sub-ledger |
| STR Indicators | Alerts for analyst investigation |
| Listed Person Matches | Escalations for freeze review and the listed person property report |

## Run it

Python 3.10+ and `openpyxl`.

```bash
pip install openpyxl
python -m amllab --generate        # regenerate synthetic data, run all controls, write output/
python -m unittest discover -v     # 9 tests
```

## Layout

```
amllab/generate.py   synthetic source systems (SWIFT MT103-style wires, custody cash movements), feed, listed names
amllab/controls.py   reconciliation, validation, auto-correction, reportability, STR indicators, screening, metrics
amllab/report.py     Excel workbook (openpyxl) and HTML dashboard
tests/               9 unit and end-to-end tests
```

## Author

Nousheen Fathima. Copyright, all rights reserved (see LICENSE).
