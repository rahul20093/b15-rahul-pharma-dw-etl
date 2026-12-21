###############################################################################
# Script Name: etl_fact_sales.py
# Objective: Loads the product catalog and prescription fact table, then validates
#            financial calculations, temporal attribution, and key integrity.
# Created by: Rahul V
# Created date: 2026-12-19
# Modified date: 2026-12-21
# Modified by: Rahul V
# Comments: Orphan HCPs map to -1; evidence extracts are exported as CSV files.
###############################################################################
# Pseudocode:
# 1. Clean and upsert product records using product_id as the natural key.
# 2. Read prescription transactions and validate TRx/NRx quantities.
# 3. Resolve the HCP version effective on each prescription date; default misses to -1.
# 4. Resolve product surrogate keys and calculate gross, discount, net sales, and NRx%.
# 5. Run dimension row-count, SCD2, distinctness, cleansing, and null checks.
# 6. Run fact stratification, referential-integrity, temporal, and orphan checks.
# 7. Export control, HCP-history, and fact evidence extracts.
##############################################################################################################################################################
# Step 1: Import CSV, logging, path, cleansing, and project-root helpers.
###############################################################################
import csv, logging
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from cleansing import product, text
from db_connector import ROOT

###############################################################################
# Step 2: Set the shared project logger for catalog, fact, validation, and evidence activities.
###############################################################################
LOG = logging.getLogger("commercial_pharma")


###############################################################################
# Step 3: Clean product records and upsert the product dimension by natural key.
###############################################################################
def load_products(conn, path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [product(r) for r in csv.DictReader(f)]
    cur = conn.cursor()
    try:
        for r in rows:
            cur.execute(
                """INSERT INTO Dim_Product(product_id,brand_name,therapeutic_area,unit_price,rebate_pct,launch_date,launch_year) VALUES(%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE brand_name=VALUES(brand_name),therapeutic_area=VALUES(therapeutic_area),unit_price=VALUES(unit_price),rebate_pct=VALUES(rebate_pct),launch_date=VALUES(launch_date),launch_year=VALUES(launch_year)""",
                (
                    r["product_id"],
                    r["brand_name"],
                    r["therapeutic_area"],
                    r["unit_price"],
                    r["rebate_pct"],
                    r["launch_date"],
                    r["launch_year"],
                ),
            )
        conn.commit()
        LOG.info("Products loaded: %d", len(rows))
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


###############################################################################
# Step 4: Validate quantities, resolve point-in-time HCP/product keys, calculate sales, and upsert facts.
###############################################################################
def load_facts(conn, path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    cur = conn.cursor(dictionary=True)
    orphan = 0

    try:
        for r in rows:
            rx = text(r["rx_id"]).upper()
            dt = text(r["rx_date"])
            hid = text(r["hcp_id"]).upper()
            pid = text(r["product_id"]).upper()
            trx = int(r["trx_qty"])
            nrx = int(r["nrx_qty"])

            # Validate prescription quantities
            if trx <= 0 or nrx <= 0 or nrx > trx:
                raise ValueError(f"Bad quantities in {rx}")

            # Point-in-time HCP surrogate key lookup
            cur.execute(
                """
                SELECT hcp_sk
                FROM Dim_HCP
                WHERE hcp_id = %s
                AND DATE(%s) BETWEEN DATE(eff_start_date)
                                AND DATE(eff_end_date)
                ORDER BY is_current DESC
                LIMIT 1
            """,
                (hid, dt),
            )

            h = cur.fetchone()

            # Product surrogate key, unit price and rebate lookup
            cur.execute(
                """
                SELECT product_sk, unit_price, rebate_pct
                FROM Dim_Product
                WHERE product_id = %s
            """,
                (pid,),
            )

            p = cur.fetchone()

            if not p:
                raise ValueError(f"Unknown product {pid} in {rx}")

            # Unknown HCP fallback
            sk = h["hcp_sk"] if h else -1
            orphan += int(h is None)

            # Gross sales calculation
            gross = (trx * Decimal(p["unit_price"])).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

            # Discount calculation using product rebate percentage
            disc = (gross * Decimal(p["rebate_pct"]) / 100).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

            # Validate financial values
            if gross <= 0 or disc < 0 or disc > gross:
                raise ValueError(f"Bad transaction price/discount in {rx}")

            # Net sales calculation
            net = gross - disc

            # New prescription percentage
            nrx_pct = (Decimal(nrx) * 100 / trx).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

            # Insert or update fact records
            cur.execute(
                """
                INSERT INTO Fact_Rx_Sales (
                    rx_id,
                    rx_date,
                    hcp_sk,
                    product_sk,
                    trx_qty,
                    nrx_qty,
                    gross_sales_amt,
                    discount_amt,
                    net_sales_amt,
                    nrx_pct
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON DUPLICATE KEY UPDATE
                    rx_date = VALUES(rx_date),
                    hcp_sk = VALUES(hcp_sk),
                    product_sk = VALUES(product_sk),
                    trx_qty = VALUES(trx_qty),
                    nrx_qty = VALUES(nrx_qty),
                    gross_sales_amt = VALUES(gross_sales_amt),
                    discount_amt = VALUES(discount_amt),
                    net_sales_amt = VALUES(net_sales_amt),
                    nrx_pct = VALUES(nrx_pct)
            """,
                (rx, dt, sk, p["product_sk"], trx, nrx, gross, disc, net, nrx_pct),
            )

        conn.commit()

        LOG.info("Facts loaded: %d; HCP orphans mapped to -1: %d", len(rows), orphan)

    except Exception:
        conn.rollback()
        raise

    finally:
        cur.close()


###############################################################################
# Step 5: Write a database table result to a named CSV evidence extract.
###############################################################################
def export_table(conn, table, name):
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM {table}")
    rows = cur.fetchall()
    headers = [d[0] for d in cur.description]
    cur.close()
    out = ROOT / "evidence" / name
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)
    LOG.info("Evidence saved: %s (%d rows)", out, len(rows))


###############################################################################
# Step 6: Export the final HCP SCD2 and fact evidence tables.
###############################################################################
def export_query(conn, sql, name):
    cur = conn.cursor()
    cur.execute(sql)
    rows = cur.fetchall()
    headers = [d[0] for d in cur.description]
    cur.close()
    out = ROOT / "evidence" / name
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)
    LOG.info("Evidence saved: %s (%d rows)", out, len(rows))


