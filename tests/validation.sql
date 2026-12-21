USE commercial_pharma_scd2;
-- =====================================================
-- D-1: Row Count Audit
-- Expected: 13 total, 10 active, 2 expired, 1 unknown
-- =====================================================
SELECT COUNT(*) AS total_rows,
   SUM(
      CASE
         WHEN is_current = 1
         AND hcp_id <> 'UNKNOWN' THEN 1
         ELSE 0
      END
   ) AS active_hcp_rows,
   SUM(
      CASE
         WHEN is_current = 0 THEN 1
         ELSE 0
      END
   ) AS expired_hcp_rows,
   SUM(
      CASE
         WHEN hcp_sk = -1 THEN 1
         ELSE 0
      END
   ) AS unknown_rows
FROM Dim_HCP;
-- =====================================================
-- D-2: Territory and Current-State Distribution
-- =====================================================
SELECT hcp_id,
   territory_code,
   tier,
   is_current,
   COUNT(*) AS row_count
FROM Dim_HCP
WHERE hcp_id IN ('HCP-001', 'HCP-003')
GROUP BY hcp_id,
   territory_code,
   tier,
   is_current
ORDER BY hcp_id,
   is_current;
-- =====================================================
-- D-3: Duplicate Active Natural Keys
-- Expected: Zero rows
-- =====================================================
SELECT hcp_id,
   COUNT(*) AS active_versions
FROM Dim_HCP
WHERE is_current = 1
   AND hcp_id <> 'UNKNOWN'
GROUP BY hcp_id
HAVING COUNT(*) > 1;
-- =====================================================
-- D-4: Data Cleansing Spot Check
-- =====================================================
SELECT hcp_id,
   full_name,
   specialty,
   clinic_city,
   territory_code,
   tier,
   email
FROM Dim_HCP
WHERE is_current = 1
   AND hcp_id IN (
      'HCP-001',
      'HCP-002',
      'HCP-004',
      'HCP-008',
      'HCP-010'
   )
ORDER BY hcp_id;
-- =====================================================
-- D-5: Mandatory Field and Format Validation
-- Expected: Zero rows
-- =====================================================
SELECT hcp_id,
   hcp_sk
FROM Dim_HCP
WHERE hcp_id IS NULL
   OR npi IS NULL
   OR full_name IS NULL
   OR specialty IS NULL
   OR clinic_city IS NULL
   OR territory_code IS NULL
   OR tier IS NULL
   OR email IS NULL
   OR eff_start_date IS NULL
   OR eff_end_date IS NULL
   OR email NOT LIKE '%_@_%._%'
   OR LENGTH(TRIM(hcp_id)) = 0;
-- =====================================================
-- F-1A: Financial Stratification by Net Sales
-- Expected:
-- Below 1K : 0 transactions, 0.00
-- 1K - 3K  : 8 transactions, 12864.95
-- Above 3K : 3 transactions, 11439.00
-- =====================================================
SELECT CASE
      WHEN net_sales_amt < 1000 THEN '< 1K'
      WHEN net_sales_amt <= 3000 THEN '1K - 3K'
      ELSE '> 3K'
   END AS net_sales_band,
   COUNT(*) AS rx_count,
   SUM(trx_qty) AS trx_total,
   ROUND(SUM(gross_sales_amt), 2) AS gross_sales,
   ROUND(SUM(discount_amt), 2) AS discounts,
   ROUND(SUM(net_sales_amt), 2) AS net_sales
FROM Fact_Rx_Sales
GROUP BY net_sales_band
ORDER BY MIN(net_sales_amt);
-- =====================================================
-- F-1B: Financial Calculation Validation
-- Expected: Zero rows
-- =====================================================
SELECT f.rx_id,
   f.trx_qty,
   f.nrx_qty,
   p.unit_price,
   p.rebate_pct,
   f.gross_sales_amt,
   ROUND(f.trx_qty * p.unit_price, 2) AS expected_gross,
   f.discount_amt,
   ROUND(f.trx_qty * p.unit_price * p.rebate_pct / 100, 2) AS expected_discount,
   f.net_sales_amt,
   f.nrx_pct
