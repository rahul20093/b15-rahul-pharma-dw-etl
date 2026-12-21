# Source-to-Target Mapping

The source headers are retained in the four CSVs under `data/`. Blank means empty or whitespace-only after trimming. Timestamps use `YYYY-MM-DD HH:MM:SS` in the original source files.

| Target | Target column | Source | Rule |
|---|---|---|---|
| Dim_HCP | hcp_sk | generated | Integer surrogate; seed -1 for UNKNOWN. |
| Dim_HCP | hcp_id | hcp_id | Trim, uppercase; dedupe each batch by max modified_date. |
| Dim_HCP | npi | npi | Trim, uppercase; blank -> UNKNOWN. |
| Dim_HCP | full_name | full_name | Collapse `\s+`, trim, title case, strip trailing `. , ; :`; blank -> Unknown. |
| Dim_HCP | specialty | specialty | Collapse/trim whitespace, uppercase; blank -> GENERAL PRACTICE. |
| Dim_HCP | clinic_city | clinic_city | Collapse/trim whitespace, title case; blank -> Unknown. |
| Dim_HCP | territory_code | territory_code | Trim, uppercase; blank -> UNASSIGNED. |
| Dim_HCP | tier | tier | Trim/collapse whitespace, title case; blank -> Standard. |
| Dim_HCP | email | email | Trim, lowercase, regex validate; invalid/blank -> not_provided@unknown.com. |
| Dim_HCP | eff_start_date | created_date / event | Day 1 uses source created_date; changed SCD2 version starts 2026-12-06 00:00:00; new Day 2 HCP starts at source created timestamp. |
| Dim_HCP | eff_end_date | derived | Current: 9999-12-31 23:59:59; previous version: 2026-12-05 23:59:59 for this realignment. |
| Dim_HCP | is_current | derived | 1 for active version, 0 for expired. |
| Dim_HCP | created_date / modified_date | same fields | Parse and standardize timestamp. |
| Dim_HCP | load_db | database generated | DATETIME default CURRENT_TIMESTAMP at row insertion. |
| Dim_Product | product_sk | generated | Integer surrogate. |
| Dim_Product | product_id | product_id | Trim and uppercase; natural-key upsert (Type 1). |
| Dim_Product | brand_name | brand_name | Collapse/trim whitespace, title case. |
| Dim_Product | therapeutic_area | therapeutic_area | Collapse/trim whitespace, uppercase. |
| Dim_Product | unit_price | unit_price | Decimal rounded to 2 places; positive only. |
| Dim_Product | rebate_pct | rebate_pct | Decimal; NULL/blank -> 0.00, interpreted in percentage points. |
| Dim_Product | launch_date / launch_year | launch_date | ISO date; year extracted from date. |
| Dim_Product | load_db | database generated | DATETIME default CURRENT_TIMESTAMP at row insertion. |
| Fact_Rx_Sales | rx_id | rx_id | Trim and uppercase; one row per transaction id. |
| Fact_Rx_Sales | rx_date | rx_date | ISO calendar date. |
| Fact_Rx_Sales | hcp_sk | hcp_id + rx_date | Version lookup where rx date is within effective dates inclusive; miss -> -1. |
| Fact_Rx_Sales | product_sk | product_id | Natural-key lookup; missing product fails load. |
| Fact_Rx_Sales | trx_qty / nrx_qty | same fields | Positive integers; nrx <= trx. |
| Fact_Rx_Sales | gross_sales_amt | trx_qty + transaction unit_price | round(trx_qty * transaction unit_price, 2). |
| Fact_Rx_Sales | discount_amt | src_rx_sales.discount_amt | source discount_amt rounded to 2 decimals. |
| Fact_Rx_Sales | net_sales_amt | derived | gross_sales_amt - discount_amt. |
| Fact_Rx_Sales | nrx_pct | derived | round(nrx_qty * 100 / trx_qty, 2), denominator protected. |
| Fact_Rx_Sales | load_db | database generated | DATETIME default CURRENT_TIMESTAMP at row insertion. |
| control_table | max_created_date / max_modified_date | HCP source batch | Delta candidate when created > max_created OR modified > max_modified. |
| control_table | load_db | database generated | DATETIME default CURRENT_TIMESTAMP at row insertion. |

Tracked SCD2 attributes are territory_code, tier, specialty, and clinic_city. The specification expects HCP-001 and HCP-003 to change. Contact/NPI fields are refreshed in place for eligible delta rows whose tracked values remain unchanged.

The ETL initializer adds `load_db` to existing target tables if the column is missing.
