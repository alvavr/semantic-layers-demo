# Capas semánticas para IA: Power BI frente a dbt frente a Cube

[English](README.md) · **Español**

Repositorio de acompañamiento de una serie del blog
[portfolio.alvavr.workers.dev](https://portfolio.alvavr.workers.dev/es/): el mismo negocio, los mismos datos y las
mismas preguntas, modelados en tres capas semánticas y consultados por el mismo agente de IA.

> **Estado:** completo. Las tres capas respondieron 30/30 con el mismo agente. Lee la serie empezando por la
> [parte 1 (dbt)](https://portfolio.alvavr.workers.dev/es/blog/posts/2026-12-08-semantic-layers-1-dbt/), o ve
> directo a las [conclusiones](https://portfolio.alvavr.workers.dev/es/blog/posts/2026-12-08-semantic-layers-4-conclusions/).

## El negocio: Swell Co.

Una marca de surf ficticia que vende tablas, trajes de neopreno y accesorios en 12 países de 4 regiones, a través de
tiendas propias, una tienda online y surf shops independientes (venta mayorista). Todos los datos son **sintéticos**,
generados por un script con semilla fija, así que son reproducibles y no contienen información real.

| Tabla | Granularidad | Notas |
|---|---|---|
| `dim_market` | país | región y hemisferio (las estaciones se invierten en el sur) |
| `dim_product` | SKU | línea de producto y categoría (hardgoods / softgoods) |
| `dim_channel` | canal | Retail, E-commerce, Wholesale |
| `fct_sales` | mes × país × SKU × canal | unidades y ventas netas (EUR), ene. 2021 – nov. 2026 |
| `fct_budget` | mes × país × **línea de producto** | otra granularidad que las ventas, a propósito |
| `fct_cost` | SKU × año | existe en la base de datos pero las capas semánticas **no** la exponen (la trampa del "margen") |

## Las preguntas

[`questions/questions.yaml`](questions/questions.yaml) contiene 30 preguntas en seis niveles: consultas simples,
agregaciones, jerga de negocio ("DTC", "sell-in", "hardgoods"), cálculos de negocio (crecimiento, cumplimiento del
presupuesto, temporadas según el hemisferio), conversaciones con seguimiento y **preguntas que la capa debe
rechazar** porque el dato no está modelado. Las respuestas de referencia se calculan con SQL directo en
[`questions/answers.json`](questions/answers.json).

## Cómo ejecutarlo

Requiere [uv](https://docs.astral.sh/uv/).

```bash
uv run data/generate.py      # crea data/swellco.duckdb y data/parquet/*.parquet
uv run questions/answers.py  # calcula las respuestas de referencia
```

## Estructura

```
data/           generador de datos y exportación a Parquet (para Power BI)
questions/      batería de preguntas y respuestas de referencia
dbt/            proyecto dbt Core + MetricFlow
cube/           proyecto Cube Core (se arranca con cube/run.sh)
powerbi/        modelo semántico de Power BI como código (PBIP/TMDL), solo Windows
eval/           agente aislado, corrector, prompts y todas las respuestas de todas las ejecuciones
```

## Resultados

| | dbt + MetricFlow | Cube | Power BI |
|---|---|---|---|
| Respuestas correctas (revisión manual) | 30/30 | 30/30 | 30/30 |
| Negativas correctas | 6/6 | 6/6 | 6/6 |
| Llamadas a la herramienta por pregunta | 2,1 | 1,6 | 4,6 |
| Coste del agente (30 preguntas) | 0,35 USD | 0,50 USD | 1,54 USD |

Para repetir una evaluación: `uv run eval/run_agent.py <dbt|cube|powerbi>`, y para corregirla:
`uv run eval/grade.py <capa>` (las correcciones manuales van en `eval/results/<capa>/review.yaml`). La evaluación de
Power BI se hace en Windows: ver el [runbook](powerbi/RUNBOOK-LAPTOP_ES.md).

## Licencia

[MIT](LICENSE). Los datos son sintéticos y los genera el script de este repositorio.
