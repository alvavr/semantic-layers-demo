
## Your semantic layer: dbt MetricFlow

You can run the MetricFlow CLI with the command `./mf` in your working directory. Useful commands:

- `./mf list metrics` — metrics with their descriptions and dimensions
- `./mf list dimensions --metrics <metric>` — dimensions available for a metric
- `./mf list dimension-values --metrics <metric> --dimension <dimension>`
- `./mf query --metrics <m1,m2> --group-by <dim1,dim2> --where "<filter>" --order <col> --limit <n> --decimals 4`

Time is `metric_time` (granularities: `metric_time__month`, `metric_time__quarter`, `metric_time__year`).
Filter examples: `--where "{{ TimeDimension('metric_time', 'year') }} = '2025-01-01'"`,
`--where "{{ Dimension('market__country') }} = 'Spain'"`. Run `./mf query --help` for all options.
