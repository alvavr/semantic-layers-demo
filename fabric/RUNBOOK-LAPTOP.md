# Runbook: Fabric Apps vs a Power BI report, on the laptop

[Español](RUNBOOK-LAPTOP_ES.md)

For **the person at the laptop and a Claude Code session on Windows**. Goal: publish the `SwellCo` semantic model to a
personal Fabric trial workspace, build **the same dashboard twice** (a Fabric App with Rayfin, and a Power BI
report), and record what each one took. The results feed a blog post comparing both.

Facts below come from Microsoft Learn (Fabric trial, Fabric Apps overview, create app, data app template, licensing
and CLI reference, read on 2026-12-08). Fabric Apps is in preview: if a screen or command differs, trust what you
see, write it down in `fabric/NOTES.md` and continue.

## Rules

- **Personal tenant only.** Never a company tenant, company account or company data. The data is the synthetic
  Swell Co. data in this repo.
- **The trial lasts 60 days from activation.** Start Part A only when there is a block of time to do A–D.
- **No secrets in the repo:** no tokens, `.env` files, tenant IDs or e-mail addresses. Check `git status` before every
  commit.
- **Screenshots** go to `fabric/screenshots/`. Crop out e-mail addresses, tenant names and IDs.
- **Keep notes as you go** in `fabric/NOTES.md`: time spent per part, what worked, what didn't, error messages.
  These notes are the raw material for the post.
- Work on the branch `fabric-eval` and open a pull request at the end.

## Part A: tenant and trial (person, browser, ~20 min)

1. **Fabric (Free) license.** Sign in at <https://app.fabric.microsoft.com> with the tenant's admin account. The
   first sign-in grants a Fabric (Free) license, which the trial needs.
2. **Tenant settings.** Open the admin portal (<https://app.fabric.microsoft.com/admin-portal>) → **Tenant settings**.
   Use the search box to find and enable, for the entire organization, then **Apply**:
   - **Users can try Microsoft Fabric paid features** (under *Help and support settings*).
   - **Users can create Fabric items**.
   - **Fabric Apps**.
   - **Semantic Model Execute Queries REST API** (needed by the dashboard template).

   If the admin portal says you're not an administrator: in the Microsoft 365 admin center, check that the account
   has the *Global Administrator* or *Fabric Administrator* role, wait a few minutes and try again. Settings can take a
   few minutes to apply.
3. **Home region.** In Fabric, **?** (Help) → **About** → "Your data is stored in". Write the region in the notes.
   Fabric Apps isn't available in every region; if the region is a "Power BI only" region, stop and tell the agent.
4. **Start the trial.** Fabric home → account picture (top right, *Account manager*) → **Start trial** → accept →
   **Activate your 60-day free Fabric trial** → keep the default region → **Activate**.
   - Note the capacity size if shown (new tenants may get **F4** instead of F64; F4 is enough here) and the end date.
   - The trial includes a **Power BI individual trial** (PPU-equivalent), which should allow publishing from Desktop.
   - If **Start trial** doesn't appear, trials are blocked: recheck step 2.
5. **Workspace.** **Workspaces** → **New workspace** → name `SwellCo Fabric Apps` → in the advanced options, workspace
   type (formerly *license mode*) **Fabric Trial** → **Apply**.

## Part B: publish the model (person, Power BI Desktop, ~10 min)

1. Open `powerbi/SwellCo.pbip` (the `ParquetFolder` parameter must point at this repo's `data\parquet\`, as in the
   Power BI runbook). **Home → Refresh.**
2. Sign in to Power BI Desktop with the **tenant account** (top right).
3. **Home → Publish** → choose `SwellCo Fabric Apps`. If it fails with a licensing error, write it down: the
   individual trial may need to be activated first (Account manager in the browser).
4. In the browser, open the workspace and check that the `SwellCo` semantic model is there. Don't configure a
   scheduled refresh: the data was imported at publish time and doesn't change.

## Part C: the Fabric App (Claude Code session on the laptop, with the person for sign-ins)

Requirements: Node.js (latest LTS: `node --version`), git, the repo cloned and on branch `fabric-eval`.

1. **Create the app from the dashboard template** (`dataapp`) inside `fabric/`:
   ```powershell
   cd C:\semantic-layers-demo\fabric
   npm create @microsoft/rayfin@latest -- "swellco-dashboard" --template dataapp --workspace "SwellCo Fabric Apps"
   cd swellco-dashboard
   npx rayfin login            # the person completes the sign-in in the browser
   npx rayfin login status
   ```
   If the command or the template name differs, use `npx rayfin init --list-templates` and `--help`.
2. **Connect the semantic model** (read-only, DAX queries only):
   ```powershell
   npx rayfin connector search --workspace-id <workspace-id> --type fabric-semanticmodel --json
   npx rayfin connector add --type fabric-semanticmodel --workspace-id <workspace-id> --item-id <model-id> --name swellco --operations executeQuery
   ```
   Run the `npm install` the CLI prints. The workspace ID is in the workspace URL. Don't commit IDs: if the
   generated config contains them, ask the person how to keep them out (environment variable or ignored file).
3. **Run locally:** `npm run dev`, open the URL it prints, check that a test query works, e.g.
   `EVALUATE ROW("Net Sales 2025", CALCULATE([Net Sales], 'Date'[Year] = 2025))` → **15,297,534.74**.
4. **Build the dashboard** described below with the template's components. Record how long it takes and every
   limitation you hit.
5. **Deploy:** `npx rayfin up --workspace "SwellCo Fabric Apps"`, then `npx rayfin up status`. Open the app in Fabric
   and take screenshots.
6. **Commit** the app code (no `node_modules`, `.env` or IDs) and the notes.

## Part D: the Power BI report (person, Power BI Desktop, ~30–60 min)

Build the same dashboard as a report page in `powerbi/SwellCo.pbip`, save (the PBIP stores the report as files),
record the time and take screenshots. Optionally publish it to the same workspace to compare the viewer experience.

## The dashboard (identical in C and D)

One page, filters by **Year** and **Channel Group** (DTC / Sell-in):

| # | Visual | Content |
|---|---|---|
| 1 | 4 KPI cards | Net Sales, Budget Attainment, Net Sales YoY Growth, E-commerce Share |
| 2 | Line chart | Net Sales and Budget by month |
| 3 | Bar chart | Net Sales by region |
| 4 | Bar chart | Net Sales by product line |
| 5 | Table | Country, Net Sales, Budget, Budget Attainment |

Clicking a bar should filter the other visuals (cross-filtering), if the tool supports it.

## When you finish, summarize in `fabric/NOTES.md`

- Region, capacity size (F4/F64) and trial end date.
- Whether publishing from Desktop worked with the trial, or what was needed.
- Time for Part C and Part D, and what couldn't be done in each.
- Errors and how they were solved.
- Branch and commits pushed.
