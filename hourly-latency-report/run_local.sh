#!/bin/bash
# Local check without Docker: oracle must pass, and every buggy variant must FAIL.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
run_tests() {  # $1 = app dir
  APP_DIR="$1" TESTS_DIR="$HERE/tests" uvx -q -p 3.13 -w pytest==8.4.1 pytest -q -p no:cacheprovider "$HERE/tests/test_outputs.py" >"$WORK/last.log" 2>&1
}
fresh_app() {  # $1 = name
  local app="$WORK/$1"; mkdir -p "$app"; cp -R "$HERE/environment/logs" "$app/logs"; echo "$app"
}

app=$(fresh_app oracle)
sed "s#/app/report.py#$app/report.py#" "$HERE/solution/solve.sh" | bash
if run_tests "$app"; then echo "PASS  oracle solution"; else echo "FAIL  oracle solution (should pass)"; tail -30 "$WORK/last.log"; fi

mutant() {  # $1 = label, $2 = python expression applied to the reference source
  app=$(fresh_app "m$RANDOM")
  python3 -c "import sys;s=open(sys.argv[1]).read();n=$2;assert n!=s,'mutation did not apply';open(sys.argv[2],'w').write(n)" \
    "$HERE/tests/reference.py" "$app/report.py" || { echo "ERROR mutation: $1"; return; }
  if run_tests "$app"; then echo "MISS  $1 (verifier did not catch it)"; else echo "CAUGHT $1"; fi
}
mutant "ignores .gz rotations"           's.replace("if not (p.is_file() and NAME_RE.match(p.name)):", "if not p.is_file() or p.name.endswith(\".gz\") or not NAME_RE.match(p.name):")'
mutant "reads decoy files too"           's.replace("if not (p.is_file() and NAME_RE.match(p.name)):", "if not p.is_file() or p.name.endswith(\".tmp\"):")'
mutant "buckets by local time"           's.replace("utc = local - off if sign == \"+\" else local + off", "utc = local")'
mutant "subtracts offset with wrong sign" 's.replace("utc = local - off if sign == \"+\" else local + off", "utc = local + off if sign == \"+\" else local - off")'
mutant "counts rt=- as 0 ms in p95"      's.replace("ms = None if rt == \"-\" else", "ms = 0 if rt == \"-\" else")'
mutant "p95 by floor instead of ceil"    's.replace("(95 * len(s) + 99) // 100 - 1", "max(0, (95 * len(s)) // 100 - 1)")'
mutant "keeps CR on CRLF lines"          's.replace("yield raw[:-1] if raw.endswith(\"\\r\") else raw", "yield raw")'
mutant "accepts impossible dates"        's.replace("    except ValueError:\n        return None", "    except ValueError:\n        local = datetime(int(yyyy), 1, 1)")'
mutant "counts 4xx as errors"            's.replace("500 <= status <= 599", "400 <= status <= 599")'
mutant "unique_ips counts requests"      's.replace("len(b[\x27ips\x27])", "b[\x27n\x27]")'
rm -rf "$WORK"
