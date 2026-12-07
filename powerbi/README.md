# Power BI semantic model (PBIP / TMDL)

The Swell Co. semantic model as code, in Power BI Project format. Requires **Windows** and **Power BI Desktop**.

## Open it

1. Clone the repository to `C:\semantic-layers-demo` (or anywhere else, see step 3).
2. Open `powerbi\SwellCo.pbip` in Power BI Desktop.
3. If you cloned it elsewhere: *Transform data → Edit parameters* and set `ParquetFolder` to the full path of
   `data\parquet\`, ending with a backslash.
4. *Refresh*. The model imports the Parquet files from `data/parquet`.

## What's inside

- Tables: `Sales` and `Budget` (facts), `Market`, `Product`, `Product Line`, `Channel` and `Date` (dimensions).
- Business logic as calculated columns: `Channel[Channel Group]` (DTC / Sell-in), `Product[Is Surfboard]`,
  `Sales[Summer Season]` (depends on the hemisphere).
- Measures with descriptions: Net Sales, Units, DTC / Sell-in / E-commerce Net Sales, E-commerce Share,
  Avg Net Price, Net Sales PY, Net Sales YoY Growth, Budget, Budget Attainment.
- Technical columns (keys, raw amounts) are hidden, following Microsoft's guidance to prepare models for AI.

## Evaluate it with the agent

With `SwellCo` open in Power BI Desktop, from the repository root:

```powershell
uv run eval/run_agent.py powerbi
```

The agent connects through Microsoft's Power BI Modeling MCP server in **read-only** mode
(`eval/sandbox/powerbi/mcp.json`), so it can read metadata and run DAX queries but not change the model. Note that
the `--accepteula` flag in that file accepts Microsoft's EULA for the MCP server.
