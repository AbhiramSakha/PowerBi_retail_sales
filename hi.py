import pandas as pd
s = pd.read_csv("data/processed/sales_clean.csv", dtype={"InvoiceNo": str})
r = pd.read_csv("data/processed/returns.csv", dtype={"InvoiceNo": str})
print(r[r.Quantity.abs().isin([80995, 74215])][["InvoiceNo", "InvoiceDate", "Quantity", "CustomerID"]])
print(s[s.InvoiceNo.isin(["581483", "541431"])][["InvoiceNo", "InvoiceDate", "CustomerID"]].drop_duplicates())
print("No-customer revenue share:", s.loc[~s.HasCustomer, "Revenue"].sum() / s.Revenue.sum())