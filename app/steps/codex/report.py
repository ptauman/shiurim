"""Codex Desktop calls this to report the result of a step back to the server.

    python report.py <token> done|failed|not_found_yet "explanation"

Standard library only, so it runs with any Python.
"""

import json
import sys
import tomllib
import urllib.request
from pathlib import Path

SETTINGS = Path(__file__).resolve().parents[3] / 'settings.toml'      # app/steps/codex/report.py -> project folder


def main():
    if len(sys.argv) != 4 or sys.argv[2] not in ('done', 'failed', 'not_found_yet'):
        sys.exit('usage: report.py <token> done|failed|not_found_yet "explanation"')
    token, result, detail = sys.argv[1:]
    port = tomllib.loads(SETTINGS.read_text(encoding='utf-8'))['server']['port']
    request = urllib.request.Request(
        f'http://127.0.0.1:{port}/api/codex/{token}', method='POST',
        data=json.dumps(dict(result=result, detail=detail)).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'X-Shiur': '1'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=15) as response:
        print(response.read().decode('utf-8'))


if __name__ == '__main__':
    main()
