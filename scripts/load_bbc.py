#!/usr/bin/env python3
"""Load BBC articles into Nevis Search API across category clients."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

API_URL = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
BY_LENGTH_FILE = PROJECT_ROOT / "bbc" / "by_length"

CATEGORY_CLIENTS: dict[str, dict[str, Any]] = {
    "business": {
        "first_name": "Beatrice",
        "last_name": "Business",
        "email": "business@neviswealth.com",
        "description": "Corporate, commercial, and financial market wealth advisory client.",
        "social_links": ["https://linkedin.com/company/nevis-business"],
    },
    "entertainment": {
        "first_name": "Edward",
        "last_name": "Entertainment",
        "email": "entertainment@neviswealth.com",
        "description": "Media, arts, broadcasting, and entertainment wealth client.",
        "social_links": ["https://linkedin.com/company/nevis-entertainment"],
    },
    "politics": {
        "first_name": "Patricia",
        "last_name": "Politics",
        "email": "politics@neviswealth.com",
        "description": "Public policy, government relations, and civic affairs client.",
        "social_links": ["https://linkedin.com/company/nevis-politics"],
    },
    "sport": {
        "first_name": "Samuel",
        "last_name": "Sport",
        "email": "sport@neviswealth.com",
        "description": "Professional athletics, sports franchise, and athlete wealth client.",
        "social_links": ["https://linkedin.com/company/nevis-sport"],
    },
    "tech": {
        "first_name": "Toby",
        "last_name": "Tech",
        "email": "tech@neviswealth.com",
        "description": "Technology ventures, software engineering, and digital innovation client.",
        "social_links": ["https://linkedin.com/company/nevis-tech"],
    },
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
        except Exception:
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


def ensure_client_for_category(category: str, cache: dict[str, str]) -> str:
    """Get or create the category client and return its public UUID string."""
    if category in cache:
        return cache[category]

    profile = CATEGORY_CLIENTS.get(category)
    if profile is None:
        profile = {
            "first_name": category.capitalize(),
            "last_name": "General",
            "email": f"{category}@neviswealth.com",
            "description": f"{category.capitalize()} category client.",
        }

    # Check if client already exists
    existing_clients = get_all_clients()
    for c in existing_clients:
        if c.get("email") == profile["email"]:
            cache[category] = str(c["id"])
            return cache[category]

    # Create new client
    status_code, created = api_request("POST", "/v0/clients", profile)
    if status_code == 201 and isinstance(created, dict):
        client_id = str(created["id"])
        cache[category] = client_id
        print(
            f"Created client for '{category}': {profile['first_name']} {profile['last_name']} ({client_id})"
        )
        return client_id

    if status_code == 409:
        # Race condition: re-fetch
        for c in get_all_clients():
            if c.get("email") == profile["email"]:
                cache[category] = str(c["id"])
                return cache[category]

    print(
        f"Failed to create client for category '{category}': {created}", file=sys.stderr
    )
    sys.exit(1)


def parse_article_file(file_path: Path) -> tuple[str, str]:
    """Parse an article file into (title, content)."""
    text = file_path.read_text(encoding="utf-8").strip()
    lines = [line.strip() for line in text.splitlines()]

    # First non-empty line is title
    title = lines[0] if lines else "Untitled"
    if len(title) > 255:
        title = title[:255]

    # Content is remainder of text
    content_lines = lines[1:] if len(lines) > 1 else lines
    content = "\n".join(content_lines).strip()
    if not content:
        content = title

    return title, content


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: ./load.sh FROM TO", file=sys.stderr)
        print("Example: ./load.sh 1 10", file=sys.stderr)
        sys.exit(1)

    try:
        from_line = int(sys.argv[1])
        to_line = int(sys.argv[2])
    except ValueError:
        print("Error: FROM and TO must be valid integers.", file=sys.stderr)
        sys.exit(1)

    if from_line < 1 or to_line < from_line:
        print(
            f"Error: Invalid range [{from_line}..{to_line}]. FROM must be >= 1 and <= TO.",
            file=sys.stderr,
        )
        sys.exit(1)

    if not BY_LENGTH_FILE.exists():
        print(f"Error: by_length file not found at {BY_LENGTH_FILE}", file=sys.stderr)
        sys.exit(1)

    check_api_health()

    lines = BY_LENGTH_FILE.read_text(encoding="utf-8").splitlines()
    total_lines = len(lines)

    if from_line > total_lines:
        print(
            f"Error: FROM ({from_line}) exceeds total line count ({total_lines}).",
            file=sys.stderr,
        )
        sys.exit(1)

    actual_to = min(to_line, total_lines)
    selected_lines = lines[from_line - 1 : actual_to]

    print(
        f"Loading BBC articles from lines {from_line} to {actual_to} (total {len(selected_lines)} files)..."
    )

    client_cache: dict[str, str] = {}
    loaded_count = 0

    for idx, line in enumerate(selected_lines, start=from_line):
        line = line.strip()
        if not line:
            continue

        parts = line.split(maxsplit=1)
        if len(parts) < 2:
            continue

        rel_path = parts[1].strip()
        if rel_path.endswith("README.TXT"):
            print(f"[{idx}/{actual_to}] Skipping README file: {rel_path}")
            continue

        # Extract category from path, e.g. ./politics/290.txt -> politics
        normalized_rel = rel_path.lstrip("./")
        path_components = normalized_rel.split("/")
        if len(path_components) < 2:
            print(f"[{idx}/{actual_to}] Skipping unclassified file: {rel_path}")
            continue

        category = path_components[0]
        article_file = PROJECT_ROOT / "bbc" / normalized_rel

        if not article_file.exists():
            print(
                f"[{idx}/{actual_to}] File not found: {article_file}", file=sys.stderr
            )
            continue

        client_id = ensure_client_for_category(category, client_cache)
        title, content = parse_article_file(article_file)

        status_code, doc_res = api_request(
            "POST",
            f"/v0/clients/{client_id}/documents",
            {"title": title, "content": content},
        )

        if status_code == 201 and isinstance(doc_res, dict):
            doc_id = doc_res.get("id")
            print(
                f'[{idx}/{actual_to}] Loaded [{category}] "{title[:50]}"... (doc_id={doc_id})'
            )
            loaded_count += 1
        else:
            print(
                f"[{idx}/{actual_to}] Failed to load {rel_path}: {doc_res}",
                file=sys.stderr,
            )

    print(
        f"\nFinished: Successfully loaded {loaded_count} articles across {len(client_cache)} client(s)."
    )


if __name__ == "__main__":
    main()
