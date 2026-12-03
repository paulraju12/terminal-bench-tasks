"""Deterministic generator for rotated nginx-style access logs, with traps.

Used at task-authoring time to build environment/logs (seed 1) and by the
verifier to build hidden datasets with other seeds.
"""
from __future__ import annotations

import gzip
import io
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
OFFSETS = ["+0000", "+0530", "-0700", "+0100", "-0430", "+0545", "-0930"]
PATHS = ["/", "/login", "/api/orders", "/api/orders/42", "/static/app.js", "/caf%C3%A9", "/search?q=a+b"]
METHODS = ["GET", "GET", "GET", "POST", "PUT", "DELETE"]
STATUSES = [200] * 14 + [201, 204, 301, 304, 404, 404, 499, 500, 502, 503, 599]


def _ips(rng: random.Random) -> list[str]:
    v4 = [f"10.{rng.randint(0, 3)}.{rng.randint(0, 9)}.{rng.randint(1, 30)}" for _ in range(40)]
    v6 = [f"2001:db8::{rng.randint(1, 60):x}" for _ in range(12)]
    return v4 + v6


def _fmt_local(utc: datetime, offset: str) -> str:
    sign = 1 if offset[0] == "+" else -1
    delta = timedelta(hours=int(offset[1:3]), minutes=int(offset[3:5]))
    local = utc + sign * delta
    return f"{local.day:02d}/{MONTHS[local.month - 1]}/{local.year}:{local:%H:%M:%S} {offset}"


def _line(rng, ips, utc, rt=None) -> str:
    offset = rng.choice(OFFSETS)
    status = rng.choice(STATUSES)
    size = "-" if status in (204, 304) else str(rng.randint(0, 50000))
    if rt is None:
        rt = "-" if rng.random() < 0.06 else f"{rng.randint(0, 2400) / 1000:.3f}"
    return (f'{rng.choice(ips)} - - [{_fmt_local(utc, offset)}] '
            f'"{rng.choice(METHODS)} {rng.choice(PATHS)} HTTP/1.{rng.choice("01")}" {status} {size} rt={rt}')


def _malformed(rng, ips, utc) -> str:
    good = _line(rng, ips, utc)
    kind = rng.randrange(9)
    if kind == 0:
        return good[: rng.randint(10, len(good) - 5)]                      # truncated
    if kind == 1:
        return good.replace("[", "", 1)                                     # missing bracket
    if kind == 2:
        return good.rsplit(" rt=", 1)[0]                                    # no rt field
    if kind == 3:
        return good.replace(f"/{MONTHS[utc.month - 1]}/", "/Foo/", 1)       # bad month
    if kind == 4:                                                           # impossible date
        i = good.index("[") + 1
        return good[:i] + "30/Feb" + good[i + 6:]
    if kind == 5:                                                           # hour 24
        i = good.index(":", good.index("[")) + 1
        return good[:i] + "24" + good[i + 2:]
    if kind == 6:
        return good.replace("rt=", "rt=abc", 1)                             # bad rt
    if kind == 7:
        return ""                                                           # blank line
    head, tail = good.split('" ', 1)                                        # bad status "2OO"
    return head + '" 2OO' + tail[3:]


def generate(out_dir: str | Path, seed: int, n: int = 1500) -> None:
    rng = random.Random(seed)
    ips = _ips(rng)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    start = datetime(2026, 3, 28, 20, 0, tzinfo=timezone.utc) + timedelta(hours=rng.randint(0, 6))
    lines = []
    for _ in range(n):
        utc = start + timedelta(seconds=rng.randint(0, 30 * 3600))
        lines.append(_malformed(rng, ips, utc) if rng.random() < 0.05 else _line(rng, ips, utc))
    # Edge case: an hour (far from the rest) where every request has rt=-  -> empty p95.
    lonely = start + timedelta(hours=40, minutes=7)
    for k in range(3):
        lines.append(_line(rng, ips, lonely + timedelta(minutes=k), rt="-"))
    # Edge case: exactly one timed request in its own hour.
    single = start + timedelta(hours=43, minutes=1)
    lines.append(_line(rng, ips, single, rt="0.007"))
    rng.shuffle(lines)

    q = len(lines) // 4
    parts = [lines[:q], lines[q:2 * q], lines[2 * q:3 * q], lines[3 * q:]]
    (out / "access.log").write_text("\n".join(parts[0]) + "\n")
    (out / "access.log.1").write_bytes(("\r\n".join(parts[1]) + "\r\n").encode())  # CRLF file
    for name, chunk in (("access.log.2.gz", parts[2]), ("access.log.3.gz", parts[3])):
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
            gz.write(("\n".join(chunk) + "\n").encode())
        (out / name).write_bytes(buf.getvalue())
    # Decoys that must NOT be read.
    decoy = "\n".join(_line(rng, ips, start + timedelta(hours=3)) for _ in range(50)) + "\n"
    (out / "access.log.bak").write_text(decoy)
    (out / "error.log").write_text(decoy)
    (out / "access.log.4.gz.tmp").write_text(decoy)


if __name__ == "__main__":
    generate(sys.argv[1], int(sys.argv[2]))
