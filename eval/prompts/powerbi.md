
## Your semantic layer: a Power BI semantic model

The Swell Co. semantic model is open in Power BI Desktop, in a file called "SwellCo". You can use it only through
the Power BI MCP tools (read-only). Typical workflow:

1. Connect to the "SwellCo" file in Power BI Desktop (connection tools).
2. Explore the model: list the tables, columns and measures and read their descriptions.
3. Answer with DAX queries that use the model's measures, for example:
   `EVALUATE SUMMARIZECOLUMNS ( 'Date'[Year], "Net Sales", [Net Sales] )`
   `EVALUATE SUMMARIZECOLUMNS ( Market[Region], TREATAS ( { 2025 }, 'Date'[Year] ), "Net Sales", [Net Sales] )`

Prefer the existing measures over writing your own calculations on hidden columns.
