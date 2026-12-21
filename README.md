# Commercial Pharma — HCP Territory Realignment & Rx Revenue Attribution

Agilisium | Batch 15 Data Engineering Case Study

## 1. Project overview

This project implements a Python and MySQL ETL pipeline for commercial pharmaceutical prescription analytics. It preserves historical healthcare provider (HCP) territory assignments during the December 6, 2026 realignment, allowing prescription revenue to be attributed to the correct territory at the time of the transaction.

The solution demonstrates dimensional modeling, data cleansing, deduplication, watermark-based incremental loading, Slowly Changing Dimensions (SCD) Type 1 and Type 2, and ETL testing.

## 2. Technology stack

- Python 3 and MySQL Connector/Python
- MySQL (InnoDB, DATETIME, DECIMAL, AUTO_INCREMENT)
- SQL, CSV, Excel, VS Code and MySQL Workbench
- Configuration-based database connections, parameterized SQL and structured logging

## 3. Project structure

```text
commercial_pharma_project/
├── config.ini.example
├── config.ini                 # Local only; do not commit
├── requirements.txt
├── data/                      # Source CSV files
├── ddl/                       # SQL schema and seed scripts
├── src/
│   ├── db_connector.py
│   ├── cleansing.py
│   ├── etl_dim_hcp.py
│   └── etl_fact_sales.py
├── tests/                     # validation.sql
├── docs/                      # STTM, LDM/PDM and testing documentation
├── evidence/                  # Execution CSV extracts
├── .gitignore
└── README.md
```

`db_connector.py` handles configuration, database connections and logging. `cleansing.py` contains reusable transformation rules. `etl_dim_hcp.py` orchestrates initialization, baseline and incremental HCP loads and the execution phases. `etl_fact_sales.py` handles product and fact loading, validation and evidence exports. Logs are written to the configured `log_dir`.

## 4. Source data

| Source file | Rows | Purpose |
|---|---:|---|
| src_hcp_master_day1.csv | 9 | Baseline HCP feed |
| src_hcp_master_day2.csv | 10 | Incremental HCP feed |
| src_product_master.csv | 5 | Product catalog |
| src_rx_sales.csv | 11 | Prescription transactions |

## 5. Dimensional model

```mermaid
erDiagram
    Dim_HCP ||--o{ Fact_Rx_Sales : hcp_sk
    Dim_Product ||--o{ Fact_Rx_Sales : product_sk
    Dim_HCP {
        int hcp_sk PK
        varchar hcp_id
        varchar territory_code
        varchar tier
        datetime eff_start_date
        datetime eff_end_date
        boolean is_current
    }
    Dim_Product {
        int product_sk PK
        varchar product_id UK
        decimal unit_price
        decimal rebate_pct
    }
    Fact_Rx_Sales {
        varchar rx_id PK
        date rx_date
        int hcp_sk FK
        int product_sk FK
        int trx_qty
        int nrx_qty
        decimal net_sales_amt
    }
```

The diagram shows key relationships, not every physical column. Refer to the LDM/PDM and DDL for the complete schema.

- **Dim_HCP:** SCD Type 2; one row per provider version, with surrogate key `hcp_sk`. The natural key can repeat across historical versions.
- **Dim_Product:** SCD Type 1; one row per product, with surrogate key `product_sk`.
- **Fact_Rx_Sales:** Transaction grain; one row per `rx_id`, linked to both dimensions.
- **control_table:** Operational metadata tracking maximum source creation and modification timestamps.

The warehouse and control tables also include `load_db`, an insertion audit timestamp. MySQL DATETIME supports the year-9999 active-record sentinel.

## 6. ETL workflow

1. Initialize tables, seed the unknown HCP (`hcp_sk = -1`) and initialize watermarks to January 1, 1900.
2. Load Day 1 data, cleanse attributes, resolve duplicates using the latest modification timestamp, and insert baseline records.
3. Extract Day 2 records where source `created_date > max_created_date OR modified_date > max_modified_date`.
4. Expire changed HCP versions and insert new active versions; insert newly discovered HCPs and advance the watermarks.
5. Cleanse and load the product catalog using SCD Type 1.
6. Resolve historical HCP and product surrogate keys, calculate financial measures and upsert prescription facts.
7. Execute validation queries and export audit evidence.

### Cleansing rules

- Trim and collapse unnecessary whitespace; standardize provider and city names to title case and specialties to uppercase.
- Resolve duplicate HCP records using modification timestamps.
- Default missing specialty to `GENERAL PRACTICE`, territory to `UNASSIGNED`, tier to `Standard`, and missing or invalid email to `not_provided@unknown.com`.
- Default missing product rebate percentages to zero.

### SCD Type 2 and incremental loading

| HCP | Previous territory / tier | New territory / tier |
|---|---|---|
| HCP-001 | SOUTH-T1 / Gold | SOUTH-T3 / Platinum |
| HCP-003 | WEST-T1 / Silver | WEST-T2 / Silver |

Historical versions expire on `2026-12-05 23:59:59`; replacement versions begin on `2026-12-06 00:00:00`. Active versions use `9999-12-31 23:59:59` as their end date. New providers HCP-009 and HCP-010 are inserted as active records.

