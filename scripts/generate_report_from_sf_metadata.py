"""
Reads sf_dashboard_config from the Fabric lakehouse and dynamically generates
Power BI visual definitions (report.json visuals) from the visualization_type column.

Run this locally whenever Salesforce dashboard metadata changes in Fabric.
It patches ConformaNet.Report/report.json with new visual containers.

Prerequisites:
    pip install azure-identity pyodbc pandas

Environment variables:
    FABRIC_WORKSPACE_ID  - your Fabric workspace ID
    FABRIC_LAKEHOUSE_ID  - lh_conformanet artifact ID
    FABRIC_SQL_ENDPOINT  - SQL analytics endpoint hostname
                           (found in Fabric portal: lakehouse -> SQL endpoint)
"""

import json
import os
import uuid
from pathlib import Path
from typing import Any

import pyodbc
import pandas as pd
from azure.identity import DefaultAzureCredential, InteractiveBrowserCredential

REPORT_PATH = Path(__file__).parent.parent / "ConformaNet.Report" / "report.json"

# Visualization type → Power BI visual type mapping
VIZ_TYPE_MAP = {
    "BarChart":      "barChart",
    "ColumnChart":   "columnChart",
    "LineChart":     "lineChart",
    "PieChart":      "pieChart",
    "DonutChart":    "donutChart",
    "FunnelChart":   "funnel",
    "ScatterChart":  "scatterChart",
    "AreaChart":     "areaChart",
    "Table":         "tableEx",
    "Matrix":        "pivotTable",
    "Card":          "card",
    "MultiRowCard":  "multiRowCard",
    "Gauge":         "gauge",
    "KPI":           "kpi",
    "Map":           "map",
    "Treemap":       "treemap",
    "Waterfall":     "waterfallChart",
    "Combo":         "lineClusteredColumnComboChart",
}

GRID_COLS = 2
VISUAL_W = 580
VISUAL_H = 260
PADDING_X = 16
PADDING_Y = 16
START_Y = 80


def get_connection():
    sql_endpoint = os.environ["FABRIC_SQL_ENDPOINT"]
    credential = DefaultAzureCredential()
    token = credential.get_token("https://database.windows.net/.default")
    conn_str = (
        f"Driver={{ODBC Driver 18 for SQL Server}};"
        f"Server={sql_endpoint},1433;"
        f"Database=lh_conformanet;"
        f"Authentication=ActiveDirectoryServicePrincipal;"
        f"Encrypt=yes;TrustServerCertificate=no;"
    )
    return pyodbc.connect(conn_str, attrs_before={1256: token.token.encode("utf-16-le")})


def load_sf_dashboard_config(conn) -> pd.DataFrame:
    query = """
        SELECT
            dashboard_id,
            dashboard_name,
            widget_id,
            widget_title,
            visualization_type,
            x_axis_field,
            y_axis_field,
            group_by_field,
            cbm_table_name,
            cbm_field_name,
            metric_type,
            is_active
        FROM dbo.sf_dashboard_config
        WHERE is_active = 1
        ORDER BY dashboard_name, widget_id
    """
    return pd.read_sql(query, conn)


def build_visual_container(row: pd.Series, col_idx: int, row_idx: int) -> dict[str, Any]:
    viz_type = VIZ_TYPE_MAP.get(row["visualization_type"], "barChart")
    x = PADDING_X + col_idx * (VISUAL_W + PADDING_X * 2)
    y = START_Y + row_idx * (VISUAL_H + PADDING_Y)
    name = f"visual_{row['widget_id']}"

    table = row["cbm_table_name"] or "cbm_transactions"
    x_field = row["x_axis_field"] or "stage"
    y_field = row["y_axis_field"] or "amount"

    # Build query referencing the CBM table and fields
    query = {
        "Commands": [{
            "SemanticQueryDataShapeCommand": {
                "Query": {
                    "Version": 2,
                    "From": [{"Name": "t", "Entity": table, "Type": 0}],
                    "Select": [
                        {
                            "Column": {
                                "Expression": {"SourceRef": {"Source": "t"}},
                                "Property": x_field,
                            },
                            "Name": f"{table}.{x_field}",
                        },
                        {
                            "Column": {
                                "Expression": {"SourceRef": {"Source": "t"}},
                                "Property": y_field,
                            },
                            "Name": f"{table}.{y_field}",
                        },
                    ],
                },
                "Binding": {
                    "Primary": {"Groupings": [{"Projections": [0, 1]}]},
                    "DataReduction": {"Primary": {"Top": {"Count": 20}}},
                    "Version": 1,
                },
            }
        }]
    }

    visual = {
        "visualType": viz_type,
        "projections": {
            "Category": [{"queryRef": f"{table}.{x_field}", "active": True}],
            "Y": [{"queryRef": f"{table}.{y_field}", "active": True}],
        },
        "objects": {
            "title": {
                "show": True,
                "text": row["widget_title"] or viz_type,
                "fontFamily": "Segoe UI",
                "fontSize": "11pt",
            }
        },
    }

    return {
        "x": x,
        "y": y,
        "z": col_idx + row_idx * GRID_COLS,
        "width": VISUAL_W,
        "height": VISUAL_H,
        "config": json.dumps({
            "name": name,
            "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": 0, "height": VISUAL_H, "width": VISUAL_W}}],
        }),
        "filters": "[]",
        "query": json.dumps(query),
        "dataTransforms": "{}",
        "visual": json.dumps(visual),
    }


def generate_dynamic_page(df: pd.DataFrame) -> dict[str, Any]:
    visual_containers = []
    for idx, (_, row) in enumerate(df.iterrows()):
        col_idx = idx % GRID_COLS
        row_idx = idx // GRID_COLS
        visual_containers.append(build_visual_container(row, col_idx, row_idx))

    total_rows = (len(df) + GRID_COLS - 1) // GRID_COLS
    page_height = max(720, START_Y + total_rows * (VISUAL_H + PADDING_Y) + PADDING_Y)

    return {
        "name": "SFDynamic",
        "displayName": "SF Dynamic Dashboards",
        "ordinal": 2,
        "width": 1280,
        "height": page_height,
        "config": "{\"relationships\":[],\"dataPointSemantics\":[]}",
        "visualContainers": visual_containers,
    }


def patch_report_json(new_page: dict) -> None:
    with open(REPORT_PATH) as f:
        report = json.load(f)

    # Remove old dynamic page if present
    report["sections"] = [s for s in report["sections"] if s["name"] != "SFDynamic"]
    report["sections"].append(new_page)

    with open(REPORT_PATH, "w") as f:
        json.dump(report, f, indent=2)
    print(f"report.json patched — {len(new_page['visualContainers'])} dynamic visuals written.")


def main():
    print("Connecting to lh_conformanet...")
    conn = get_connection()
    df = load_sf_dashboard_config(conn)
    print(f"Loaded {len(df)} active widgets from sf_dashboard_config.")

    if df.empty:
        print("No active widgets found — nothing to generate.")
        return

    # Group by dashboard; generate a single dynamic page with all widgets
    page = generate_dynamic_page(df)
    patch_report_json(page)
    print("Done. Commit and push to trigger Fabric deployment.")


if __name__ == "__main__":
    main()
