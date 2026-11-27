# CSV analysis

Mode — Offline rules

Question — Profile the sales dataset, check quality and chart the total amount by region\.

Profile covers 8 rows and 9 columns\. Quality checks examined 8 data rows\. Aggregated 8 input rows into 2 group\(s\)\. The displayed groups omit 1 missing metric contribution\(s\)\. The chart displays 2 plotted values\.

- **Data rows** — 8 (evidence `5e189e54f819433a98d19ae1cae1fdb8`)
- **Columns** — 9 (evidence `5e189e54f819433a98d19ae1cae1fdb8`)
- **Missing** — 3 (evidence `840398582cd542878290f3b0fe176758`)
- **Full row duplicates** — 0 (evidence `840398582cd542878290f3b0fe176758`)
- **Missing key** — 0 (evidence `840398582cd542878290f3b0fe176758`)
- **Key duplicates** — 0 (evidence `840398582cd542878290f3b0fe176758`)
- **Groups** — 2 (evidence `adacd2d1ea774cfc802156f7d9b055c1`)

## Table 1
Evidence `5e189e54f819433a98d19ae1cae1fdb8`
| order\_id | date | region | product | units | amount | status | customer | notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| O1 | 2026\-01\-01 | DE | Alpha | 2 | 20\.00 | paid | C1 | normal |
| O2 | 2026\-01\-02 | DE | Beta | 1 | 30\.00 | paid | C2 | normal |
| O3 | 2026\-01\-03 | AZ | Alpha | 3 | 30\.00 | pending | C3 | normal |
| O4 | 2026\-01\-04 | DE | Alpha | 0 | 0\.00 | cancelled | C1 | normal |
| O5 | 2026\-01\-05 | AZ | Beta | 2 | 60\.00 | paid | C4 | normal |
| O6 | 2026\-01\-06 | DE | Beta | null | null | pending | C5 | missing units and amount |
| O7 | 2026\-01\-07 | AZ | Alpha | 1 | 10\.00 | paid | null | missing customer |
| O8 | 2026\-01\-08 | DE | Alpha | 2 | 20\.00 | paid | C2 | \=SUM\(1,1\) |

## Table 2
Evidence `adacd2d1ea774cfc802156f7d9b055c1`
| region | total\_amount |
| --- | --- |
| AZ | 100\.00 |
| DE | 70\.00 |

## Charts

- Sales amount by region (bar, evidence `87e805bfaa7d459bb28636a9bdf1d56b`, 0 missing)

## Evidence

- `5e189e54f819433a98d19ae1cae1fdb8` · describe\_dataset · 8 rows
- `840398582cd542878290f3b0fe176758` · check\_quality · 8 rows
- `adacd2d1ea774cfc802156f7d9b055c1` · aggregate · 8 rows
- `87e805bfaa7d459bb28636a9bdf1d56b` · make\_chart · 8 rows
