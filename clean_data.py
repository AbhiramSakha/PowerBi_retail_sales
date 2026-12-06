"""
Online Retail - data cleaning pipeline (Day 2)

Usage:  python clean_data.py ["Online Retail.xlsx"]
Output: data/processed/sales_clean.csv      product sales (Power BI fact table)
        data/processed/returns.csv          cancelled product lines (return analysis)
        data/processed/excluded_rows.csv    everything removed, with a Reason (audit trail)
        data/processed/cleaning_log.csv     row counts per step (README evidence)
"""
import sys
from pathlib import Path

import pandas as pd

RAW = sys.argv[1] if len(sys.argv) > 1 else "Online Retail.xlsx"
OUT = Path("data/processed")
OUT.mkdir(parents=True, exist_ok=True)

log = []


def step(name, rows):
    log.append({"step": name, "rows": rows})
    print(f"{name:<52}{rows:>10,}")


# 1. Load ------------------------------------------------------------------
df = pd.read_excel(RAW, dtype={"InvoiceNo": str, "StockCode": str})
raw_rows = len(df)
step("Raw rows", raw_rows)

# 2. Standardise text, then drop exact duplicates ---------------------------
df["StockCode"] = df["StockCode"].str.strip().str.upper()
df["Description"] = df["Description"].str.strip()
before = len(df)
df = df.drop_duplicates()
dupes_removed = before - len(df)
step("Removed exact duplicate rows", dupes_removed)

# 3. Fill missing descriptions from the same StockCode ------------------------
desc_map = (
    df.dropna(subset=["Description"])
    .groupby("StockCode")["Description"]
    .agg(lambda s: s.mode().iat[0])
)
missing_before = df["Description"].isna().sum()
df["Description"] = df["Description"].fillna(df["StockCode"].map(desc_map))
step("Descriptions filled from StockCode", int(missing_before - df["Description"].isna().sum()))

# 4. Derived fields ---------------------------------------------------------
df["Revenue"] = (df["Quantity"] * df["UnitPrice"]).round(2)
df["IsCancel"] = df["InvoiceNo"].str.startswith("C")
df["IsProduct"] = df["StockCode"].str.match(r"^\d{5}")  # real products start with 5 digits

# 5. Split into sales / returns / excluded ----------------------------------
non_product = df[~df["IsProduct"]].assign(Reason="Non-product code (postage, fees, manual, etc.)")
prod = df[df["IsProduct"]]

returns = prod[prod["IsCancel"]]
rest = prod[~prod["IsCancel"]]

invalid = rest[(rest["Quantity"] <= 0) | (rest["UnitPrice"] <= 0)].assign(
    Reason="Non-positive quantity or price (adjustment / write-off)"
)
sales = rest[(rest["Quantity"] > 0) & (rest["UnitPrice"] > 0)].copy()

# 5b. Orders reversed within 24h (same customer, product, quantity) ------------
# These are entry errors, not real sales or real returns, so both sides are excluded.
REVERSAL_WINDOW = pd.Timedelta(hours=24)
r = returns.dropna(subset=["CustomerID"]).assign(QtyAbs=lambda d: d["Quantity"].abs())
r = r.reset_index().rename(columns={"index": "RetIdx"}).sort_values("InvoiceDate")
s = sales.dropna(subset=["CustomerID"]).assign(QtyAbs=lambda d: d["Quantity"])
s = s.reset_index().rename(columns={"index": "SaleIdx"}).sort_values("InvoiceDate")
m = pd.merge_asof(
    r[["RetIdx", "InvoiceDate", "CustomerID", "StockCode", "QtyAbs"]],
    s[["SaleIdx", "InvoiceDate", "CustomerID", "StockCode", "QtyAbs"]],
    on="InvoiceDate", by=["CustomerID", "StockCode", "QtyAbs"],
    direction="backward", tolerance=REVERSAL_WINDOW,
).dropna(subset=["SaleIdx"]).drop_duplicates("SaleIdx").drop_duplicates("RetIdx")

rev_sales = sales.loc[m["SaleIdx"].astype(int)].assign(Reason="Order reversed within 24h (sale side)")
rev_returns = returns.loc[m["RetIdx"].astype(int)].assign(Reason="Order reversed within 24h (cancel side)")
sales = sales.drop(rev_sales.index)
returns = returns.drop(rev_returns.index)
print(f"\nReversed-within-24h pairs: {len(m):,} | sale value removed: {rev_sales['Revenue'].sum():,.2f}\n")

excluded = pd.concat([non_product, invalid, rev_sales, rev_returns])
step("Excluded: non-product codes", len(non_product))
step("Excluded: non-positive qty/price", len(invalid))
step("Excluded: reversed orders (both sides)", len(rev_sales) + len(rev_returns))
step("Returns (cancelled product lines)", len(returns))
step("Clean sales rows", len(sales))

# 6. Reconciliation: every raw row must be accounted for ----------------------
assert raw_rows == dupes_removed + len(excluded) + len(returns) + len(sales), "Row counts do not reconcile"
print("Reconciliation OK: raw = duplicates + excluded + returns + sales")

# 7. Finish the sales table ---------------------------------------------------
sales["CustomerID"] = sales["CustomerID"].astype("Int64")
sales["HasCustomer"] = sales["CustomerID"].notna()
sales["YearMonth"] = sales["InvoiceDate"].dt.to_period("M").astype(str)
sales["IsPartialMonth"] = sales["YearMonth"] == "2011-12"  # data ends 2011-12-09

# Flag (not remove) extreme lines so you can decide how to treat them
cut = sales["Revenue"].quantile(0.999)
sales["IsLargeLine"] = sales["Revenue"] > cut
print(f"\nLines above 99.9th percentile revenue ({cut:,.2f}): {sales['IsLargeLine'].sum():,} "
      f"= {sales.loc[sales['IsLargeLine'], 'Revenue'].sum() / sales['Revenue'].sum():.1%} of revenue")
print(sales.nlargest(5, "Revenue")[["InvoiceNo", "StockCode", "Description", "Quantity", "UnitPrice", "Revenue"]])

# 8. Headline numbers for the README ------------------------------------------
print(f"\nSales revenue:        {sales['Revenue'].sum():>14,.2f}")
print(f"Returns value:        {returns['Revenue'].sum():>14,.2f}")
print(f"Orders (invoices):    {sales['InvoiceNo'].nunique():>14,}")
print(f"Customers identified: {sales['CustomerID'].nunique():>14,}")
print(f"Rows without customer:{(~sales['HasCustomer']).mean():>14.1%}")

# 9. Save -----------------------------------------------------------------------
sales.to_csv(OUT / "sales_clean.csv", index=False)
returns.to_csv(OUT / "returns.csv", index=False)
excluded.to_csv(OUT / "excluded_rows.csv", index=False)
pd.DataFrame(log).to_csv(OUT / "cleaning_log.csv", index=False)
print(f"\nSaved 4 files to {OUT}/")