FROM Fact_Rx_Sales f
   JOIN Dim_Product p ON f.product_sk = p.product_sk
WHERE NOT (
      f.gross_sales_amt <=> ROUND(f.trx_qty * p.unit_price, 2)
   )
   OR NOT (
      f.discount_amt <=> ROUND(f.gross_sales_amt * p.rebate_pct / 100, 2)
   )
   OR NOT (
      f.net_sales_amt <=> (f.gross_sales_amt - f.discount_amt)
   )
   OR NOT (
      f.nrx_pct <=> ROUND(f.nrx_qty * 100.0 / NULLIF(f.trx_qty, 0), 2)
   );
-- =====================================================
-- F-1C: Overall Financial Totals
-- Expected:
-- Records     : 11
-- Gross sales : 27340.00
-- Discounts   : 3036.05
-- Net sales   : 24303.95
-- =====================================================
SELECT COUNT(*) AS total_records,
   ROUND(SUM(gross_sales_amt), 2) AS total_gross_sales,
   ROUND(SUM(discount_amt), 2) AS total_discounts,
   ROUND(SUM(net_sales_amt), 2) AS total_net_sales
FROM Fact_Rx_Sales;
-- =====================================================
-- F-2A: Foreign Key Referential Integrity
-- Expected: Zero rows
-- =====================================================
SELECT f.rx_id,
   f.hcp_sk,
   f.product_sk
FROM Fact_Rx_Sales f
   LEFT JOIN Dim_HCP h ON f.hcp_sk = h.hcp_sk
   LEFT JOIN Dim_Product p ON f.product_sk = p.product_sk
WHERE h.hcp_sk IS NULL
   OR p.product_sk IS NULL;
-- =====================================================
-- F-2B: Historical and Orphan Attribution
-- RX-1001: SOUTH-T1 / Gold / SK 1
-- RX-1009: SOUTH-T3 / Platinum / SK 9
-- RX-1011: UNKNOWN / SK -1
-- =====================================================
SELECT f.rx_id,
   f.rx_date,
   f.hcp_sk,
   h.hcp_id,
   h.territory_code,
   h.tier,
   h.eff_start_date,
   h.eff_end_date,
   h.is_current
FROM Fact_Rx_Sales f
   LEFT JOIN Dim_HCP h ON f.hcp_sk = h.hcp_sk
WHERE f.rx_id IN ('RX-1001', 'RX-1009', 'RX-1011')
ORDER BY f.rx_id;
-- =====================================================
-- F-2C: Point-in-Time Validity Check
-- Expected: Zero rows
-- =====================================================
SELECT f.rx_id,
   f.rx_date,
   f.hcp_sk,
   h.eff_start_date,
   h.eff_end_date
FROM Fact_Rx_Sales f
   JOIN Dim_HCP h ON f.hcp_sk = h.hcp_sk
WHERE f.hcp_sk <> -1
   AND NOT (
      f.rx_date BETWEEN DATE(h.eff_start_date) AND DATE(h.eff_end_date)
   );
-- =====================================================
-- Additional Check: Incremental Watermark
-- Expected: 2026-12-06 14:00:00
-- =====================================================
SELECT *
FROM control_table
WHERE table_id = 'Dim_HCP';
-- =====================================================
-- Additional Check: SCD2 Effective Date Consistency
-- Expected: Zero rows
-- =====================================================
SELECT hcp_id,
   hcp_sk,
   is_current,
   eff_start_date,
   eff_end_date
FROM Dim_HCP
WHERE (
      is_current = 1
      AND eff_end_date <> '9999-12-31 23:59:59'
   )
   OR (
      is_current = 0
      AND eff_end_date = '9999-12-31 23:59:59'
   )
   OR eff_start_date > eff_end_date;