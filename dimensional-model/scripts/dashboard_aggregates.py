"""Precalcula los agregados del dashboard de Swell Co. (RN26).

Lee la base del modelo dimensional en solo lectura, agrega fct_sales una vez y escribe varios JSON
pequeños. Comprueba que cada salida cuadra con la tabla de hechos antes de darla por buena.

Uso:  uv run python dimensional-model/scripts/dashboard_aggregates.py
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
DB = os.environ.get("DM_DB", str(ROOT / "data" / "dimensional_v2.duckdb"))
OUT = Path(os.environ.get("DASHBOARD_OUT", str(ROOT / "data" / "dashboard")))
OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect(DB, read_only=True)
con.execute("set memory_limit='4GB'; set threads=4; set preserve_insertion_order=false")
con.execute(f"set temp_directory='{ROOT / 'data' / 'tmp'}'")

def write(name: str, payload: dict) -> None:
    data = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "synthetic": True, **payload}
    path = OUT / f"{name}.json"
    path.write_text(json.dumps(data, default=str, separators=(",", ":")), encoding="utf-8")
    print(f"{path.name}: {path.stat().st_size / 1024:.0f} KB")


def model_stats() -> dict:
    """Filas y columnas por tabla del modelo, y algunas cifras que explican el diseño."""
    names = [r[0] for r in con.execute(
        "select table_name from duckdb_tables() where schema_name = 'dw' order by 1").fetchall()]
    tables = []
    for name in names:
        if not name.startswith(("fct_", "dim_")):
            continue
        count = con.execute(f'select count(*) from dw."{name}"').fetchone()[0]
        columns = len(con.execute(f'describe dw."{name}"').fetchall())
        tables.append({"table": name, "type": "fact" if name.startswith("fct_") else "dimension",
                       "rows": count, "columns": columns})

    def one(sql: str):
        return con.execute(sql).fetchone()[0]

    return {
        "tables": tables,
        "database_gb": round(os.path.getsize(DB) / 1024**3, 1),
        "products": one("select count(distinct sku) from dw.dim_product"),
        "product_versions": one("select count(*) from dw.dim_product"),
        "inferred_customers": one("select count(*) from dw.dim_customer where is_inferred"),
        "sales_lines_unknown_customer": one("select count(*) from dw.fct_sales where customer_id < 0"),
        "sales_lines_unknown_product": one("select count(*) from dw.fct_sales where product_id < 0"),
        "first_sale_date": one("select min(d.date) from dw.fct_sales f join dw.dim_date d using (date_id)"),
        "last_sale_date": one("select max(d.date) from dw.fct_sales f join dw.dim_date d using (date_id)"),
    }


# --stats-only: solo las estadísticas del modelo, sin repetir la agregación grande
if "--stats-only" in sys.argv:
    write("model-stats", model_stats())
    sys.exit()

# Un solo recorrido de fct_sales, al grano más fino que usa el dashboard
con.execute("""
create temp table base as
select d.month_start,
       coalesce(m.country_name, 'Unknown')  as market,
       coalesce(c.channel_name, 'Unknown')  as channel,
       coalesce(p.product_line, 'Unknown')  as product_line,
       f.product_id,
       count(*) as sales_lines, sum(f.units) as units,
       sum(f.gross_amount) as gross, sum(f.discount_amount) as discount, sum(f.sales_amount) as sales
from dw.fct_sales f
left join dw.dim_date d    using (date_id)
left join dw.dim_market m  on m.market_id = f.market_id
left join dw.dim_channel c on c.channel_id = f.channel_id
left join dw.dim_product p on p.product_id = f.product_id
group by all
""")


def rows(sql: str) -> dict:
    """Formato compacto: nombres de columna una vez y filas como listas."""
    result = con.execute(sql)
    cols = [c[0] for c in result.description]
    return {"columns": cols, "rows": [list(r) for r in result.fetchall()]}


def num(expr: str) -> str:
    return f"round(sum({expr}), 2)::double"


measures = f"sum(sales_lines)::bigint as sales_lines, sum(units)::bigint as units, {num('gross')} as gross, {num('discount')} as discount, {num('sales')} as sales"

monthly = rows(f"""select strftime(month_start, '%Y-%m') as month, market, channel, product_line, {measures}
                   from base group by all order by all""")

budget = rows(f"""
with actual as (
    select strftime(month_start, '%Y-%m') as month, market, channel, product_line, sum(sales) as actual
    from base group by all
), plan as (
    select strftime(d.month_start, '%Y-%m') as month, m.country_name as market, c.channel_name as channel,
           l.product_line, sum(b.budget_amount) as budget
    from dw.fct_budget b
    join dw.dim_date d using (date_id)
    join dw.dim_market m using (market_id)
    join dw.dim_channel c using (channel_id)
    join dw.dim_product_line l using (product_line_id)
    group by all
)
select month, market, channel, product_line,
       round(coalesce(actual, 0), 2)::double as actual, round(coalesce(budget, 0), 2)::double as budget
