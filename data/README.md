# Data

Source: CFPB Consumer Complaint Database Narratives Archive (complaints received Dec 1, 2011 to Aug 14, 2026, including complaint text).
https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/

## Layout

```
data/
├── raw/                        CFPB CSV exports (git-ignored)
├── label_maps/                 product name map and the issue classes kept
├── processed/                  written by scripts/prepare_data.py
│   ├── complaints.parquet      every complaint in the slice, cleaned
│   ├── prepare_summary.json
│   ├── training/
│   │   └── train.parquet
│   ├── validation/
│   │   └── val.parquet
│   └── test/
│       ├── test.parquet
│       ├── eval_sample_1000.parquet
│       └── ci_sample_200.parquet
└── samples.json                real complaints for the demo site
```

`raw/` and the files in `processed/` are git-ignored, except `processed/test/ci_sample_200.parquet`, which CI uses. `training/` and `validation/` keep a `.gitkeep` so they exist in a fresh clone; `test/` has the CI sample. `label_maps/` and `samples.json` are committed.

## Getting the data

1. Download the monthly CSV exports for January to July 2026 from the archive above into `raw/` (the files listed under [Files inspected](#files-inspected), apart from August, which has a single complaint with text).
2. Run `uv run python -m scripts.prepare_data`. It cleans the complaints, splits them by date, merges rare issues into `Other`, draws the evaluation samples and writes `processed/`.
3. Compare the files with the [checksums](#checksums) below to confirm the dataset is identical to the one the classifier was trained and evaluated on.

## Prepared dataset (`scripts/prepare_data.py`, run 2026-11-15)

Slice: complaints received 2026-01-01 to 2026-07-31 with text (121,393; the one August complaint with text falls outside the slice).

### Splits

Complaints are split by the date they were received, so every validation and test complaint arrived after every training complaint, as new complaints would.

| Split | Rows | Date received range | Used for |
| --- | --- | --- | --- |
| Training | 97,407 | 2026-01-01 to 2026-06-07 | Fitting the classifier |
| Validation | 11,932 | 2026-06-08 to 2026-06-25 | Making choices during development, such as comparing training runs |
| Test | 12,054 | 2026-06-26 to 2026-07-29 | Final scores |

The split cuts only at day boundaries, so shares are close to, not exactly, 80/10/10. No complaints with text were received on 2026-07-30 or 2026-07-31.

### Samples drawn from the test split

- Evaluation sample: 1,000 test complaints (seed 42), `test/eval_sample_1000.parquet`. The README's results are measured on it.
- CI sample: its first 200 rows, `test/ci_sample_200.parquet`.
- `samples.json`: 1,000 other test complaints with their CFPB product and issue, made by `scripts/make_samples.py`. They are 300 to 1,500 characters long and none is in the evaluation sample. The demo feed sends them, and Try it offers ten of them as examples.

### Issue classes

- 50 issues have at least 200 training examples and are kept (`label_maps/issue_classes.json`); all others become `Other`, which is 2,012 training complaints (2.1%). Only training counts decide this, so validation and test data never influence the label set.
- After the merge, the training complaints contain 85 product and issue pairs (down from the 133 in the raw data), and these are the pairs the classifier chooses from.
- Largest training issues: Attempts to collect debt not owed (17,255), Managing an account (9,387), Written notification about debt (5,704). Smallest kept: Didn't provide services promised (229).
- Personal details in the text are already masked by the CFPB as `XXXX`.

### Checksums

SHA-256 of the files `scripts/prepare_data.py` writes from the archive files above, with the package versions pinned in `uv.lock`. A rebuilt dataset with the same checksums is identical to the one the classifier was trained and evaluated on.

```
83cc46f831bbea07b809346270cd52d63c5ae0ed1480f1a81158a4a7ed410bac  complaints.parquet
c4085e9781012535b429bf36782a2d9e80a5339898467a2e9ba407a0694dc6ca  training/train.parquet
c17cefcac239802fcf938ec38bd8b014d391a91316032ce2528dbc690159d53d  validation/val.parquet
88e7301212f421663a4044a1145df677893cd4a15a162c624167bc9e513dfd07  test/test.parquet
79cffd2b73dca3ada04c78173d8b6663d337230c82ba74b2c97570ea8fa34a8b  test/eval_sample_1000.parquet
556d4583df7638d89e6e2534ee51a773344275ece19a92df706e8535e1764e91  test/ci_sample_200.parquet
```

## Findings from inspecting the raw data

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

133 distinct product and issue pairs have text. The same issue name can appear under several products.
