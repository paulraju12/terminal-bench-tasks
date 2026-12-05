#!/bin/bash
set -euo pipefail
cat > /app/report.py << 'PYEOF'
"""Reference implementation used by the verifier (kept independent of the agent's file)."""
from __future__ import annotations

import gzip
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

NAME_RE = re.compile(r"^access\.log(\.[0-9]+(\.gz)?)?$")
LINE_RE = re.compile(
    r'^(\S+) - - \[(\d{2})/([A-Z][a-z]{2})/(\d{4}):(\d{2}):(\d{2}):(\d{2}) ([+-])(\d{2})(\d{2})\] '
    r'"([A-Z]+) (\S+) HTTP/1\.[01]" (\d{3}) (\d+|-) rt=(\d+\.\d{3}|-)$'
)
MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def _lines(path: Path):
    data = path.read_bytes()
    if path.name.endswith(".gz"):
        data = gzip.decompress(data)
    for raw in data.decode("utf-8").split("\n"):
        yield raw[:-1] if raw.endswith("\r") else raw


def parse(line: str):
    m = LINE_RE.match(line)
    if not m:
        return None
    ip, dd, mon, yyyy, hh, mi, ss, sign, oh, om, _meth, _path, status, _size, rt = m.groups()
    if mon not in MONTHS or int(oh) > 14 or int(om) > 59:
        return None
    try:
        local = datetime(int(yyyy), MONTHS[mon], int(dd), int(hh), int(mi), int(ss))
    except ValueError:
        return None
    off = timedelta(hours=int(oh), minutes=int(om))
    utc = local - off if sign == "+" else local + off
    ms = None if rt == "-" else int(rt.split(".")[0]) * 1000 + int(rt.split(".")[1])
    return utc.replace(tzinfo=timezone.utc), ip, int(status), ms


def build(log_dir: str) -> str:
    buckets = defaultdict(lambda: {"n": 0, "ips": set(), "ms": [], "err": 0})
    for p in sorted(Path(log_dir).iterdir()):
        if not p.is_file() or p.name.endswith(".gz") or not NAME_RE.match(p.name):
            continue
        for line in _lines(p):
            rec = parse(line)
            if rec is None:
                continue
            utc, ip, status, ms = rec
            b = buckets[utc.strftime("%Y-%m-%dT%H:00Z")]
            b["n"] += 1
            b["ips"].add(ip)
            b["err"] += 500 <= status <= 599
            if ms is not None:
                b["ms"].append(ms)
    out = ["hour_utc,requests,unique_ips,p95_ms,errors_5xx"]
    for hour in sorted(buckets):
        b = buckets[hour]
        s = sorted(b["ms"])
        p95 = str(s[(95 * len(s) + 99) // 100 - 1]) if s else ""
        out.append(f"{hour},{b['n']},{len(b['ips'])},{p95},{b['err']}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(build(sys.argv[1]))
PYEOF
