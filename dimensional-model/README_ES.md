# Un modelo dimensional completo con dbt: un esquema en estrella con 500 millones de filas

Un esquema en estrella Kimball sobre las ventas de Swell Co. (la marca de surf ficticia de este repositorio),
construido con dbt Core + DuckDB en un mini PC y escalado hasta **500 millones de líneas de venta**. No es un
juguete: reproduce los problemas que hacen difíciles los modelos dimensionales en la vida real (datos que llegan
tarde, cambios retroactivos, duplicados, claves que no pueden cambiar nunca) y muestra cómo resolver y **testear**
cada uno en dbt. También mide el trade-off entre las claves subrogadas enteras de Kimball y las claves hash que son
lo habitual en los proyectos dbt.

> English version (principal): [README.md](README.md). Comandos exactos, tiempos y tamaños: [RESULTS.md](RESULTS.md).

```
raw (sistema origen, scripts/generate.py)        staging (vistas)           marts
  markets, channels, customers,          →   dedup, nulos       →   dim_date            (estática, generada)
  product_versions (fechas efectivas),                               dim_market          (tipo 1)
  sales (500M líneas), budget                                        dim_channel         (tipo 1)
  todas las tablas tienen updated_at                                 dim_customer        (tipo 1 + miembros inferidos)
                                                                     dim_product         (SCD tipo 2)
                                                                     dim_product_line    (rollup reducido)
                                                                     fct_sales           (grano línea, 500M filas)
                                                                     fct_budget          (mes x mercado x línea x canal)
```

## El esquema en estrella

| Tabla | Tipo | Clave subrogada | Clave natural | Notas |
|---|---|---|---|---|
| `dim_date` | estática, generada con `generate_series` | `date_id` = aaaammdd | `date` | 2020-2027 + miembro desconocido |
| `dim_market` | tipo 1 | `market_id` | `country_code` | país → región, hemisferio |
| `dim_channel` | tipo 1 | `channel_id` | `channel_code` | Retail, E-commerce, Wholesale |
| `dim_customer` | tipo 1 + miembros inferidos | `customer_id` | `customer_code` | 1M de clientes a escala completa; -2 = venta anónima |
| `dim_product` | **SCD tipo 2** | `product_id` (uno por versión) | `sku` (+ `valid_from` por versión) | ~1.800 SKUs, ~6.500 versiones: cambios de precio y una reorganización de líneas |
| `dim_product_line` | rollup reducido de `dim_product` | `product_line_id` | `product_line` | el grano del presupuesto |
| `fct_sales` | hecho transaccional, incremental | `sales_line_id` (degenerada) | | 5 claves enteras + 4 medidas aditivas |
| `fct_budget` | hecho periódico a un grano más grueso | (fecha, mercado, línea, canal) | | drill-across con `fct_sales` mediante atributos conformados |

La tabla de hechos guarda **solo claves subrogadas enteras y medidas numéricas aditivas** (`units`, `gross_amount`,
`discount_amount`, `sales_amount`), más `sales_line_id` (una dimensión degenerada: el número de línea del origen,
necesario como clave de merge de la carga incremental). **Ninguna columna de auditoría** en los marts (ni
`updated_at`, ni `_loaded_at`, ni hashes de fila): el estado del incremental vive en una tabla aparte,
`meta.etl_watermarks` (decisión 3), y un test (`assert_no_audit_columns_in_marts`) lo garantiza. Una primera versión
guardaba `source_updated_at` en el hecho: era la columna más grande de la tabla de 500M de filas (2,8 GiB, 28%).

Cada dimensión tiene un **miembro desconocido** con clave `-1` (y `dim_customer` un miembro "no aplica" `-2` para
ventas anónimas). Un hecho cuya clave natural no cruza se carga con `-1` en lugar de perderse (inner join) o quedarse
a nulo (desaparecería de los filtros del BI y descuadraría los totales). Un test comprueba que cada dimensión tiene
exactamente un miembro desconocido.

## Decisiones de diseño

### 1. Claves subrogadas enteras que no cambian nunca

La regla de Kimball es que el hecho referencia a las dimensiones con claves enteras sin significado. Los proyectos dbt
suelen hacer otra cosa: `dbt_utils.generate_surrogate_key()`, un hash MD5 de la clave natural guardado como texto de
32 caracteres. Los hashes son cómodos: se calculan a partir de la propia fila, sin estado y sin lookup, así que el
modelo dbt sigue siendo un `select` puro. Los enteros necesitan **estado** (¿qué ids existen ya?), y dbt está pensado
para modelos sin estado.

