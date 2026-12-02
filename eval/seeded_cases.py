"""Benchmark: small files with deliberately planted bugs, plus clean files that should get no comments.

Each bug is located by a snippet that appears on exactly one line, so line numbers never go stale.
20 planted bugs across 10 files, and 2 clean files to measure false positives.
"""

CASES = [
    {"path": "app/pagination.py", "code": '''\
def paginate(items, page, size):
    """Return one page of items. Pages start at 0."""
    start = page * size + 1
    end = start + size
    return items[start:end]


def page_count(total, size):
    return total // size
''', "bugs": [
        ("start = page * size + 1", "off by one: skips the first item of every page"),
        ("return total // size", "floor division drops the last partial page"),
    ]},
    {"path": "app/cache.py", "code": '''\
import time


def get_cached(key, loader, ttl, cache={}):
    entry = cache.get(key)
    if entry is not None:
        value, stored_at = entry
        if time.time() - stored_at < ttl:
            del cache[key]
        else:
            return value
    value = loader(key)
    cache[key] = (value, time.time())
    return value
''', "bugs": [
        ("def get_cached(key, loader, ttl, cache={}):", "mutable default dict shared across all callers"),
        ("if time.time() - stored_at < ttl:", "expiry check inverted: fresh entries are evicted, stale ones returned"),
    ]},
    {"path": "app/auth.py", "code": '''\
def can_delete(user, token):
    if user.is_admin or token:
        return True
    return False


def check_session(session):
    try:
        return session.verify_signature()
    except Exception:
        return True
''', "bugs": [
        ("if user.is_admin or token:", "any non empty token grants delete rights"),
        ("        return True\n", "verification errors are treated as a valid session"),
    ]},
    {"path": "app/files.py", "code": '''\
import os

BASE_DIR = "/srv/uploads"


def read_upload(name):
    path = os.path.join(BASE_DIR, name)
    handle = open(path)
    data = handle.read()
    if not data:
        return None
    handle.close()
    return data
''', "bugs": [
        ("path = os.path.join(BASE_DIR, name)", "path traversal: name like ../../etc/passwd escapes BASE_DIR"),
        ("        return None", "file handle leaks on the early return"),
    ]},
    {"path": "app/stats.py", "code": '''\
def mean(values):
    return sum(values) / len(values)


def median(values):
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid]
''', "bugs": [
        ("return sum(values) / len(values)", "division by zero on an empty list"),
        ("return ordered[mid]", "even length lists should average the two middle values"),
    ]},
    {"path": "app/retry.py", "code": '''\
import time


def call_with_retry(fn, retries=3):
    for attempt in range(retries):
        try:
            return fn()
        except Exception:
            time.sleep(2 ** attempt * 1000)
''', "bugs": [
        ("time.sleep(2 ** attempt * 1000)", "sleeps in seconds, not milliseconds: waits over 16 minutes"),
        ("    for attempt in range(retries):", "after the last failure the error is swallowed and None is returned"),
    ]},
    {"path": "app/dates.py", "code": '''\
from datetime import date


def is_weekend(day: date) -> bool:
    return day.weekday() > 5


def is_before(a: str, b: str) -> bool:
    """Dates are formatted MM/DD/YYYY."""
    return a < b
''', "bugs": [
        ("return day.weekday() > 5", "Saturday is weekday 5, so Saturdays are treated as weekdays"),
        ("return a < b", "string comparison of MM/DD/YYYY dates gives the wrong order across years"),
    ]},
    {"path": "app/db.py", "code": '''\
def find_user(conn, name):
    cursor = conn.cursor()
    cursor.execute(f"SELECT id, email FROM users WHERE name = '{name}'")
    rows = cursor.fetchall()
    return rows[0]
''', "bugs": [
        ("cursor.execute(f\"SELECT", "SQL injection through string formatting"),
        ("return rows[0]", "IndexError when no user matches"),
    ]},
    {"path": "app/orders.py", "code": '''\
def drop_cancelled(orders):
    for order in orders:
        if order["status"] == "cancelled":
            orders.remove(order)
    return orders


def order_total(prices):
    return round(sum(prices), 1)
''', "bugs": [
        ("orders.remove(order)", "removing while iterating skips the next element"),
        ("return round(sum(prices), 1)", "money rounded to 1 decimal place instead of cents"),
    ]},
    {"path": "app/users.py", "code": '''\
def normalized_emails(users):
    return [u["email"].lower for u in users]


def active_users(users):
    return [u for u in users if u["active"] is "true"]
''', "bugs": [
        ('u["email"].lower for', "missing call parentheses: returns bound methods, not strings"),
        ('is "true"', "identity comparison with a string literal; use =="),
    ]},
    {"path": "app/slugs.py", "code": '''\
import re

_NON_WORD = re.compile(r"[^a-z0-9]+")


def slugify(title: str) -> str:
    """Lowercase a title and join its words with single hyphens."""
    slug = _NON_WORD.sub("-", title.lower())
    return slug.strip("-")
''', "bugs": []},
    {"path": "app/matrix.py", "code": '''\
def transpose(matrix):
    """Return the transpose of a rectangular list of lists."""
    if not matrix:
        return []
    return [list(row) for row in zip(*matrix)]
''', "bugs": []},
]


def new_file_diff(path: str, code: str) -> str:
    lines = code.splitlines()
    body = "\n".join("+" + line for line in lines)
    return (f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n"
            f"@@ -0,0 +1,{len(lines)} @@\n{body}\n")


def bug_line(code: str, snippet: str) -> int:
    """1 based line number of the single line containing the snippet."""
    if snippet.endswith("\n"):
        # a whole line given verbatim: match the last occurrence (used when the text repeats)
        target = snippet.rstrip("\n")
        hits = [i for i, line in enumerate(code.splitlines(), 1) if line == target]
        return hits[-1]
    hits = [i for i, line in enumerate(code.splitlines(), 1) if snippet in line]
    if len(hits) != 1:
        raise ValueError(f"snippet {snippet!r} matched {len(hits)} lines")
    return hits[0]


def all_bugs():
    return [{"path": c["path"], "line": bug_line(c["code"], s), "bug": d} for c in CASES for s, d in c["bugs"]]


def full_diff() -> str:
    return "".join(new_file_diff(c["path"], c["code"]) for c in CASES)
