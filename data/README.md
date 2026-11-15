# Data

Source: CFPB Consumer Complaint Database Narratives Archive (complaints received Dec 1, 2011 to Aug 14, 2026, including complaint text).
https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/

`raw/` and `processed/` are git-ignored. `label_maps/` is committed.

## Findings

### File format (confirmed 2026-11-14)

- Downloaded as a plain CSV (not zipped): UTF-8, comma-separated, quoted fields, Windows line endings (CRLF), one header row.
- Exact column headers, in order:
  `Date received`, `Product`, `Sub-product`, `Issue`, `Sub-issue`, `Consumer complaint narrative`, `Company public response`, `Company`, `State`, `ZIP code`, `Tags`, `Submitted via`, `Date sent to company`, `Company response to consumer`, `Timely response?`, `Complaint ID`
- The complaint text column is `Consumer complaint narrative`.
- Dates are ISO format (`2026-08-04`). ZIP codes are partly masked (`391XX`).

### Files inspected

All files share the same 16 headers. No duplicate complaint IDs within any file.

| File | Rows | Rows with text | Date received range | Duplicate IDs |
| --- | --- | --- | --- | --- |
| `CCDB_Export_15_January_2026_through_February_2026.csv` | 1,038,383 | 34,351 | 2026-01-01 to 2026-02-28 | 0 |
| `CCDB_Export_16_March_2026.csv` | 614,945 | 21,640 | 2026-03-01 to 2026-03-31 | 0 |
| `CCDB_Export_17_April_2026.csv` | 618,293 | 21,052 | 2026-04-01 to 2026-04-30 | 0 |
| `CCDB_Export_18_May_2026.csv` | 619,940 | 17,528 | 2026-05-01 to 2026-05-31 | 0 |
| `CCDB_Export_19_June_2026.csv` | 620,794 | 16,820 | 2026-06-01 to 2026-06-30 | 0 |
| `CCDB_Export_20_July_2026.csv` | 672,036 | 10,002 | 2026-07-01 to 2026-07-31 | 0 |
| `CCDB_Export_21_August_2026.csv` | 667,140 | 1 | 2026-08-01 to 2026-08-31 | 0 |

### Text coverage by month

Only a small share of complaints carry published text, and the share falls towards August 2026, when publication stopped.

| Month received | Complaints | With text | Share |
| --- | --- | --- | --- |
| 2026-01 | 541,263 | 22,227 | 4.1% |
| 2026-02 | 497,120 | 12,124 | 2.4% |
| 2026-03 | 614,945 | 21,640 | 3.5% |
| 2026-04 | 618,293 | 21,052 | 3.4% |
| 2026-05 | 619,940 | 17,528 | 2.8% |
| 2026-06 | 620,794 | 16,820 | 2.7% |
| 2026-07 | 672,036 | 10,002 | 1.5% |
| 2026-08 | 667,140 | 1 | 0.0% |

Total with text, January to August 2026: 121,394.

### Product counts (complaints with text, January to August 2026)

All 11 product names are current CFPB names; no older names appear in this period.

| Product | With text |
| --- | --- |
| Debt collection | 40,205 |
| Checking or savings account | 21,335 |
| Credit card | 20,435 |
| Money transfer, virtual currency, or money service | 9,807 |
| Mortgage | 7,772 |
| Vehicle loan or lease | 5,921 |
| Credit reporting or other personal consumer reports | 4,945 |
| Payday loan, title loan, personal loan, or advance loan | 4,356 |
| Student loan | 4,055 |
| Prepaid card | 1,462 |
| Debt or credit management | 1,101 |

Credit reporting has by far the most complaints overall but few with text, so the text data is dominated by debt collection, checking or savings accounts and credit cards.

### Issues

133 distinct product and issue pairs have text; 60 of them have at least 200 examples and together cover 117,996 of the 121,394 complaints with text. Final issue classes are set by `scripts/prepare_data.py` from training-set counts.