from actual full join plan using (month, market, channel, product_line)
order by all
""")

top = rows(f"""
select p.sku, arg_max(p.product_name, p.valid_from) as product_name, arg_max(p.product_line, p.valid_from) as product_line,
       sum(b.units)::bigint as units, {num('b.sales')} as sales
from base b join dw.dim_product p using (product_id)
group by p.sku order by sales desc limit 25
""")

# Top 15 por cada combinación de filtros (año, mercado, canal, línea), para que el dashboard lo filtre.
# "All" marca un filtro sin aplicar.
con.execute("""
create temp table sku_sales as
select year(b.month_start)::varchar as year, b.market, b.channel, b.product_line as line, p.sku, sum(b.sales) as sales
from base b join dw.dim_product p using (product_id)
group by all
""")
ranked = con.execute("""
with combos as (
    select coalesce(year, 'All') as year, coalesce(market, 'All') as market,
           coalesce(channel, 'All') as channel, coalesce(line, 'All') as line, sku, sum(sales) as sales
    from sku_sales group by cube (year, market, channel, line), sku
)
select year, market, channel, line, sku, round(sales, 2)::double
from combos
qualify row_number() over (partition by year, market, channel, line order by sales desc, sku) <= 15
order by year, market, channel, line, sales desc, sku
""").fetchall()
names = dict(con.execute("select sku, arg_max(product_name, valid_from) from dw.dim_product group by sku").fetchall())
skus = sorted({r[4] for r in ranked})
position = {sku: i for i, sku in enumerate(skus)}
by_filter: dict[str, list] = {}
for year, market, channel, line, sku, amount in ranked:
    by_filter.setdefault(f"{year}|{market}|{channel}|{line}", []).append([position[sku], amount])
top["currency"] = "EUR"
top["products"] = [[sku, names[sku]] for sku in skus]
top["by_filter"] = by_filter

# Cuadre: las salidas deben sumar lo mismo que la tabla de hechos
lines, units, sales = con.execute("select count(*), sum(units), sum(sales_amount) from dw.fct_sales").fetchone()
cols = monthly["columns"]
got_lines = sum(r[cols.index("sales_lines")] for r in monthly["rows"])
got_units = sum(r[cols.index("units")] for r in monthly["rows"])
got_sales = sum(r[cols.index("sales")] for r in monthly["rows"])
assert got_lines == lines, (got_lines, lines)
assert got_units == units, (got_units, units)
assert abs(got_sales - float(sales)) < len(monthly["rows"]) * 0.01, (got_sales, sales)
assert not any(r[0] is None for r in monthly["rows"]), "hay ventas sin fecha en dim_date"

plan_total = float(con.execute("select sum(budget_amount) from dw.fct_budget").fetchone()[0])
got_plan = sum(r[budget["columns"].index("budget")] for r in budget["rows"])
assert abs(got_plan - plan_total) < len(budget["rows"]) * 0.01, (got_plan, plan_total)

# La combinación sin filtros debe coincidir con el top global
i_sku, i_sales = top["columns"].index("sku"), top["columns"].index("sales")
overall = by_filter["All|All|All|All"]
assert [skus[i] for i, _ in overall] == [r[i_sku] for r in top["rows"][:15]], "el top sin filtros no coincide"
assert all(abs(v - r[i_sales]) < 1 for (_, v), r in zip(overall, top["rows"])), "importes del top no coinciden"

write("kpis", {"sales_lines": lines, "units": int(units), "sales": round(float(sales), 2),
               "budget": round(plan_total, 2), "first_month": monthly["rows"][0][0],
               "last_month": monthly["rows"][-1][0]})
write("monthly", monthly)
write("budget", budget)
write("top-products", top)
write("model-stats", model_stats())
print("cuadre correcto")
