# Logical and Physical Data Models

The LDM and PDM describe the same business model at different levels. The LDM shows the HCP, Product, and Prescription Sale concepts and their cardinalities. The PDM maps those concepts to the `Dim_HCP`, `Dim_Product`, and `Fact_Rx_Sales` MySQL tables and adds physical keys and data types. `control_table` is technical ETL metadata and has no business-entity counterpart in the LDM.

## Grain and relationships

- `Fact_Rx_Sales` grain: one row per prescription transaction (`rx_id`).
- One HCP can be associated with many prescription sales; each prescription sale resolves to one HCP dimension version using the prescription date.
- One product can appear in many prescription sales; each prescription sale references one product.
- HCP territory/tier and selected profile attributes use SCD Type 2. The logical HCP concept maps to historical version rows in `Dim_HCP`, each identified by `hcp_sk`.

## Logical model

The logical model contains business attributes without physical SQL types:

- **HCP:** `hcp_id`, NPI, name, specialty, clinic city, territory, tier, email, effective dates, current status, and load timestamp.
- **Product:** `product_id`, brand, therapeutic area, unit price, rebate, launch date/year, and load timestamp.
- **Prescription Sale:** `rx_id`, prescription date, TRx/NRx quantities, gross/discount/net sales, NRx percentage, and load timestamp.

## Physical model

The source of truth for MySQL column definitions is `../ddl/schema.sql`.

- `Dim_HCP.hcp_sk` is the surrogate primary key. `hcp_id` is the natural key; multiple historical rows are allowed, but only one active version per natural key is expected.
- `Dim_Product.product_sk` is the surrogate primary key; `product_id` is unique.
- `Fact_Rx_Sales.rx_id` is the primary key. `hcp_sk` and `product_sk` are foreign keys to the dimensions.
- `control_table.table_id` is the primary key and stores HCP source watermarks.
- All four tables have `load_db DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP`. It records when the row was created/inserted by the database load and remains the original row-load timestamp when that row is later updated.
- Unknown HCP uses `hcp_sk = -1`; its seeded row keeps orphan fact foreign keys valid.

The ETL initializer adds `load_db` to existing project tables that predate this change. A fresh initialization creates it directly from the DDL.