Este proyecto muestra cómo tener claves Kimball en dbt igualmente: cada dimensión es un modelo **incremental** que

1. lee solo las filas del origen cambiadas desde la última ejecución (su ventana de marca de agua, ver decisión 3);
2. busca la clave que ya tiene cada clave natural en `{{ this }}` y la conserva;
3. a las claves naturales nuevas les da `max(clave existente) + row_number()`, ordenado por la clave natural
   (determinista);
4. escribe solo esas filas (`delete+insert` sobre la clave subrogada).

Así un id, una vez asignado, no cambia nunca, y el hecho puede guardarlo con seguridad. La macro está en
[macros/keys.sql](macros/keys.sql):

```sql
{{ stable_key('customer_id', 'e.customer_id', 'c.customer_code') }}
-- coalesce(e.customer_id,
--          (select coalesce(max(customer_id), 0) from {{ this }})
--          + row_number() over (partition by e.customer_id is null order by c.customer_code))::INTEGER
```

El precio del estado: **una dimensión no se puede reconstruir desde cero** sin reconstruir los hechos, porque los ids
podrían asignarse de otra forma. Por eso las dimensiones tienen `full_refresh: false`: `dbt build --full-refresh` no
las toca (para reconstruir todo, se borra el fichero DuckDB). Ese es el trade-off real de Kimball: la asignación de
claves forma parte de la historia del almacén, como una secuencia en una base de datos.

¿Por qué molestarse? Porque la clave se guarda en la tabla más grande, una vez por fila. Ver el benchmark: con 500M
de filas las claves enteras ocupan varias veces menos que los hashes y los joins son más rápidos. Y porque una clave
entera puede apuntar a una **versión SCD2**, a un **miembro inferido** o al **miembro desconocido**, cosa que un hash
de la clave natural no puede hacer sin los mismos lookups.

`dim_date` es la excepción aceptada: `date_id` es una clave entera "inteligente" (20261130), porque las fechas no
cambian.

### 2. SCD tipo 2 a partir de fechas efectivas de negocio (y cambios retroactivos)

El origen guarda los atributos de producto en `product_versions`, cada uno con una fecha efectiva **de negocio**
(`effective_from`) y el momento en que se escribió (`updated_at`). El snapshot habitual de dbt construye la historia a
partir del momento en que *se ejecutó* el snapshot (fecha de carga). Eso falla en cuanto un cambio se registra tarde:
si el 20-11-2026 el equipo de precios registra un precio que cambió el 01-03-2025, un snapshot abre una versión el
20-11-2026 y ocho meses de ventas siguen apuntando al precio equivocado.

`dim_product` construye los rangos de validez a partir de las fechas de negocio:

- las versiones se identifican por `(sku, valid_from)`; `valid_to` es el `valid_from` de la versión siguiente
  (exclusivo), o 9999-12-31; `is_current` = la versión abierta;
- en cada ejecución se recalcula **toda la historia de cada SKU cambiado** (es pequeña) y se compara con lo que hay en
  la tabla; solo se escriben las versiones nuevas y las que han cambiado su `valid_to` o sus atributos, conservando
  sus ids;
- un **cambio retroactivo** (una versión nueva con fecha efectiva en el pasado) inserta una fila nueva y acorta el
  `valid_to` de la versión anterior; una **corrección** (mismo `effective_from`, `updated_at` más nuevo) actualiza la
  versión en su sitio, con el mismo `product_id`.

Los hechos tienen que seguirle: `fct_sales` busca la versión del producto vigente en la **fecha de venta** (un join
por rango `sale_date >= valid_from and sale_date < valid_to`) y, en cada ejecución incremental, **re-asigna la
clave** de los hechos existentes de los SKUs cuyas versiones han cambiado (las filas de `product_versions` dentro de la propia ventana de marca de
agua del hecho), desde la fecha efectiva cambiada más antigua. Lo hace desde
el propio hecho (hecho → versión antigua → SKU → versión correcta), sin volver a leer el origen de 500M de filas.

La demo: WS-001-001 recibe, en el lote 1, una versión efectiva el 01-03-2025 con un precio un 20% más bajo. Antes del
lote 1 tenía cuatro versiones; después, cinco, y las ventas entre el 01-03-2025 y el 11-01-2026 pasaron de la versión
3 a la nueva (ver [RESULTS.md](RESULTS.md)). Un test singular,
`assert_sales_point_to_product_version_valid_on_sale_date`, falla si alguna venta apunta a una versión que no estaba
vigente en su fecha: es justo el error que introduciría en silencio una dimensión basada en snapshots.

