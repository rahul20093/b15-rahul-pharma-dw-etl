-- D-1 Row counts: expects 13 total, 10 current non-unknown, 2 expired non-unknown, 1 unknown.
SELECT COUNT(*) AS total_rows,
       SUM(CASE WHEN is_current=1 AND hcp_id<>'UNKNOWN' THEN 1 ELSE 0 END) AS active_hcp_rows,
       SUM(CASE WHEN is_current=0 THEN 1 ELSE 0 END) AS expired_hcp_rows,
       SUM(CASE WHEN hcp_sk=-1 THEN 1 ELSE 0 END) AS unknown_rows
FROM Dim_HCP;

-- D-2 Territory and current-state distribution; HCP-001 must be SOUTH-T3 current and SOUTH-T1 expired.
SELECT hcp_id, territory_code, tier, is_current, COUNT(*) AS row_count
FROM Dim_HCP WHERE hcp_id IN ('HCP-001','HCP-003')
GROUP BY hcp_id, territory_code, tier, is_current ORDER BY hcp_id, is_current;

-- D-3 Duplicate active natural keys; expected zero rows.
SELECT hcp_id, COUNT(*) AS active_versions FROM Dim_HCP
WHERE is_current=1 AND hcp_id<>'UNKNOWN' GROUP BY hcp_id HAVING COUNT(*)>1;

-- D-4 Cleansing spot check; compare illustrative raw dirty values to resulting dimension values.
WITH raw(hcp_id,raw_name,raw_specialty,raw_city,raw_territory,raw_tier,raw_email) AS (
 VALUES ('HCP-001','dr. anil  sharma','CARDIOLOGY','MUMBAI','SOUTH-T3','Platinum','anil.sharma@example.com'),
        ('HCP-002','DR. PRIYA   NAIR','oncology','  pune  ','WEST-T1','Silver','priya.nair@example.com'),
        ('HCP-004','dr. meera joshi',' dermatology ','BENGALURU','','','bad-email')
)
SELECT r.hcp_id, r.raw_name, d.full_name, r.raw_specialty, d.specialty,
       r.raw_city, d.clinic_city, r.raw_territory, d.territory_code,
       r.raw_tier, d.tier, r.raw_email, d.email
FROM raw r JOIN Dim_HCP d ON d.hcp_id=r.hcp_id AND d.is_current=1 ORDER BY r.hcp_id;

-- D-5 Mandatory-field null/default and basic format violations; expected zero rows.
SELECT hcp_id,hcp_sk FROM Dim_HCP WHERE
 hcp_id IS NULL OR npi IS NULL OR full_name IS NULL OR specialty IS NULL OR clinic_city IS NULL
 OR territory_code IS NULL OR tier IS NULL OR email IS NULL OR eff_start_date IS NULL OR eff_end_date IS NULL
 OR email NOT LIKE '%_@_%._%' OR length(trim(hcp_id))=0;

-- F-1 Financial stratification by net sales; bands are <1K, 1K-3K, >3K.
SELECT CASE WHEN net_sales_amt < 1000 THEN '< 1K'
            WHEN net_sales_amt <= 3000 THEN '1K - 3K'
            ELSE '> 3K' END AS net_sales_band,
       COUNT(*) AS rx_count, SUM(trx_qty) AS trx_total,
       ROUND(SUM(gross_sales_amt),2) AS gross_sales,
       ROUND(SUM(discount_amt),2) AS discounts,
       ROUND(SUM(net_sales_amt),2) AS net_sales
FROM Fact_Rx_Sales GROUP BY net_sales_band ORDER BY MIN(net_sales_amt);

-- F-2 Foreign-key integrity and required point-in-time/orphan mappings; expected zero unresolved FKs.
SELECT f.rx_id,f.hcp_sk,h.hcp_id,h.territory_code,h.tier,f.product_sk,p.product_id
FROM Fact_Rx_Sales f LEFT JOIN Dim_HCP h ON f.hcp_sk=h.hcp_sk
LEFT JOIN Dim_Product p ON f.product_sk=p.product_sk
WHERE h.hcp_sk IS NULL OR p.product_sk IS NULL
UNION ALL
SELECT f.rx_id,f.hcp_sk,h.hcp_id,h.territory_code,h.tier,f.product_sk,p.product_id
FROM Fact_Rx_Sales f LEFT JOIN Dim_HCP h ON f.hcp_sk=h.hcp_sk
LEFT JOIN Dim_Product p ON f.product_sk=p.product_sk
WHERE (f.rx_id='RX-1011' AND f.hcp_sk<>-1)
   OR (f.rx_id='RX-1009' AND (h.hcp_id<>'HCP-001' OR h.territory_code<>'SOUTH-T3' OR h.tier<>'Platinum'));
