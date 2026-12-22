###############################################################################
# Script Name: etl_dim_hcp.py
# Objective: Builds the HCP dimension history and coordinates the case-study ETL.
# Created by: Rahul V
# Created date: 2026-12-19
# Modified date: 2026-12-21
# Modified by: Rahul V
# Comments: Implements watermark-based Day 1/Day 2 loading and SCD Type 2.
###############################################################################
# Pseudocode:
# 1. Read and cleanse HCP source records; keep the latest modified row per HCP.
# 2. Seed schema, unknown HCP member, and baseline watermark.
# 3. Load Day 1 unique HCPs and advance the created/modified watermarks.
# 4. Select Day 2 rows beyond either watermark.
# 5. Expire changed HCP versions and insert new active versions effective Dec 6.
# 6. Insert newly discovered HCPs and advance watermarks.
# 7. Coordinate product/fact loading, validation, and evidence exports by phase.
###############################################################################
###############################################################################
# Step 1: Import CSV, dates, logging, path, cleansing, connection, and downstream ETL helpers.
###############################################################################
from pathlib import Path
import csv
import logging
from datetime import datetime
from cleansing import hcp, product
from db_connector import ROOT, load_config, connect, setup_logging
from etl_fact_sales import load_products, load_facts, validate, snapshot, export_table

###############################################################################
# Step 2: Set logger, effective-date boundaries, open end date, and tracked SCD2 attributes.
###############################################################################
LOG = logging.getLogger("commercial_pharma")
OPEN = "9999-12-31 23:59:59"
START = "2026-12-06 00:00:00"
END = "2026-12-05 23:59:59"
TRACKED = ("territory_code", "tier", "specialty", "clinic_city")


###############################################################################
# Step 3: Read, cleanse, and deterministically deduplicate HCP source rows by modified time.
###############################################################################
def read_hcps(path):
    rows = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.DictReader(f):
            r = hcp(raw)
            k = r["hcp_id"]
            if k not in rows or r["modified_date"] > rows[k]["modified_date"]:
                rows[k] = r
    return list(rows.values())


###############################################################################
# Step 4: Insert a cleansed HCP dimension version with its effective-date range.
###############################################################################
def put_hcp(cur, r, start=None):
    cur.execute(
        """INSERT INTO Dim_HCP(hcp_id,npi,full_name,specialty,clinic_city,territory_code,tier,email,eff_start_date,eff_end_date,is_current,created_date,modified_date) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,%s)""",
        (
            r["hcp_id"],
            r["npi"],
            r["full_name"],
            r["specialty"],
            r["clinic_city"],
            r["territory_code"],
            r["tier"],
            r["email"],
            start or r["created_date"],
            OPEN,
            r["created_date"],
            r["modified_date"],
        ),
    )


###############################################################################
# Step 5: Load the Day 1 baseline and advance the HCP watermarks transactionally.
###############################################################################
def load_day1(conn, path):
    rows = read_hcps(path)
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM Dim_HCP WHERE hcp_id<>'UNKNOWN'")
        if cur.fetchone()[0]:
            raise RuntimeError("Day 1 requires an empty HCP dimension; use --reset")
        for r in rows:
            put_hcp(cur, r)
        cur.execute(
            "UPDATE control_table SET max_created_date=%s,max_modified_date=%s WHERE table_id='Dim_HCP'",
            (
                max(r["created_date"] for r in rows),
                max(r["modified_date"] for r in rows),
            ),
        )
        conn.commit()
        LOG.info(
            "Day 1 completed. Read %d rows; loaded %d unique HCPs.",
            sum(1 for _ in open(path, encoding="utf-8-sig")) - 1,
            len(rows),
        )
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


