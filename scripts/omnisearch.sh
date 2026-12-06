#!/usr/bin/env bash
set -euo pipefail

API_URL="${API_URL:-http://localhost:8000}"

if [ $# -eq 0 ]; then
  echo "Usage: $0 <search query> [limit]"
  echo ""
  echo "Examples:"
  echo "  $0 \"NevisWealth\""
  echo "  $0 \"Beatrice\""
  echo "  $0 \"utility bill\""
  echo "  $0 \"address proof\" 5"
  echo "  $0 \"economic growth in Europe\" 3"
  exit 1
fi

QUERY="$1"
LIMIT="${2:-10}"

python3 -c "
import sys, urllib.parse, urllib.request, json

api_url = '''${API_URL}'''.rstrip('/')
query = '''${QUERY}'''
limit = int('''${LIMIT}''')

url = f'{api_url}/search?q={urllib.parse.quote(query)}&limit={limit}'

try:
    req = urllib.request.Request(url, headers={'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        results = json.loads(resp.read().decode('utf-8'))
except urllib.error.HTTPError as e:
    print(f'HTTP Error {e.code}: {e.read().decode(\"utf-8\")}', file=sys.stderr)
    sys.exit(1)
except Exception as e:
    print(f'Error connecting to {url}: {e}', file=sys.stderr)
    sys.exit(1)

if not results:
    print(f'No results found for: \"{query}\"')
    sys.exit(0)

print(f'=== Search Results for \"{query}\" (Found {len(results)}) ===\n')

for i, item in enumerate(results, 1):
    item_type = item.get('type', 'unknown').upper()
    score = item.get('score', 0.0)

    if item_type == 'CLIENT':
        name = f\"{item.get('first_name', '')} {item.get('last_name', '')}\".strip()
        email = item.get('email', '')
        desc = item.get('description') or 'No description'
        print(f'{i}. [{item_type}] Score: {score:.4f} | {name} <{email}>')
        print(f'   Description: {desc}')
        print(f'   ID: {item.get(\"id\")}')
    else:
        title = item.get('title', 'Untitled')
        summary = item.get('summary') or 'No summary'
        snippet = item.get('snippet')
        print(f'{i}. [{item_type}] Score: {score:.4f} | {title}')
        print(f'   Summary: {summary}')
        if snippet:
            clean_snippet = ' '.join(snippet.split())[:200]
            print(f'   Snippet: {clean_snippet}...')
        print(f'   Doc ID: {item.get(\"id\")} | Client ID: {item.get(\"client_id\")}')
    print()
"