### 3. Cargas incrementales por timestamp, con las marcas de agua fuera de los marts

Todas las tablas del origen tienen `updated_at`, el momento en que se escribió la fila en el origen. Cada modelo
incremental procesa una **ventana de tiempo del origen**, y esa ventana se guarda en una pequeña tabla de ETL, no en
los marts:

```
meta.etl_watermarks: model_name, source_name, run_started_at, low_watermark, high_watermark, finished_at
```

- un **pre-hook** (`wm_open`, [macros/watermarks.sql](macros/watermarks.sql)) inserta la fila de esta ejecución:
  `high_watermark` = `max(updated_at)` del origen *ahora*, capturado antes de que el modelo lo lea (las filas que
  lleguen mientras se ejecuta esperan a la siguiente); `low_watermark` = el `high_watermark` de la última ejecución
  terminada del modelo;
- el modelo lee `updated_at > low_watermark - lookback and updated_at <= high_watermark` (`wm_window`);
- un **post-hook** (`wm_close`) rellena `finished_at`. Los hooks se ejecutan dentro de la transacción del modelo: si
  el modelo falla, su fila se deshace y la siguiente ejecución vuelve a empezar desde la marca anterior. La tabla la
  crea `on-run-start`.

**Lookback (solape).** Una marca de agua por timestamp asume que las filas se confirman en orden de `updated_at`. No
siempre es así: una transacción larga puede confirmar una fila cuyo `updated_at` es anterior a filas ya cargadas. Por
eso el filtro vuelve a leer un solape, `updated_at > low_watermark - var('watermark_lookback')` (por defecto
`1 hour`). Leer filas dos veces es inocuo, porque todos los modelos incrementales hacen merge sobre su clave única. El
generador incluye una fila así (la línea 900000000001, con un `updated_at` 30 minutos anterior a la marca de la
primera carga, confirmada en el lote 1): se carga con el lookback, y con `--vars '{watermark_lookback: "0 seconds"}'`
fallan dos tests (`assert_late_committed_rows_loaded` y la conciliación). Ver RESULTS.md.

Como la marca de agua es el timestamp **del origen**, no la fecha de negocio:

- los **hechos que llegan tarde** (una venta de octubre que llega al origen en noviembre) se recogen, y se les asigna
  la versión de producto vigente en su fecha de venta, no la de hoy;
- las **correcciones** de líneas antiguas (el mismo `sales_line_id` reenviado con un `updated_at` más nuevo, aunque
  sea años después) sustituyen a la fila antigua (`merge` sobre `sales_line_id`; ver la decisión 7 sobre por qué no
  `delete+insert`);
- los **duplicados** del origen (la misma línea enviada dos veces) se eliminan dentro del lote con
  `qualify row_number() over (partition by sales_line_id order by updated_at desc) = 1`. Deduplicar solo el lote (no
  el origen de 500M de filas) es lo que mantiene barata la ejecución incremental; la primera carga deduplica todo el
  origen con `dedup_latest` ([macros/dedup.sql](macros/dedup.sql)), que solo aplica la ventana a las claves
  duplicadas; un test de conciliación (`assert_fact_reconciles_with_source`) comprueba que el hecho tiene cada línea
  distinta del origen exactamente una vez y el mismo importe total.

Los cambios SCD2 retroactivos usan el mismo mecanismo: `fct_sales` mantiene una segunda ventana, sobre
`product_versions`, cuyo límite superior es lo que `dim_product` ya ha cargado; se re-asignan los SKUs cambiados en
esa ventana.

Limitaciones: una fila confirmada más tarde que el lookback (más de 1 hora "en el pasado") se seguiría perdiendo, y no
se tratan los borrados en origen; ambas cosas necesitan CDC o borrados lógicos. Si se pierde `meta.etl_watermarks`,
cada modelo reprocesa todo su origen (correcto, gracias a los merges, pero lento).

### 4. Dimensiones que llegan tarde: dos patrones

- **Miembros inferidos** (`dim_customer`). Una venta puede referenciar a un cliente cuyo registro maestro aún no ha
  llegado. `int_sales_customer_codes` guarda cada código de cliente visto en las ventas; `dim_customer` inserta los no
  vistos como filas inferidas (`is_inferred = true`, atributos provisionales) con su `customer_id` definitivo. Cuando
  llega el registro real, se sobrescribe la misma fila: los hechos no hay que tocarlos nunca. Un test `warn` mantiene
  visibles los miembros inferidos.
