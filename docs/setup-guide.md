# ConformaNet Power BI Dashboard — Setup Guide

## Architecture

```
Salesforce  ──extract──►  lh_conformanet (Fabric Lakehouse)
                                │
                    ┌───────────┴────────────┐
             sf_dashboard_config      sf_field_mapping
             (visualization type,     (SF field → CBM
              widget config)           table mapping)
                                │
                         cbm_transactions
                         (transaction data)
                                │
                         ConformaNet.Dataset  (DirectLake)
                                │
                         ConformaNet.Report   (.pbip)
                                │
                    GitHub (dev branch) ──► Fabric Workspace
```

## One-Time Setup

### 1. Create the GitHub → Fabric Git Integration

1. Open **Microsoft Fabric** portal → your workspace
2. Go to **Workspace settings → Git integration**
3. Connect to GitHub:
   - Repository: `Shivangi25051992/conformanet-powerbi-dashboard`
   - Branch: `dev`
   - Sync root folder: `/` (repo root)
4. Click **Connect and sync**

### 2. Patch the Workspace & Lakehouse IDs

Open `ConformaNet.Dataset/model.bim` and replace:
- `YOUR_WORKSPACE_ID` → your Fabric workspace GUID
  *(Workspace settings → About → Workspace ID)*
- `YOUR_LAKEHOUSE_ID` → `lh_conformanet` artifact GUID
  *(Lakehouse → Settings → Lakehouse ID)*

Commit and push to `dev`.

### 3. Configure GitHub Secrets (for automated deploy)

In **GitHub repo → Settings → Secrets → Actions**, add:

| Secret | Value |
|--------|-------|
| `FABRIC_CLIENT_ID` | Azure AD App Registration client ID |
| `FABRIC_CLIENT_SECRET` | App Registration client secret |
| `FABRIC_TENANT_ID` | Azure AD tenant ID |
| `FABRIC_WORKSPACE_ID` | Fabric workspace GUID |
| `FABRIC_LAKEHOUSE_ID` | lh_conformanet artifact GUID |

#### Create the Azure AD App Registration
```bash
az ad app create --display-name "ConformaNet-FabricDeploy"
az ad sp create --id <app-id>
az role assignment create --assignee <app-id> \
  --role "Contributor" \
  --scope "/subscriptions/<sub-id>/resourceGroups/<rg>/providers/Microsoft.Fabric/..."
```
Then grant the app **Workspace Member** or **Contributor** in Fabric workspace settings.

### 4. Map Your Actual CBM Tables

The model uses these assumed table/column names — update `model.bim` if yours differ:

| Table | Key columns |
|-------|------------|
| `sf_dashboard_config` | `dashboard_id`, `visualization_type`, `cbm_table_name`, `cbm_field_name`, `is_active` |
| `sf_field_mapping` | `sf_object_name`, `sf_field_name`, `cbm_table_name`, `cbm_field_name` |
| `cbm_transactions` | `transaction_date`, `amount`, `stage`, `region`, `owner_name` |

## Development Workflow

```bash
# 1. Work on dev branch
git checkout dev

# 2. Edit model.bim or report.json
#    Or run the dynamic generator:
python scripts/generate_report_from_sf_metadata.py

# 3. Push → triggers GitHub Actions validation
git add -A && git commit -m "feat: update dashboard visuals"
git push origin dev

# 4. Fabric auto-syncs via Git integration (if configured)
#    Or: GitHub Actions deploys on merge to main
```

## Regenerating Visuals from Salesforce Metadata

When Salesforce dashboard definitions change in `sf_dashboard_config`:

```bash
export FABRIC_SQL_ENDPOINT="<your-lakehouse-sql-endpoint>.datawarehouse.fabric.microsoft.com"
pip install azure-identity pyodbc pandas
python scripts/generate_report_from_sf_metadata.py
```

This dynamically reads `sf_dashboard_config`, maps `visualization_type` to Power BI visual types,
and patches a new "SF Dynamic Dashboards" page into `report.json`.

## Report Pages

| Page | Description |
|------|------------|
| **Overview** | KPI cards (Total Amount, Records, Win Rate, Won Amount), Pipeline by Stage bar chart, Monthly Trend line chart, Region donut chart, Top Records table |
| **SF Dashboard Metadata** | Widget count KPIs, Widgets by Visualization Type chart, SF config table, SF→CBM field mapping table |
| **SF Dynamic Dashboards** | Auto-generated from `sf_dashboard_config` — runs via `generate_report_from_sf_metadata.py` |