| Watermark | Before Day 2 | After Day 2 |
|---|---|---|
| max_created_date | 2026-12-04 16:00:00 | 2026-12-06 14:00:00 |
| max_modified_date | 2026-12-04 16:00:00 | 2026-12-06 14:00:00 |

### Fact calculation rules

| Measure | Calculation |
|---|---|
| Gross sales | `trx_qty * Dim_Product.unit_price` |
| Discount | `gross_sales_amt * Dim_Product.rebate_pct / 100` |
| Net sales | `gross_sales_amt - discount_amt` |
| NRx percentage | `ROUND(nrx_qty * 100 / trx_qty, 2)` for valid positive TRx |

Monetary calculations use Decimal arithmetic and two-decimal rounding. The product dimension supplies pricing and rebates rather than copying source transaction discounts. HCP lookup uses the prescription date and effective date range; unmatched HCPs resolve to surrogate key -1. Fact upserts use the transaction primary key to avoid duplicate transactions.

## 7. Setup and execution

From the project root, create a local configuration from the example (only if one does not already exist), and set your MySQL host, port, username, password and database settings.

```powershell
Copy-Item config.ini.example config.ini
python -m pip install -r requirements.txt
```

Create the database in MySQL Workbench if necessary:

```sql
CREATE DATABASE IF NOT EXISTS commercial_pharma_scd2;
```

Run the following phases in order for a new, empty project database:

```powershell
python .\src\etl_dim_hcp.py --phase init
python .\src\etl_dim_hcp.py --phase day1
python .\src\etl_dim_hcp.py --phase day2
python .\src\etl_dim_hcp.py --phase product
python .\src\etl_dim_hcp.py --phase facts
python .\src\etl_dim_hcp.py --phase validate
python .\src\etl_dim_hcp.py --phase evidence
```

> **Warning:** `--phase init --reset` drops existing project tables. Use it only for an intentional clean rebuild after backing up required data. Do not run the reset or replay baseline phases merely to refresh documentation or facts in a completed database.

To refresh facts after a calculation change in an already populated database, run `--phase facts`, then `--phase validate` and `--phase evidence`. Run `tests/validation.sql` in MySQL Workbench for independent SQL checks.

## 8. Verified execution results

The latest successful fact load, validation and evidence export were recorded on December 21, 2026 (14:52–14:55, local execution log time).

| Metric | Actual result |
|---|---:|
| Total HCP dimension records | 13 |
| Active non-unknown HCPs | 10 |
| Expired HCP versions | 2 |
| Unknown HCP records | 1 |
| Fact records | 11 |
| HCP orphan transactions mapped to -1 | 1 |
| Active natural key duplicates | 0 |
| Unresolved foreign keys | 0 |
| Financial calculation violations | 0 |
| Gross sales | 27,340.00 |
| Discounts | 3,036.05 |
| Net sales | 24,303.95 |

### Revenue stratification

| Net sales band | Transactions | Net sales |
|---|---:|---:|
| Below 1K | 0 | 0.00 |
| 1K–3K | 8 | 12,864.95 |
| Above 3K | 3 | 11,439.00 |
| Total | 11 | 24,303.95 |

### Historical attribution

| Transaction | HCP surrogate key | Attribution |
|---|---:|---|
| RX-1001 | 1 | Historical SOUTH-T1 / Gold |
| RX-1009 | 9 | Updated SOUTH-T3 / Platinum |
| RX-1011 | -1 | Unknown HCP |

### Automated validation

| Logged check | Result |
|---|---|
| D-1 counts | PASS |
| D-2 changed HCPs | PASS |
| D-3 active key duplicates | PASS |
| D-4/D-5 cleansing and mandatory fields | PASS |
| F-2 referential integrity | PASS |
| F-2 temporal/orphan mapping | PASS |
| F-1 overall financial validation | PASS |

**Validation summary: 7/7 passed.** These results describe the supplied execution log, not a new execution performed by this README. The separate SQL and Excel documentation covers the individual test categories.

## 9. Documentation and audit evidence

Include the final Dimension STTM, Fact STTM, ETL Testing workbook, logical and physical data models, SQL DDL and seed scripts, and validation SQL in the submission. The latest evidence phase exported:

| Evidence file | Rows |
|---|---:|
| dim_hcp_full_actual.csv | 13 |
| fact_sales_full_actual.csv | 11 |
| hcp_scd2_actual.csv | 4 |
| fact_mapping_actual.csv | 3 |

The Day 2 watermark snapshots are `control_before_day2.csv` and `control_after_day2.csv`.

## 10. Repository hygiene

Keep actual credentials in the local `config.ini` and commit only a sanitized `config.ini.example`. Verify `.gitignore` excludes local configuration, logs, virtual environments and other private runtime files. Ignoring a file does not remove it from existing Git history; check tracked files before pushing.

Review older expected-output CSVs and documentation for obsolete financial totals before submission. Include source data and execution evidence in a shared repository only when authorized; otherwise use approved anonymized or synthetic examples. Prefer a private repository shared with the reviewer if the training materials are restricted.