###############################################################################
# Step 6: Filter Day 2 rows by watermark, expire changed versions, add new versions/entities.
###############################################################################
def load_day2(conn, path):
    rows = read_hcps(path)
    cur = conn.cursor(dictionary=True)
    changes = new = 0
    try:
        cur.execute(
            "SELECT max_created_date,max_modified_date FROM control_table WHERE table_id='Dim_HCP'"
        )
        wm = cur.fetchone()
        if not wm:
            raise RuntimeError("Missing Dim_HCP watermark; run init first")
        delta = [
            r
            for r in rows
            if r["created_date"] > wm["max_created_date"]
            or r["modified_date"] > wm["max_modified_date"]
        ]
        for r in delta:
            cur.execute(
                "SELECT * FROM Dim_HCP WHERE hcp_id=%s AND is_current=1", (r["hcp_id"],)
            )
            old = cur.fetchone()
            if not old:
                put_hcp(
                    cur,
                    r,
                    START
                    if r["created_date"].strftime("%Y-%m-%d %H:%M:%S") < START
                    else None,
                )
                new += 1
            elif any(old[c] != r[c] for c in TRACKED):
                cur.execute(
                    "UPDATE Dim_HCP SET is_current=0,eff_end_date=%s WHERE hcp_sk=%s",
                    (END, old["hcp_sk"]),
                )
                put_hcp(cur, r, START)
                changes += 1
            else:
                cur.execute(
                    "UPDATE Dim_HCP SET npi=%s,full_name=%s,email=%s,modified_date=%s WHERE hcp_sk=%s",
                    (
                        r["npi"],
                        r["full_name"],
                        r["email"],
                        r["modified_date"],
                        old["hcp_sk"],
                    ),
                )
        cur.execute(
            "UPDATE control_table SET max_created_date=%s,max_modified_date=%s WHERE table_id='Dim_HCP'",
            (
                max(r["created_date"] for r in rows),
                max(r["modified_date"] for r in rows),
            ),
        )
        conn.commit()
        LOG.info(
            "Day 2 completed. Delta=%d; SCD2 changes=%d; new HCPs=%d.",
            len(delta),
            changes,
            new,
        )
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


###############################################################################
# Step 7: Create MySQL tables and seed the unknown HCP and initial watermark.
###############################################################################
def initialize(conn, reset):
    cur = conn.cursor()
    try:
        if reset:
            for t in ("Fact_Rx_Sales", "Dim_Product", "control_table", "Dim_HCP"):
                cur.execute(f"DROP TABLE IF EXISTS {t}")
        for stmt in (
            (ROOT / "ddl" / "01_create_tables.sql")
            .read_text(encoding="utf-8-sig")
            .split(";")
        ):
            q = stmt.strip()
            if q and not q.upper().startswith(("CREATE DATABASE", "USE ")):
                cur.execute(q)
        for stmt in (
            (ROOT / "ddl" / "02_seed_control.sql")
            .read_text(encoding="utf-8-sig")
            .split(";")
        ):
            q = stmt.strip()
            if q and not q.upper().startswith("USE "):
                cur.execute(q)
        # Upgrade databases created before load_db was added. The column records
        # the row creation/load timestamp on each warehouse row.
        for table in ("Dim_HCP", "Dim_Product", "Fact_Rx_Sales", "control_table"):
            cur.execute(
                "SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND COLUMN_NAME='load_db'",
                (table,),
            )
            if cur.fetchone()[0] == 0:
                cur.execute(
                    f"ALTER TABLE {table} ADD COLUMN load_db DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"
                )
                LOG.info("Added load_db timestamp column to %s.", table)
        conn.commit()
        LOG.info("Schema initialized and unknown HCP/watermark seeded.")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


###############################################################################
# Step 8: Coordinate requested data-processing phase and log its outcome.
###############################################################################
def main():
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument(
        "--phase",
        choices=[
            "init",
            "day1",
            "day2",
            "product",
            "facts",
            "validate",
            "evidence",
            "all",
        ],
        default="all",
    )
    p.add_argument("--reset", action="store_true")
    a = p.parse_args()
    setup_logging("etl_dim_hcp.py")
    LOG.info(
        "etl_dim_hcp.py started at %s", datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    )
    cfg = load_config()
    data = ROOT / cfg["etl"].get("data_dir", "data")
    conn = connect()
    files = cfg["etl"]
    try:
        if a.phase in ("init", "all"):
            initialize(conn, a.reset)
        if a.phase in ("day1", "all"):
            load_day1(
                conn, data / files.get("day1_hcp_file", "src_hcp_master_day1.csv")
            )
            export_table(conn, "control_table", "control_before_day2.csv")
        if a.phase in ("day2", "all"):
            load_day2(
                conn, data / files.get("day2_hcp_file", "src_hcp_master_day2.csv")
            )
            export_table(conn, "control_table", "control_after_day2.csv")
        if a.phase in ("product", "all"):
            load_products(
                conn, data / files.get("product_file", "src_product_master.csv")
            )
        if a.phase in ("facts", "all"):
            load_facts(conn, data / files.get("rx_file", "src_rx_sales.csv"))
        if a.phase in ("validate", "all"):
            validate(conn)
        if a.phase == "evidence":
            snapshot(conn)
        LOG.info("Status: SUCCESS")
    except Exception:
        conn.rollback()
        LOG.exception("Status: FAILED")
        raise
    finally:
        conn.close()
        LOG.info(
            "etl_dim_hcp.py completed at %s",
            datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        )


if __name__ == "__main__":
    main()
