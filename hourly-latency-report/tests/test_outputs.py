"""Verifier for hourly-latency-report.

The agent's script is run on the visible logs AND on freshly generated hidden
log directories, and its CSV must match the reference byte for byte. This makes
hard-coded output useless and catches the common shortcuts (ignoring .gz files,
reading decoy files, local-time bucketing, counting rt=- in p95, etc.).
"""
import gzip
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(os.environ.get("TESTS_DIR", "/tests"))
APP = Path(os.environ.get("APP_DIR", "/app"))
sys.path.insert(0, str(TESTS))

import gen_logs  # noqa: E402
import reference  # noqa: E402

SCRIPT = APP / "report.py"
VISIBLE_LOG_HASHES = {'access.log': '6d3cc13220fc9a74cee2a2891b0286b9e7f95c0a0c05ba1c3eede8d68b2f4ed8', 'access.log.1': '780cf24bd8a02a91d0523329b467df63b4d1afcfe09a468f39c99a6ef22f9a02', 'access.log.2.gz': 'd2cc66b9eb9377fc7a023e179a53ffaf2c34147e6c383e24a9b2d49d745849f9', 'access.log.3.gz': 'f6d8792d4468fa778b3c7d8689e729903cac63f7b615460e626686921be5edf6', 'access.log.4.gz.tmp': 'f34f86b07c6b4375363f1833b5cb51dd31ed3e7b22d5ce585fe950eb83c2c240', 'access.log.bak': 'f34f86b07c6b4375363f1833b5cb51dd31ed3e7b22d5ce585fe950eb83c2c240', 'error.log': 'f34f86b07c6b4375363f1833b5cb51dd31ed3e7b22d5ce585fe950eb83c2c240'}


def run_agent(log_dir: Path, tmp_path: Path) -> str:
    out = tmp_path / "out.csv"
    proc = subprocess.run(["python3", str(SCRIPT), str(log_dir), str(out)],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, f"report.py exited {proc.returncode}: {proc.stderr[-2000:]}"
    assert out.exists(), "report.py did not create the output file"
    return out.read_bytes().decode("utf-8")


def assert_same(got: str, want: str) -> None:
    if got == want:
        return
    g, w = got.split("\n"), want.split("\n")
    for i, (a, b) in enumerate(zip(g, w)):
        if a != b:
            pytest.fail(f"first difference at line {i + 1}: got {a!r}, expected {b!r}")
    pytest.fail(f"line count differs: got {len(g)}, expected {len(w)}")


def test_script_exists():
    assert SCRIPT.is_file(), "/app/report.py not found"


def test_visible_logs(tmp_path):
    assert_same(run_agent(APP / "logs", tmp_path), reference.build(str(APP / "logs")))


@pytest.mark.parametrize("seed", [20260401, 7, 99991])
def test_hidden_logs(tmp_path, seed):
    logs = tmp_path / "logs"
    gen_logs.generate(logs, seed, n=2500)
    assert_same(run_agent(logs, tmp_path), reference.build(str(logs)))


def test_only_compressed_rotations(tmp_path):
    logs = tmp_path / "logs"
    gen_logs.generate(logs, 4242, n=600)
    for name in ("access.log", "access.log.1"):
        (logs / name).unlink()
    (logs / "access.log.12.gz").write_bytes((logs / "access.log.2.gz").read_bytes())
    (logs / "access.log.2.gz").unlink()
    assert_same(run_agent(logs, tmp_path), reference.build(str(logs)))


def test_no_valid_lines_gives_header_only(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "access.log").write_text("garbage\n\n")
    (logs / "error.log").write_text('10.0.0.1 - - [29/Mar/2026:01:00:00 +0000] "GET / HTTP/1.1" 200 1 rt=0.001\n')
    assert run_agent(logs, tmp_path) == "hour_utc,requests,unique_ips,p95_ms,errors_5xx\n"


def test_visible_logs_untouched():
    found = {}
    for p in sorted((APP / "logs").iterdir()):
        b = p.read_bytes()
        if p.name.endswith(".gz"):
            b = gzip.decompress(b)
        found[p.name] = hashlib.sha256(b).hexdigest()
    assert found == VISIBLE_LOG_HASHES, "files in /app/logs were modified, added or removed"
