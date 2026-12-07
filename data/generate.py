"""Genera los datos sintéticos de Swell Co., una marca de surf ficticia.

Crea `data/swellco.duckdb` (fuente común para dbt y Cube) y exporta cada tabla a `data/parquet/`
(para importarla en Power BI). Es determinista: la misma semilla da siempre los mismos datos.

Modelo en estrella:
  dim_market   país → región, hemisferio (la estacionalidad depende de él)
  dim_product  SKU → línea de producto → categoría (hardgoods / softgoods)
  dim_channel  Retail (tiendas propias), E-commerce, Wholesale (sell-in a surf shops)
  fct_sales    ventas mensuales por país, SKU y canal (unidades y ventas netas en EUR), ene-2021 a nov-2026
  fct_budget   presupuesto mensual por país y LÍNEA de producto (otra granularidad), 2021-2026
  fct_cost     coste unitario estándar por SKU y año. Existe en la base de datos, pero NO se modela
               en las capas semánticas: es la trampa del "margen".

Uso: uv run data/generate.py
"""

import csv
import math
import random
from pathlib import Path

import duckdb

SEED = 42
DATA = Path(__file__).parent
DB = DATA / "swellco.duckdb"
PARQUET = DATA / "parquet"

# país, nombre, región, hemisferio, tamaño de mercado relativo, índice de precio
MARKETS = [
    ("ES", "Spain", "Europe", "N", 1.0, 1.00),
    ("PT", "Portugal", "Europe", "N", 0.7, 0.95),
    ("FR", "France", "Europe", "N", 1.2, 1.05),
    ("GB", "United Kingdom", "Europe", "N", 0.9, 1.10),
    ("US", "United States", "North America", "N", 2.5, 1.10),
    ("MX", "Mexico", "Latin America", "N", 0.6, 0.85),
    ("BR", "Brazil", "Latin America", "S", 1.3, 0.80),
    ("CL", "Chile", "Latin America", "S", 0.4, 0.90),
    ("PE", "Peru", "Latin America", "S", 0.5, 0.85),
    ("AU", "Australia", "Asia-Pacific", "S", 2.0, 1.15),
    ("ID", "Indonesia", "Asia-Pacific", "S", 0.8, 0.75),
    ("JP", "Japan", "Asia-Pacific", "N", 1.1, 1.20),
]

# SKU, producto, línea, categoría, precio de venta (EUR), unidades base/mes en un mercado de tamaño 1, coste/precio
PRODUCTS = [
    ("SB-001", "Shortboard Pro 6'0", "Shortboards", "Hardgoods", 690, 18, 0.45),
    ("SB-002", "Fish 5'8", "Shortboards", "Hardgoods", 650, 14, 0.45),
    ("SB-003", "Step-Up 6'4", "Shortboards", "Hardgoods", 740, 6, 0.47),
    ("LB-001", "Longboard Classic 9'2", "Longboards", "Hardgoods", 920, 8, 0.48),
    ("LB-002", "Noserider 9'6", "Longboards", "Hardgoods", 980, 5, 0.50),
    ("ST-001", "Softtop 7'0", "Softtops", "Hardgoods", 290, 25, 0.40),
    ("ST-002", "Softtop 8'0", "Softtops", "Hardgoods", 320, 20, 0.40),
    ("FL-001", "Thruster Fin Set", "Fins & Leashes", "Hardgoods", 69, 60, 0.30),
    ("FL-002", "Twin Fin Set", "Fins & Leashes", "Hardgoods", 59, 35, 0.30),
    ("FL-003", "Comp Leash 6'", "Fins & Leashes", "Hardgoods", 39, 80, 0.25),
    ("FL-004", "Longboard Leash 9'", "Fins & Leashes", "Hardgoods", 45, 30, 0.25),
    ("TW-001", "Traction Pad", "Traction & Wax", "Hardgoods", 35, 70, 0.20),
    ("TW-002", "Surf Wax 4-Pack", "Traction & Wax", "Hardgoods", 12, 200, 0.20),
    ("WS-001", "Fullsuit 3/2", "Wetsuits", "Softgoods", 260, 30, 0.42),
    ("WS-002", "Fullsuit 4/3", "Wetsuits", "Softgoods", 310, 22, 0.42),
    ("WS-003", "Hooded 5/4", "Wetsuits", "Softgoods", 390, 8, 0.45),
    ("WS-004", "Springsuit 2mm", "Wetsuits", "Softgoods", 150, 25, 0.38),
    ("BS-001", "Boardshort Classic", "Boardshorts", "Softgoods", 55, 70, 0.30),
    ("BS-002", "Boardshort Performance", "Boardshorts", "Softgoods", 75, 45, 0.32),
    ("AP-001", "Logo Tee", "Apparel", "Softgoods", 29, 120, 0.25),
    ("AP-002", "Hoodie", "Apparel", "Softgoods", 69, 50, 0.30),
    ("AP-003", "Cap", "Apparel", "Softgoods", 25, 60, 0.22),
    ("AP-004", "Poncho Towel", "Apparel", "Softgoods", 49, 35, 0.28),
]

# canal, descripción, factor de precio neto (wholesale vende con descuento a las tiendas)
CHANNELS = [
    ("Retail", "Own surf stores", 1.00),
    ("E-commerce", "Online store", 0.97),
    ("Wholesale", "Sell-in to independent surf shops", 0.58),
]

