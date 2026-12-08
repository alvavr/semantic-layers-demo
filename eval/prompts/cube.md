
## Your semantic layer: Cube

You can query the Cube semantic layer with the command `./cube` in your working directory:

- `./cube meta` — lists the views with their measures and dimensions (names, types and descriptions)
- `./cube query '<json>'` — runs a Cube REST API query and returns the rows

Query format (Cube REST API): `{"measures": [...], "dimensions": [...], "filters": [...], "timeDimensions": [...],
"order": {...}, "limit": n}`. Members are written as `view.member`, e.g. `sales_view.net_sales`.
Examples:

- `./cube query '{"measures":["sales_view.net_sales"],"timeDimensions":[{"dimension":"sales_view.month","granularity":"year","dateRange":["2025-01-01","2025-12-31"]}]}'`
- Filter: `{"member":"sales_view.country","operator":"equals","values":["Spain"]}` (other operators: notEquals,
  contains, gt, lt, set, notSet…)
- Order: `"order":{"sales_view.net_sales":"desc"}`