def snapshot(conn):
    # Full table dumps
    export_table(conn, "Dim_HCP", "dim_hcp_full_actual.csv")
    export_table(conn, "Fact_Rx_Sales", "fact_sales_full_actual.csv")

    # Exact 1-to-1 match with hcp_scd2_expected.csv
    export_query(
        conn,
        """
        SELECT hcp_sk, hcp_id, territory_code, tier, is_current, eff_start_date, eff_end_date
        FROM Dim_HCP
        WHERE hcp_id IN ('HCP-001', 'HCP-003')
        ORDER BY hcp_id, is_current
        """,
        "hcp_scd2_actual.csv",
    )

    # Exact 1-to-1 match with fact_mapping_expected.csv
    export_query(
        conn,
        """
        SELECT f.rx_id, f.rx_date, f.hcp_sk, h.hcp_id, h.territory_code, h.tier
        FROM Fact_Rx_Sales f
        JOIN Dim_HCP h ON f.hcp_sk = h.hcp_sk
        WHERE f.rx_id IN ('RX-1001', 'RX-1009', 'RX-1011')
        ORDER BY f.rx_id
        """,
        "fact_mapping_actual.csv",
    )


###############################################################################
# Step 7: Run the required dimension and fact checks and log PASS/FAIL results.
###############################################################################
def validate(conn):
    cur = conn.cursor(dictionary=True)
    passed = 0

    try:
        tests = [
            (
                "D-1 counts",
                """
                SELECT COUNT(*) total,
                       SUM(is_current=1 AND hcp_id<>'UNKNOWN') active,
                       SUM(is_current=0) expired,
                       SUM(hcp_sk=-1) unknown
                FROM Dim_HCP
                """,
                lambda r: (
                    r["total"] == 13
                    and r["active"] == 10
                    and r["expired"] == 2
                    and r["unknown"] == 1
                ),
            ),
            (
                "D-2 changed HCPs",
                """
                SELECT COUNT(*) n
                FROM Dim_HCP
                WHERE (
                    hcp_id='HCP-001'
                    AND territory_code='SOUTH-T3'
                    AND tier='Platinum'
                    AND is_current=1
                )
                OR (
                    hcp_id='HCP-003'
                    AND territory_code='WEST-T2'
                    AND is_current=1
                )
                """,
                lambda r: r["n"] == 2,
            ),
            (
                "D-3 active key duplicates",
                """
                SELECT COUNT(*) n
                FROM (
                    SELECT hcp_id
                    FROM Dim_HCP
                    WHERE is_current=1
                    AND hcp_id<>'UNKNOWN'
                    GROUP BY hcp_id
                    HAVING COUNT(*)>1
                ) q
                """,
                lambda r: r["n"] == 0,
            ),
            (
                "D-4/D-5 cleansing and mandatory fields",
                """
                SELECT COUNT(*) n
                FROM Dim_HCP
                WHERE hcp_id IS NULL
                   OR email IS NULL
                   OR full_name IS NULL
                   OR (
                       hcp_id='HCP-004'
                       AND (
                           territory_code<>'UNASSIGNED'
                           OR tier<>'Bronze'
                           OR email<>'kavita.iyer@clinic.in'
                       )
                   )
                   OR (
                       hcp_id='HCP-002'
                       AND (
                           tier<>'Standard'
                           OR email<>'not_provided@unknown.com'
                       )
                   )
                   OR (
                       hcp_id='HCP-008'
                       AND specialty<>'GENERAL PRACTICE'
                   )
                   OR (
                       hcp_id='HCP-010'
                       AND email<>'not_provided@unknown.com'
                   )
                """,
                lambda r: r["n"] == 0,
            ),
            (
                "F-2 referential integrity",
                """
                SELECT COUNT(*) n
                FROM Fact_Rx_Sales f
                LEFT JOIN Dim_HCP h
                    ON h.hcp_sk=f.hcp_sk
                LEFT JOIN Dim_Product p
                    ON p.product_sk=f.product_sk
                WHERE h.hcp_sk IS NULL
                   OR p.product_sk IS NULL
                """,
                lambda r: r["n"] == 0,
            ),
        ]

        # Execute dimension and referential integrity tests
        for name, sql, check in tests:
            cur.execute(sql)
            row = cur.fetchone()
            ok = check(row)

            passed += int(ok)

            LOG.info("%s %s actual=%s", name, "PASS" if ok else "FAIL", row)

        # F-2: Temporal and orphan mapping validation
        cur.execute("""
            SELECT rx_id, hcp_sk
            FROM Fact_Rx_Sales
            WHERE rx_id IN (
                'RX-1001',
                'RX-1009',
                'RX-1011'
            )
        """)

        m = {r["rx_id"]: r["hcp_sk"] for r in cur.fetchall()}

        ok = m.get("RX-1001") == 1 and m.get("RX-1009") == 9 and m.get("RX-1011") == -1

        passed += int(ok)

        LOG.info("F-2 temporal/orphan mapping %s: %s", "PASS" if ok else "FAIL", m)

        # F-1: Revenue stratification validation
        cur.execute("""
            SELECT
                CASE
                    WHEN net_sales_amt < 1000 THEN '<1K'
                    WHEN net_sales_amt <= 3000 THEN '1K-3K'
                    ELSE '>3K'
                END band,
                COUNT(*) n,
                ROUND(SUM(net_sales_amt), 2) sales
            FROM Fact_Rx_Sales
            GROUP BY band
        """)

        bands = cur.fetchall()

        band_ok = {r["band"]: (r["n"], r["sales"]) for r in bands} == {
            "1K-3K": (8, Decimal("12864.95")),
            ">3K": (3, Decimal("11439.00")),
        }

        # Validate financial calculation rules
        cur.execute("""
            SELECT COUNT(*) n
            FROM Fact_Rx_Sales f
            JOIN Dim_Product p
                ON f.product_sk = p.product_sk
            WHERE
                f.gross_sales_amt <>
                    ROUND(f.trx_qty * p.unit_price, 2)
                OR f.discount_amt <>
                    ROUND(
                        f.gross_sales_amt * p.rebate_pct / 100,
                        2
                    )
                OR f.net_sales_amt <>
                    f.gross_sales_amt - f.discount_amt
                OR NOT (
                    f.nrx_pct <=>
                    ROUND(
                        f.nrx_qty * 100.0 /
                        NULLIF(f.trx_qty, 0),
                        2
                    )
                )
        """)

        financial_errors = cur.fetchone()["n"]

        # Validate total financial amounts
        cur.execute("""
            SELECT
                COUNT(*) total_records,
                SUM(gross_sales_amt) gross,
                SUM(discount_amt) discount,
                SUM(net_sales_amt) net
            FROM Fact_Rx_Sales
        """)

        totals = cur.fetchone()

        totals_ok = (
            totals["total_records"] == 11
            and totals["gross"] == Decimal("27340.00")
            and totals["discount"] == Decimal("3036.05")
            and totals["net"] == Decimal("24303.95")
        )

        ok = band_ok and financial_errors == 0 and totals_ok

        passed += int(ok)

        LOG.info("F-1 stratification %s: %s", "PASS" if band_ok else "FAIL", bands)

        LOG.info("F-1 financial calculation violations: %d", financial_errors)

        LOG.info("F-1 financial totals %s: %s", "PASS" if totals_ok else "FAIL", totals)

        LOG.info("F-1 overall financial validation %s", "PASS" if ok else "FAIL")

        # Final validation summary
        LOG.info("Validation summary %d/7 passed", passed)

        if passed != 7:
            raise RuntimeError("Validation failed")

    finally:
        cur.close()
