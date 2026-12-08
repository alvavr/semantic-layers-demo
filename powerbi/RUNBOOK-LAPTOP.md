# Runbook: evaluate the Power BI semantic layer on a Windows machine

[Español](RUNBOOK-LAPTOP_ES.md)

Instructions for a **Claude Code session on a Windows machine** (they were written for an agent, but a person can
follow them too). Goal: open the `SwellCo` semantic model in Power BI Desktop, check that it works, run the
30-question evaluation with the isolated agent, and push the results.

Context: this is part 3 of 4 of a blog series that compares semantic layers (dbt, Cube and Power BI) with the same
agent and the same questions. dbt and Cube were evaluated on Linux; Power BI Desktop only runs on Windows, so this
part runs here.

## Rules

- **Work on a branch** and open a pull request; don't push to `main` directly.
- **Don't answer the 30 questions yourself, and don't query the model to help the agent.** The evaluation is done by
  an isolated agent started by `eval/run_agent.py`; your job is to prepare the environment, run it and push the
  results.
- **Don't modify `questions/` or other layers' results** (`eval/results/dbt*`, `eval/results/cube`).
- Only touch the model (`powerbi/SwellCo.SemanticModel/...`) **if Power BI Desktop fails to open or refresh it**. In
  that case, make the smallest fix, explain it in the commit message and tell the person at the keyboard.
- **Personal account and synthetic data only:** no company tenants or company data.
- Some steps need clicks in Power BI Desktop: **ask the person at the keyboard** and wait for confirmation.
- If something fails and isn't covered in the troubleshooting notes, stop and ask.

## Step 0: requirements

Check in PowerShell:

```powershell
git --version
node --version      # Node.js (for npx and the Power BI MCP server)
uv --version        # Python package manager
claude --version    # Claude Code CLI (the isolated agent)
```

If something is missing, propose installing it (don't install without asking):

- Node.js: `winget install OpenJS.NodeJS.LTS`
- uv: `winget install --id=astral-sh.uv -e`
- Claude Code: follow the official Claude Code documentation for Windows. `claude --version` must work in a new
  terminal.

After installing, open a new terminal so the `PATH` is refreshed. Note: the official Claude Code installer puts
`claude.exe` in `%USERPROFILE%\.local\bin` but **doesn't always add it to the PATH**; if `claude --version` doesn't
respond, add that folder to the user PATH (`run_agent.py` looks it up with `shutil.which("claude")`).

## Step 1: clone the repository

```powershell
git clone https://github.com/alvavr/semantic-layers-demo.git C:\semantic-layers-demo
cd C:\semantic-layers-demo
git switch -c powerbi-eval
```

The model reads the data from `C:\semantic-layers-demo\data\parquet\` (the `ParquetFolder` parameter in
`powerbi/SwellCo.SemanticModel/definition/expressions.tmdl`). If the repository is somewhere else, change that value
(ending with a backslash), or ask for it to be changed in *Transform data → Edit parameters*.

## Step 2: open the model in Power BI Desktop

```powershell
Start-Process "C:\semantic-layers-demo\powerbi\SwellCo.pbip"
```

When it loads, ask for **Home → Refresh** and whether any error appears. Two warnings are normal on a freshly cloned
project ("calculated objects need to be refreshed" and "some tables have no data"): the repository stores the model
definition, not the imported data, and the refresh fixes both.

- **No errors:** go to step 3.
- **Errors:** ask for the exact message or a screenshot. Likely errors and what to check:
  - *The project can't be opened / TMDL error:* syntax in `powerbi/SwellCo.SemanticModel/definition/` (tables in
    `tables/*.tmdl`, relationships in `relationships.tmdl`). TMDL is indented with **tabs**. Measure and column names
    share one case-insensitive namespace (`Units` and `units` collide).
  - *Error in a calculated column or measure (DAX):* check the expression of the object named in the message.
  - *`.parquet` file not found:* the `ParquetFolder` parameter (see step 1).
  - *Data types:* the `month` columns are dates, `net_sales` and `budget_net_sales` decimal numbers, units integer.

  Fix it, commit with a message that explains the error and the fix, and ask for Desktop to be closed **without
  saving** before repeating this step.

## Step 3: quick check

Ask for a **card** with the **Net Sales** measure filtered by **Date → Year = 2025**. It should show
**€15,297,534.74**. Then undo it without saving.

If it doesn't match, stop: the data or a measure is wrong.

## Step 4: test the agent with one question

With **SwellCo open in Power BI Desktop**:

```powershell
cd C:\semantic-layers-demo
uv run eval/run_agent.py powerbi --only q02
```

- The first time, uv downloads Python 3.12 and npx downloads Microsoft's MCP server
  (`@microsoft/powerbi-modeling-mcp`, in **read-only** mode with `--readonly`; the `--accepteula` flag accepts its
  EULA).
- Expected result: a `q02 ...` line with an answer that includes **15,297,534.74**.
- Check `eval/results/powerbi/q02.json`: `is_error` must be `false` and `tool_calls` must contain calls to
  `mcp__powerbi__...` tools (connection, metadata and DAX queries).

Common problems:

- *`claude` not found:* the script uses `shutil.which("claude")`; make sure `claude --version` works in that same
  terminal.
- *The agent can't find the model:* Power BI Desktop must be open with `SwellCo` loaded; the MCP server connects to
  the local Desktop instance.
- *Tool permission errors:* the agent may only use the `powerbi` MCP server (configured in
  `eval/sandbox/powerbi/mcp.json`); don't widen those permissions.
- *Encoding:* the scripts read and write UTF-8 explicitly (earlier versions wrote cp1252 on Windows and broke the €
  sign; `PYTHONUTF8=1` was the workaround and is no longer needed).

## Step 5: full evaluation

```powershell
uv run eval/run_agent.py powerbi
```

Thirty questions, about 10–15 minutes. Power BI Desktop must stay open. When it finishes, check that
`eval/results/powerbi/q01.json` … `q30.json` exist and none has `is_error: true`. If one failed because of the
environment (not because of a wrong answer), rerun it with `--only qNN`; the follow-up questions (q21, q22, q24) need
their previous question to exist.

Optional first look: `uv run eval/grade.py powerbi` (automatic grading; manual overrides go in
`eval/results/powerbi/review.yaml`).

## Step 6: push the results

```powershell
git add eval/results/powerbi
git commit -m "Power BI: evaluation results (30 questions)"
git push -u origin powerbi-eval
```

Model fixes from step 2 should already be in their own commits. In **PowerShell 5.1**, `git commit -m` messages
with quotes break: write the message to a file and use `git commit -F file`. Then open a pull request.

## When you finish, summarize

- Whether the model had to be fixed, what and why.
- The result of the check in step 3.
- How many questions completed without environment errors, and the `eval/grade.py` summary if you ran it.
- The branch and commits you pushed.