- **Miembro desconocido + reintento** (`dim_product`). Las ventas de tres SKUs nuevos (`SB-NEW-00x`) llegan antes que
  los productos. Se cargan con `product_id = -1`, y cada ejecución incremental vuelve a leer del origen las líneas de
  los hechos que siguen con alguna clave `-1`. Cuando llegan los productos (lote 1), esos hechos reciben su clave real.
  Un test `warn` falla si más del 0,1% del importe de ventas está en el producto desconocido.

### 5. Presupuesto a un grano más grueso

El presupuesto se planifica por mes, país, **línea de producto** y canal. Su hecho no puede usar `product_id` (no
existe a ese grano), así que usa una **dimensión rollup reducida** (shrunken), `dim_product_line`, cuyos atributos
están conformados con `dim_product`. Presupuesto contra real es un **drill-across**: se agrega cada hecho al grano
común y se cruzan por los atributos conformados (ejemplo en `scripts/demo_checks.py`). La reorganización de líneas de
2024 (Softtops pasó a ser "Beginner Boards") cuadra en ambos porque los dos usan fechas de negocio.

### 6. Tests para problemas reales

| Problema | Test |
|---|---|
| Claves subrogadas duplicadas o vacías | `unique` + `not_null` en cada `*_id` |
| Claves naturales duplicadas | `unique` en `customer_code`, `channel_code`...; `unique_combination_of_columns(sku, valid_from)` |
| Nulos en atributos de dimensión | `not_null` en atributos (staging sustituye los nulos del origen por `'Unknown'`) |
| Falta el miembro desconocido | test genérico `has_unknown_member` en cada dimensión |
| SCD2: más de una versión actual | `unique` en `sku` con `where: is_current` |
| SCD2: rangos solapados o con huecos | `dbt_utils.mutually_exclusive_ranges(valid_from, valid_to, partition_by=sku, gaps='not_allowed')` |
| SCD2: rangos invertidos | `expression_is_true: valid_from < valid_to` |
| Hechos huérfanos | `relationships` de cada clave del hecho a su dimensión |
| Hechos apuntando a la versión SCD2 equivocada | singular `assert_sales_point_to_product_version_valid_on_sale_date` |
| Líneas perdidas o duplicadas | singular `assert_fact_reconciles_with_source` (recuentos e importes) |
| Medidas que no cuadran | `expression_is_true: sales_amount = gross_amount - discount_amount`, `units > 0` |
| Demasiados desconocidos (lookup roto) | singular `assert_unknown_product_share_is_small` (warn) |
| Clientes que siguen inferidos | `accepted_values(is_inferred, [false])` (warn) |
| Filas confirmadas tarde, por detrás de la marca de agua | singular `assert_late_committed_rows_loaded` |
| Columnas de auditoría o marca de agua colándose en los marts | singular `assert_no_audit_columns_in_marts` |

Un error real que destaparon los tests mientras se construía: dbt no podía inferir que `fct_sales` depende de
`dim_date`, porque el `ref` solo aparece en la rama incremental (`{% if is_incremental() %}`); la primera ejecución
incremental falló hasta añadir una pista `-- depends_on:`.

### 7. merge frente a delete+insert en el hecho grande

Las dos estrategias dan el mismo resultado (los tests pasan con ambas); el hecho usa `merge` por defecto y
`--vars '{fct_sales_strategy: "delete+insert"}'` lo cambia. Medido en la ejecución incremental del lote 1, desde la
misma copia de la base de datos (detalle en RESULTS.md):

| filas | memoria de DuckDB | merge | delete+insert |
|---|---|---:|---:|
| 5M | 750 MB / 4 GB | 0,39 s / 0,35 s | **0,15 s / 0,14 s** |
| 50M | 750 MB / 4 GB | 3,16 s / 1,57 s | **1,50 s / 0,73 s** |
| 500M | 750 MB | **66,8 s** | falla (sin memoria; también con 1,2 GB) |
| 500M | 4 GB | 41,9 s | **12,4 s** |

`delete+insert` es 2-3,4 veces más rápido siempre que cabe en memoria, pero en DuckDB un `DELETE` necesita memoria
por cada row group que toca, y las correcciones repartidas en seis años tocan casi los ~4.100 row groups del hecho de
500M de filas. Con el ~1 GB que esta máquina tiene libre normalmente, solo `merge` termina, así que es el valor por
defecto. Es una medición de DuckDB; otros motores no se han medido.

## Cómo ejecutarlo

