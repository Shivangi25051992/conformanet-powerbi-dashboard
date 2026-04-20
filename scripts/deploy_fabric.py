"""
Fabric deployment helper — called by the GitHub Actions workflow.
Handles auth (MSAL), triggering a Git sync, and status verification.

Usage:
    python deploy_fabric.py auth    - test authentication
    python deploy_fabric.py sync    - trigger workspace Git sync
    python deploy_fabric.py verify  - list workspace items and verify report exists
"""

import json
import os
import sys
import time

import msal
import requests

FABRIC_API = "https://api.fabric.microsoft.com/v1"
POWER_BI_API = "https://api.powerbi.com/v1.0/myorg"

SCOPES = ["https://api.fabric.microsoft.com/.default"]


def get_token() -> str:
    app = msal.ConfidentialClientApplication(
        client_id=os.environ["CLIENT_ID"],
        client_credential=os.environ["CLIENT_SECRET"],
        authority=f"https://login.microsoftonline.com/{os.environ['TENANT_ID']}",
    )
    result = app.acquire_token_for_client(scopes=SCOPES)
    if "access_token" not in result:
        raise RuntimeError(f"Auth failed: {result.get('error_description', result)}")
    print("Authentication successful.")
    return result["access_token"]


def trigger_git_sync(token: str, workspace_id: str) -> None:
    """Update workspace from Git (pulls latest commit into Fabric workspace)."""
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    # Get current git status
    status_url = f"{FABRIC_API}/workspaces/{workspace_id}/git/status"
    resp = requests.get(status_url, headers=headers, timeout=30)
    resp.raise_for_status()
    status = resp.json()
    print(f"Git status: {json.dumps(status, indent=2)}")

    remote_commit = status.get("remoteCommitHash")
    if not remote_commit:
        print("No remote commit found — skipping sync.")
        return

    # Trigger update from Git
    update_url = f"{FABRIC_API}/workspaces/{workspace_id}/git/updateFromGit"
    payload = {
        "remoteCommitHash": remote_commit,
        "conflictResolution": {"conflictResolutionType": "PreferRemote"},
        "options": {"allowOverrideItems": True},
    }
    resp = requests.post(update_url, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()

    # Handle long-running operation
    if resp.status_code == 202:
        operation_url = resp.headers.get("Location") or resp.headers.get("x-ms-operation-id")
        print(f"Sync started. Polling operation: {operation_url}")
        _poll_operation(token, operation_url)
    else:
        print("Sync triggered successfully (synchronous).")


def _poll_operation(token: str, operation_url: str, max_wait: int = 300) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    elapsed = 0
    while elapsed < max_wait:
        resp = requests.get(operation_url, headers=headers, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        state = data.get("status", "").lower()
        print(f"  Operation state: {state}")
        if state in ("succeeded", "completed"):
            print("Operation completed successfully.")
            return
        if state in ("failed", "canceled"):
            raise RuntimeError(f"Operation failed: {data}")
        time.sleep(10)
        elapsed += 10
    raise TimeoutError("Fabric sync operation timed out after 5 minutes.")


def verify_items(token: str, workspace_id: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    url = f"{FABRIC_API}/workspaces/{workspace_id}/items"
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    items = resp.json().get("value", [])
    print(f"\nWorkspace items ({len(items)}):")
    for item in items:
        print(f"  [{item.get('type')}] {item.get('displayName')} — {item.get('id')}")
    report_found = any(
        i.get("type") == "Report" and "ConformaNet" in i.get("displayName", "")
        for i in items
    )
    if report_found:
        print("\n✓ ConformaNet Dashboard report found in workspace.")
    else:
        print("\n⚠ ConformaNet Dashboard report NOT found. Check deployment logs.")


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "sync"
    token = get_token()

    if command == "auth":
        print("Auth check passed.")
        return

    workspace_id = os.environ["WORKSPACE_ID"]

    if command == "sync":
        trigger_git_sync(token, workspace_id)
    elif command == "verify":
        verify_items(token, workspace_id)
    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
