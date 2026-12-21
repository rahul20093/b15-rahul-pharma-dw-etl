###############################################################################
# Script Name: cleansing.py
# Objective: Applies reusable cleansing rules to HCP and product source records.
# Created by: Rahul V
# Created date: 2026-12-19
# Modified date: 2026-12-21
# Modified by: Rahul V
# Comments: Normalizes text and assigns specification-approved defaults.
###############################################################################
# Pseudocode:
# 1. Collapse repeated whitespace and trim source text values.
# 2. Standardize HCP identifiers, names, NPI, specialty, city, territory, and tier.
# 3. Validate and lowercase email addresses; use the unknown email default if invalid.
# 4. Parse source timestamps into database-ready date-time values.
# 5. Standardize product ID, brand, therapeutic area, price, rebate, and launch date.
###############################################################################
###############################################################################
# Step 1: Import regular-expression and date utilities used by cleansing functions.
###############################################################################
import re
from datetime import datetime, date

###############################################################################
# Step 2: Define the email syntax rule used to validate HCP email values.
###############################################################################
EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)


###############################################################################
# Step 3: Trim and collapse whitespace consistently across source strings.
###############################################################################
def text(v):
    return re.sub(r"\s+", " ", str(v or "")).strip()


###############################################################################
# Step 4: Apply title casing and a supplied default for empty values.
###############################################################################
def title(v, default):
    v = text(v)
    return re.sub(r"[.,;:]+$", "", v.title()).strip() if v else default


###############################################################################
# Step 5: Lowercase and validate email; substitute the approved default when invalid.
###############################################################################
def email(v):
    v = text(v).lower()
    return v if EMAIL_RE.fullmatch(v) else "not_provided@unknown.com"


###############################################################################
# Step 6: Map one raw HCP row to the cleansed dimension attributes and parsed timestamps.
###############################################################################
def hcp(r):
    return dict(
        hcp_id=text(r["hcp_id"]).upper(),
        npi=text(r.get("npi")).upper() or "UNKNOWN",
        full_name=title(r.get("full_name"), "Unknown"),
        specialty=text(r.get("specialty")).upper() or "GENERAL PRACTICE",
        clinic_city=title(r.get("clinic_city"), "Unknown"),
        territory_code=text(r.get("territory_code")).upper() or "UNASSIGNED",
        tier=title(r.get("tier"), "Standard"),
        email=email(r.get("email")),
        created_date=datetime.strptime(text(r["created_date"]), "%Y-%m-%d %H:%M:%S"),
        modified_date=datetime.strptime(text(r["modified_date"]), "%Y-%m-%d %H:%M:%S"),
    )


###############################################################################
# Step 7: Map one raw product row, validate price, default rebate, and derive launch year.
###############################################################################
def product(r):
    d = date.fromisoformat(text(r["launch_date"]))
    price = float(r["unit_price"])
    rebate = float(text(r.get("rebate_pct")) or 0)
    if price <= 0:
        raise ValueError("unit_price must be positive")
    return dict(
        product_id=text(r["product_id"]).upper(),
        brand_name=title(r.get("brand_name"), "Unknown"),
        therapeutic_area=text(r.get("therapeutic_area")).upper() or "UNKNOWN",
        unit_price=price,
        rebate_pct=rebate,
        launch_date=d,
        launch_year=d.year,
    )