Desde la raíz del repositorio, con [uv](https://docs.astral.sh/uv/):

```bash
cd dimensional-model
export DBT_PROFILES_DIR=.
uv run --group dbt dbt deps
uv run scripts/generate.py init --rows 5000000   # lote 0: historia 2021-01 → 2026-10 (≈ 5 s)
uv run --group dbt dbt build                     # esquema en estrella: 15 modelos + 85 tests
uv run scripts/demo_checks.py before             # los registros que van a cambiar
uv run scripts/generate.py batch1                # lote 1: noviembre de 2026, con todos los problemas "reales"
uv run --group dbt dbt build                     # ejecución incremental
uv run scripts/demo_checks.py                    # la evidencia de cada caso
uv run --group dbt scripts/benchmark.py --runs 3 # benchmark de tipos de clave (crea el esquema dw_bench)
# o todo de una vez, con tiempos y memoria pico: scripts/run_scale.sh 5000000
```

Todo se escribe en `data/dimensional.duckdb` (ignorado por git). `generate.py` se niega a sobrescribirlo: hay que
borrarlo para empezar de nuevo. DuckDB está limitado por `DM_MEMORY_LIMIT` (por defecto 1500MB) y `DM_THREADS` (por
defecto 4) y vuelca a disco en `data/tmp`, porque la máquina también ejecuta otros servicios. `--rows 500000000`
deja un fichero DuckDB de 27 GB con el esquema en estrella, con un pico de 95 GiB durante el benchmark (ver RESULTS.md).

## Resultados (500M de filas en un mini PC con <1 GB para DuckDB)

Registro completo, con las ejecuciones de 5M y 50M y todos los problemas encontrados: [RESULTS.md](RESULTS.md) (en
inglés).

| | 5M | 50M | 500M |
|---|---:|---:|---:|
| Generar el origen (lote 0) | 5 s | 55 s | 9,3 min |
| Primer `dbt build` (15 modelos + 85 tests) | 7,4 s | 22 s | 5,5 min |
| `dbt build` incremental (lote 1, +1,4% filas, todos los casos "reales") | 5,3 s | 14 s | 2,5 min |
| Filas de `fct_sales` | 5,07M | 50,7M | **507,0M** |
| Tamaño de `fct_sales` (sin columnas de auditoría) | 76,5 MiB | 752 MiB | 7,6 GiB |
| Tamaño de `fct_sales` en la primera versión, con `source_updated_at` + `_loaded_at` | 102 MiB | 1,0 GiB | 10,0 GiB |

Los 102 nodos pasan en todas las escalas, en la primera ejecución y en la incremental. DuckDB funcionó con
`memory_limit=750MB` y 4 hilos, junto a un servidor multimedia y un servidor de Minecraft. Sacar las marcas de agua
del hecho lo hizo un 24% más pequeño, y la ejecución incremental de `fct_sales` a 500M pasó de 127 s a 67 s.

**Claves subrogadas en el hecho de 507M de filas** (mediana de 3 ejecuciones):

| tipo de clave | tamaño del hecho | 4 columnas clave | dbt build | join con producto + 1M clientes | join con mercado + canal + fecha |
|---|---:|---:|---:|---:|---:|
| INTEGER (Kimball) | **7,5 GiB** | **2,6 GiB** | **94 s** | **7,3 s** | **3,8 s** |
| UBIGINT `hash()` | 20,1 GiB | 15,2 GiB | 116 s | 17,3 s | 11,2 s |
| MD5 texto (`generate_surrogate_key`) | 15,4 GiB | 10,5 GiB | 177 s | 31,1 s | 4,7 s |

Las claves enteras ocupan 2-2,7 veces menos, hacen el join 2,4-4,2 veces más rápido con una dimensión grande y se
construyen más rápido aunque necesitan un lookup por clave. Y las versiones con hash **pierden en silencio 6,1M de
filas (1,2%)** en un inner join: las ventas anónimas no tienen código de cliente y su hash no existe en la dimensión,
mientras que la versión entera las apunta al miembro "no aplica" (-2). Con 10.000 clientes (5M de filas) el MD5
ocupaba casi lo mismo que los enteros: las pruebas pequeñas favorecen a las claves hash.

Lo que se rompió camino de los 500M (detalle en RESULTS.md): deduplicar 500M de filas con una ventana se quedó sin
memoria (resuelto con un truco de anti-join que además es 4,5 veces más rápido), y el `DELETE` de DuckDB (que usa
`delete+insert`) se queda sin memoria a 500M con menos de ~4 GB (decisión 7).
