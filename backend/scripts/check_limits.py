"""Load check for the demo limits against a running server.

Start a server with AI off and small limits, e.g.:

    AI_ENABLED=false LIMIT_FILES_PER_DAY=7 TRUST_PROXY=true LIMITS_SALT=check-limits DATA_DIR=/tmp/limits-check \\
        ./venv/bin/uvicorn app.main:app --port 8101

then run ``python scripts/check_limits.py http://localhost:8101 7``. It fires
concurrent requests from several simulated visitors and checks that each one
gets exactly the allowed number through: no lost updates under load.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

VISITORS = 5
REQUESTS_PER_VISITOR = 20


def hit(base: str, visitor: int) -> int:
    request = urllib.request.Request(
        f"{base}/api/datasets/samples/saas_churn",
        method="POST",
        headers={"X-Forwarded-For": f"203.0.113.{visitor}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            assert json.loads(exc.read())["error"]["code"] == "limit_reached"
        return exc.code


def main() -> int:
    base, limit = sys.argv[1].rstrip("/"), int(sys.argv[2])
    jobs = [v for v in range(1, VISITORS + 1) for _ in range(REQUESTS_PER_VISITOR)]
    with ThreadPoolExecutor(max_workers=32) as pool:
        results = list(pool.map(lambda v: (v, hit(base, v)), jobs))
    ok = Counter(v for v, status in results if status == 200)
    other = Counter(status for _, status in results if status not in (200, 429))
    print(f"{len(jobs)} requests from {VISITORS} visitors, limit {limit} each")
    for v in range(1, VISITORS + 1):
        print(f"  visitor {v}: {ok[v]} allowed")
    if other:
        print(f"  unexpected statuses: {dict(other)}")
    passed = all(ok[v] == limit for v in range(1, VISITORS + 1)) and not other
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