# Reparto por canal: el e-commerce gana peso cada año a costa del retail
def channel_share(channel: str, year: int) -> float:
    t = year - 2021
    return {"Retail": 0.42 - 0.03 * t, "E-commerce": 0.13 + 0.03 * t, "Wholesale": 0.45}[channel]

# Tendencia anual de la marca (2023 flojo, como mucha industria tras el boom pospandemia)
TREND = {2021: 1.00, 2022: 1.12, 2023: 1.04, 2024: 1.10, 2025: 1.18, 2026: 1.24}

def seasonality(month: int, hemisphere: str, line: str) -> float:
    """Pico en verano (jul en el norte, ene en el sur); los trajes de neopreno gruesos, al revés."""
    peak = 7 if hemisphere == "N" else 1
    summer = math.cos(2 * math.pi * (month - peak) / 12)  # 1 en pleno verano, -1 en pleno invierno
    if line == "Wetsuits":
        return 1.0 - 0.25 * summer  # más trajes en invierno
    if line in ("Boardshorts", "Softtops"):
        return 1.0 + 0.55 * summer  # muy veraniegos
    return 1.0 + 0.30 * summer


def months():
    for year in range(2021, 2027):
        for month in range(1, 13):
            yield year, month


def main() -> None:
    rnd = random.Random(SEED)
    PARQUET.mkdir(exist_ok=True)
    tmp = DATA / "tmp"
    tmp.mkdir(exist_ok=True)

    sales, budget = [], {}
    for year, month in months():
        for code, _, _, hemi, size, price_idx in MARKETS:
            for sku, _, line, _, price, base_units, _ in PRODUCTS:
                expected_line_sales = 0.0
                for channel, _, price_factor in CHANNELS:
                    mu = base_units * size * channel_share(channel, year) * seasonality(month, hemi, line) * TREND[year]
                    net_price = price * price_idx * price_factor
                    expected_line_sales += mu * net_price
                    # las ventas reales llegan hasta noviembre de 2026; diciembre de 2026 solo tiene presupuesto
                    if (year, month) <= (2026, 11):
                        units = max(0, round(mu * rnd.gauss(1.0, 0.18)))
                        if units:
                            discount = rnd.uniform(0.0, 0.08)  # promociones del mes
                            sales.append((f"{year}-{month:02d}-01", code, sku, channel, units,
                                          round(units * net_price * (1 - discount), 2)))
                key = (f"{year}-{month:02d}-01", code, line)
                budget[key] = budget.get(key, 0.0) + expected_line_sales

    # Presupuesto: lo esperado con un sesgo por año (2023 se presupuestó con optimismo) y algo de ruido
    bias = {2021: 1.02, 2022: 0.98, 2023: 1.10, 2024: 1.03, 2025: 0.99, 2026: 1.02}
    budget_rows = [(m, c, l, round(v * bias[int(m[:4])] * rnd.gauss(1.0, 0.04), 2)) for (m, c, l), v in sorted(budget.items())]

    # Coste unitario estándar por año (sube con la inflación)
    cost_rows = [(sku, year, round(price * ratio * (1 + 0.035 * (year - 2021)), 2))
                 for sku, _, _, _, price, _, ratio in PRODUCTS for year in range(2021, 2027)]

    def write_csv(name, header, rows):
        path = tmp / f"{name}.csv"
        with path.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        return path

    DB.unlink(missing_ok=True)
    con = duckdb.connect(str(DB))
    con.execute("CREATE TABLE dim_market (country_code VARCHAR PRIMARY KEY, country VARCHAR, region VARCHAR, hemisphere VARCHAR)")
    con.executemany("INSERT INTO dim_market VALUES (?, ?, ?, ?)", [m[:3] + ("Northern" if m[3] == "N" else "Southern",) for m in MARKETS])
    con.execute("CREATE TABLE dim_product (sku VARCHAR PRIMARY KEY, product_name VARCHAR, product_line VARCHAR, category VARCHAR, list_price DECIMAL(10,2))")
    con.executemany("INSERT INTO dim_product VALUES (?, ?, ?, ?, ?)", [p[:5] for p in PRODUCTS])
    con.execute("CREATE TABLE dim_channel (channel VARCHAR PRIMARY KEY, description VARCHAR)")
    con.executemany("INSERT INTO dim_channel VALUES (?, ?)", [c[:2] for c in CHANNELS])

    loads = {
        "fct_sales": (["month", "country_code", "sku", "channel", "units", "net_sales"], sales,
                      "month DATE, country_code VARCHAR, sku VARCHAR, channel VARCHAR, units INTEGER, net_sales DECIMAL(14,2)"),
        "fct_budget": (["month", "country_code", "product_line", "budget_net_sales"], budget_rows,
                       "month DATE, country_code VARCHAR, product_line VARCHAR, budget_net_sales DECIMAL(14,2)"),
        "fct_cost": (["sku", "year", "unit_cost"], cost_rows,
                     "sku VARCHAR, year INTEGER, unit_cost DECIMAL(10,2)"),
    }
    for name, (header, rows, ddl) in loads.items():
        path = write_csv(name, header, rows)
        con.execute(f"CREATE TABLE {name} ({ddl})")
        con.execute(f"COPY {name} FROM '{path}' (HEADER)")
        path.unlink()
    tmp.rmdir()

    for (table,) in con.execute("SELECT table_name FROM information_schema.tables ORDER BY 1").fetchall():
        con.execute(f"COPY {table} TO '{PARQUET / (table + '.parquet')}' (FORMAT PARQUET)")
        n = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        print(f"{table:12s} {n:>7,} filas")
    con.close()


if __name__ == "__main__":
    main()
