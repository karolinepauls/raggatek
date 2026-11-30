#!/usr/bin/env python3
"""Cleanup BBC article category clients and all their cascade-deleted documents."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

API_URL = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")

BBC_CLIENT_EMAILS = {
    "business@neviswealth.com",
    "entertainment@neviswealth.com",
    "politics@neviswealth.com",
    "sport@neviswealth.com",
    "tech@neviswealth.com",
}


def api_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    """Execute an HTTP request against the Nevis Search API."""
    url = f"{API_URL}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            status_code = resp.status
            body = resp.read().decode("utf-8")
            return status_code, json.loads(body) if body else None
    except urllib.error.HTTPError as err:
        error_body = err.read().decode("utf-8")
        try:
            parsed = json.loads(error_body)
        except json.JSONDecodeError:
            parsed = error_body
        return err.code, parsed


def check_api_health() -> None:
    """Verify that the API server is reachable and healthy."""
    try:
        status_code, body = api_request("GET", "/health")
    except Exception as exc:
        print(f"Error: API is not reachable at {API_URL}: {exc}", file=sys.stderr)
        print(
            "Please ensure the backend is running (e.g. 'make dev' or 'docker compose up -d api db').",
            file=sys.stderr,
        )
        sys.exit(1)

    if status_code != 200 or not isinstance(body, dict) or body.get("status") != "ok":
        print(
            f"Error: API health check failed at {API_URL}/health (status {status_code}): {body}",
            file=sys.stderr,
        )
        sys.exit(1)


def get_all_clients() -> list[dict[str, Any]]:
    """Retrieve all clients across paginated pages."""
    clients: list[dict[str, Any]] = []
    cursor: str | None = None

    while True:
        path = "/v0/clients?limit=100"
        if cursor:
            path += f"&next={cursor}"
        code, body = api_request("GET", path)
        if code != 200 or not isinstance(body, dict):
            break
        items = body.get("items", [])
        clients.extend(items)
        cursor = body.get("next")
        if not cursor:
            break

    return clients


def main() -> None:
    check_api_health()

    print(f"Scanning {API_URL} for BBC article clients...")
    all_clients = get_all_clients()

    to_delete = [
        c
        for c in all_clients
        if c.get("email") in BBC_CLIENT_EMAILS
        or str(c.get("email", "")).endswith("@neviswealth.com")
    ]

    if not to_delete:
        print("No BBC article clients found to clean up.")
        return

    print(
        f"Found {len(to_delete)} client(s) to remove (documents will cascade-delete):"
    )
    deleted_count = 0

    for client in to_delete:
        client_id = client["id"]
        email = client.get("email")
        name = f"{client.get('first_name')} {client.get('last_name')}"

        code, res = api_request("DELETE", f"/v0/clients/{client_id}")
        if code == 204:
            print(
                f"  - Deleted {name} <{email}> (id={client_id}) and all associated documents."
            )
            deleted_count += 1
        else:
            print(f"  - Failed to delete client {client_id}: {res}", file=sys.stderr)

    print(f"\nCleanup complete: Successfully removed {deleted_count} client(s).")


if __name__ == "__main__":
    main()
