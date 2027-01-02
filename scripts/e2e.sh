#!/usr/bin/env bash
# End-to-end test of the crap4blood binary on tests/sample with stored LCOV files.
# Usage: scripts/e2e.sh BINARY
set -euo pipefail
cd "$(dirname "$0")/.."
bin="$(cd "$(dirname "${1:?usage: scripts/e2e.sh BINARY}")" && pwd)/$(basename "$1")"
fixtures=tests/fixtures
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# These scripts use their own directories, so they run at the same time as the other cases.
python3 -I scripts/e2e_baseline.py "$bin" >"$tmp/baseline.log" 2>&1 &
baseline=$!
python3 -I scripts/e2e_config.py "$bin" >"$tmp/config.log" 2>&1 &
config=$!
# This script also runs scripts/e2e_pwd.py: the tool gets the working directory from the operating system and does not need PWD.
python3 -I scripts/e2e_windows.py "$bin" >"$tmp/windows.log" 2>&1 &
windows=$!

# expect_exit CODE NAME COMMAND...: run the command, compare the exit code.
expect_exit() {
  local want="$1" name="$2"
  shift 2
  local got=0
  "$@" >"$tmp/out" 2>"$tmp/err" || got=$?
  if [ "$got" -ne "$want" ]; then
    echo "e2e FAIL: $name: exit code $got, expected $want" >&2
    cat "$tmp/err" >&2
    exit 1
  fi
  echo "e2e ok: $name (exit $got)"
}

expect_exit 1 "failing function" "$bin" tests/sample --lcov "$fixtures/sample.lcov"
diff -u "$fixtures/sample.expected" "$tmp/out" || { echo "e2e FAIL: table differs" >&2; exit 1; }
[ ! -s "$tmp/err" ] || { echo "e2e FAIL: stderr is not empty" >&2; exit 1; }

expect_exit 0 "all functions pass" "$bin" tests/sample --lcov "$fixtures/sample-full.lcov"
grep -qx 'PASS 6 functions' "$tmp/out" || { echo "e2e FAIL: no PASS line" >&2; exit 1; }

# expect_table NAME PROJECT: the table for PROJECT and sample.lcov must be sample.expected.
expect_table() {
  expect_exit 1 "$1" "$bin" "$2" --lcov "$fixtures/sample.lcov"
  diff -u "$fixtures/sample.expected" "$tmp/out" || { echo "e2e FAIL: $1: table differs" >&2; exit 1; }
}

# The manifest reader must accept each manifest form that Blood accepts. A function outside `src` must not be analyzed.
copy="$tmp/sample"
cp -r tests/sample "$copy"
printf 'namespace sample\n\npub fn extra() -> i64 {\n    1\n}\n' >"$copy/extra.blood"
printf 'Package { name: "sample", src: "src" }\n' >"$copy/package.blood"
expect_table "one-line manifest" "$copy"
printf 'Package {\n    name: "sample" // name\n    src: "src" // sources\n}\n' >"$copy/package.blood"
expect_table "manifest with comments" "$copy"

# Other tools write the same file as an absolute path, a ./ or ../ path or a path with backslashes, with CRLF line
# endings, checksums and other record types. Each spelling must give the same table as sample.expected.
spelled="$tmp/spelled.lcov"
root="$(pwd)/tests/sample"
cr="$(printf '\r')" # BSD sed does not read \r in a replacement
for spelling in "$root/src/main.blood" "./src/main.blood" "../sample/src/main.blood" 'src\main.blood' \
  "$root/src/../src/main.blood"; do
  {
    printf 'TN:\nVER:1\nSF:%s\nFN:3,sample.identity\nFNDA:1,sample.identity\nBRDA:8,0,0,1\n' "$spelling"
    sed -e '1,2d' -e '$d' "$fixtures/sample.lcov" | sed -e 's/^DA:\([0-9]*\),\([0-9]*\)$/DA:\1,\2,abc=/'
    printf 'LF:10\nLH:6\nend_of_record\n'
  } | sed -e "s/\$/$cr/" >"$spelled"
  expect_exit 1 "LCOV path $spelling" "$bin" tests/sample --lcov "$spelled"
  diff -u "$fixtures/sample.expected" "$tmp/out" || { echo "e2e FAIL: $spelling: table differs" >&2; exit 1; }
done

# A leading UTF-8 byte order mark in the manifest, the sources and the LCOV file changes nothing. A UTF-16 LCOV file is
# an error with exit code 2 and no trap.
bom="$tmp/bom"
cp -r tests/sample "$bom"
for file in "$bom/package.blood" "$bom"/src/*.blood; do
  printf '\357\273\277' | cat - "$file" >"$file.new" && mv "$file.new" "$file"
done
printf '\357\273\277' | cat - "$fixtures/sample.lcov" >"$tmp/bom.lcov"
expect_exit 1 "BOM in manifest, sources and LCOV" "$bin" "$bom" --lcov "$tmp/bom.lcov"
diff -u "$fixtures/sample.expected" "$tmp/out" || { echo "e2e FAIL: BOM: table differs" >&2; exit 1; }
sed -e '1d' "$fixtures/sample.lcov" | { printf '\357\273\277'; cat; } >"$tmp/bom-sf.lcov"
expect_exit 1 "BOM before the first SF record, JSON" "$bin" "$bom" --lcov "$tmp/bom-sf.lcov" --json
diff -u "$fixtures/sample.expected.json" "$tmp/out" || { echo "e2e FAIL: BOM: JSON differs" >&2; exit 1; }
python3 -I -c 'import sys; sys.stdout.buffer.write(open(sys.argv[1], encoding="utf-8").read().encode("utf-16"))' \
  "$fixtures/sample.lcov" >"$tmp/utf16.lcov"
expect_exit 2 "UTF-16 LCOV file" "$bin" tests/sample --lcov "$tmp/utf16.lcov"
! grep -qi 'trap' "$tmp/err" || { echo "e2e FAIL: UTF-16 LCOV file caused a trap" >&2; exit 1; }

# A path that has the right file name in the wrong directory must not match: the coverage is 0 and no function passes.
sed -e 's|^SF:.*|SF:other/main.blood|' "$fixtures/sample.lcov" >"$tmp/other.lcov"
expect_exit 1 "LCOV path of another directory" "$bin" tests/sample --lcov "$tmp/other.lcov"
grep -q 'sample.identity *1 *0.0%' "$tmp/out" || { echo "e2e FAIL: another directory matched" >&2; exit 1; }

(cd tests/sample && expect_exit 1 "default project, absolute LCOV path" "$bin" --lcov "$OLDPWD/$fixtures/sample.lcov")
# The JSON output and the table give the same exit code for the same input and the same threshold.
expect_exit 1 "--json, failing function" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --json
diff -u "$fixtures/sample.expected.json" "$tmp/out" || { echo "e2e FAIL: JSON differs" >&2; exit 1; }
python3 -I -m json.tool "$tmp/out" >/dev/null || { echo "e2e FAIL: JSON is not valid" >&2; exit 1; }
expect_exit 0 "--json, all functions pass" "$bin" tests/sample --lcov "$fixtures/sample-full.lcov" --json
grep -q '"passed":true' "$tmp/out" || { echo "e2e FAIL: JSON does not pass" >&2; exit 1; }
# --summary writes totals and the worst function. The exit code is the same as for the full report.
expect_exit 1 "--summary, failing function" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --summary
diff -u "$fixtures/sample-summary.expected" "$tmp/out" || { echo "e2e FAIL: summary differs" >&2; exit 1; }
expect_exit 1 "--summary --json, failing function" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --summary --json
diff -u "$fixtures/sample-summary.expected.json" "$tmp/out" || { echo "e2e FAIL: JSON summary differs" >&2; exit 1; }
expect_exit 0 "--summary, all functions pass" "$bin" tests/sample --lcov "$fixtures/sample-full.lcov" --summary
grep -qx 'failed: 0' "$tmp/out" || { echo "e2e FAIL: the summary has failures" >&2; exit 1; }
expect_exit 0 "--summary --json, all functions pass" "$bin" tests/sample --lcov "$fixtures/sample-full.lcov" --summary --json
grep -q '"passed":true,"summary":' "$tmp/out" || { echo "e2e FAIL: the JSON summary does not pass" >&2; exit 1; }
expect_exit 2 "--summary, malformed LCOV" "$bin" tests/sample --lcov "$fixtures/sample-malformed.lcov" --summary
[ ! -s "$tmp/out" ] || { echo "e2e FAIL: a tool error wrote a report" >&2; exit 1; }
# The display options change only the table rows and the JSON list. They never change the exit code or the final line.
sample=("$bin" tests/sample --lcov "$fixtures/sample.lcov")
expect_exit 1 "--sort crap" "${sample[@]}" --sort crap
diff -u "$fixtures/sample.expected" "$tmp/out" || { echo "e2e FAIL: --sort crap differs" >&2; exit 1; }
expect_exit 1 "--failed" "${sample[@]}" --failed
diff -u "$fixtures/sample-failed.expected" "$tmp/out" || { echo "e2e FAIL: --failed differs" >&2; exit 1; }
expect_exit 1 "--sort name --top 1 --json" "${sample[@]}" --sort name --top 1 --json
diff -u "$fixtures/sample-top.expected.json" "$tmp/out" || { echo "e2e FAIL: --top JSON differs" >&2; exit 1; }
expect_exit 1 "--sort file --top 1 hides the failing function" "${sample[@]}" --sort file --top 1
! grep -q 'sample.untested' "$tmp/out" || { echo "e2e FAIL: --top 1 shows sample.untested" >&2; exit 1; }
grep -qx 'FAIL 1/6 functions have CRAP >= 6.00' "$tmp/out" || { echo "e2e FAIL: --top changed the final line" >&2; exit 1; }
expect_exit 0 "--failed --json, all functions pass" "$bin" tests/sample --lcov "$fixtures/sample-full.lcov" --failed --json
grep -qx '{"threshold":6.0,"passed":true,"functions":\[\]}' "$tmp/out" || { echo "e2e FAIL: --failed JSON is not empty" >&2; exit 1; }
# expect_usage_error ARGUMENT...: exit code 2, no report on stdout and an error on stderr.
expect_usage_error() {
  expect_exit 2 "sample $*" "${sample[@]}" "$@"
  [ ! -s "$tmp/out" ] || { echo "e2e FAIL: $*: a usage error wrote a report" >&2; exit 1; }
  grep -q '^crap4blood: --' "$tmp/err" || { echo "e2e FAIL: $*: no error message" >&2; exit 1; }
}
for bad in 0 -1 +1 1.5 abc 18446744073709551616 ""; do
  expect_usage_error --top "$bad"
done
for bad in line CRAP ""; do
  expect_usage_error --sort "$bad"
done
expect_usage_error --top
expect_usage_error --sort
expect_usage_error --summary --top 1
expect_usage_error --failed --summary
expect_usage_error --summary --json --sort crap
# An excluded function is not in a report and does not change the exit code. LCOV records of excluded files add nothing.
generated="$tmp/generated"
cp -r tests/sample "$generated"
mkdir "$generated/src/generated"
printf 'namespace sample\n\npub fn made(a: bool, b: bool) -> i64 {\n    if a && b { 1 } else { 2 }\n}\n' >"$generated/src/generated/made.blood"
{ cat "$fixtures/sample.lcov"; printf 'SF:src/generated/made.blood\nDA:4,0\nend_of_record\n'; } >"$tmp/generated.lcov"
expect_exit 1 "generated file without exclusion" "$bin" "$generated" --lcov "$tmp/generated.lcov"
grep -q 'sample.made' "$tmp/out" || { echo "e2e FAIL: the generated file is not analyzed" >&2; exit 1; }
expect_exit 1 "--exclude src/generated/**" "$bin" "$generated" --lcov "$tmp/generated.lcov" --exclude 'src/generated/**'
diff -u "$fixtures/sample.expected" "$tmp/out" || { echo "e2e FAIL: --exclude differs" >&2; exit 1; }
both=("$bin" "$generated" --lcov "$tmp/generated.lcov" --exclude './src/generated/*' --exclude-fn sample.untested)
expect_exit 0 "--exclude-fn sample.untested" "${sample[@]}" --exclude-fn sample.untested
diff -u "$fixtures/sample-exclude.expected" "$tmp/out" || { echo "e2e FAIL: --exclude-fn differs" >&2; exit 1; }
expect_exit 0 "--exclude and --exclude-fn, JSON" "${both[@]}" --json
diff -u "$fixtures/sample-exclude.expected.json" "$tmp/out" || { echo "e2e FAIL: --exclude-fn JSON differs" >&2; exit 1; }
expect_exit 0 "exclusions with --summary" "${both[@]}" --summary
diff -u "$fixtures/sample-exclude-summary.expected" "$tmp/out" || { echo "e2e FAIL: --exclude summary differs" >&2; exit 1; }
expect_exit 0 "exclusions with --sort name --top 1 --json" "${both[@]}" --sort name --top 1 --json
sed -e 's/"passed":false/"passed":true/' "$fixtures/sample-top.expected.json" | diff -u - "$tmp/out" || { echo "e2e FAIL: --exclude with --top differs" >&2; exit 1; }
expect_exit 0 "exclusions with --failed" "${both[@]}" --failed
grep -qx 'PASS 5 functions' "$tmp/out" || { echo "e2e FAIL: --exclude with --failed differs" >&2; exit 1; }
expect_exit 1 "patterns that match nothing" "${sample[@]}" --exclude 'none/**' --exclude-fn untested --exclude-fn SAMPLE.untested
diff -u "$fixtures/sample.expected" "$tmp/out" || { echo "e2e FAIL: patterns that match nothing changed the table" >&2; exit 1; }
[ ! -s "$tmp/err" ] || { echo "e2e FAIL: patterns that match nothing wrote a warning" >&2; exit 1; }
for all in "--exclude **" "--exclude-fn *"; do
  expect_exit 2 "$all removes every function" "${sample[@]}" "${all% *}" "${all#* }"
  [ ! -s "$tmp/out" ] || { echo "e2e FAIL: $all: wrote a report" >&2; exit 1; }
  grep -q '^crap4blood: the exclusions remove every function' "$tmp/err" || { echo "e2e FAIL: $all: no error message" >&2; exit 1; }
done
for bad in "" ./ /src/main.blood src/ src/../src/main.blood; do
  expect_usage_error --exclude "$bad"
done
expect_usage_error --exclude-fn ""
expect_usage_error --exclude
expect_usage_error --exclude-fn
# expect_same FILE NAME: the last output must be FILE.
expect_same() {
  diff -u "$1" "$tmp/out" || { echo "e2e FAIL: $2 differs" >&2; exit 1; }
}
# --format selects one of five formats. All formats give the same exit code. --json is the same as --format json.
full=("$bin" tests/sample --lcov "$fixtures/sample-full.lcov")
expect_exit 1 "--format table" "${sample[@]}" --format table
expect_same "$fixtures/sample.expected" "--format table"
expect_exit 1 "--format json" "${sample[@]}" --format json
expect_same "$fixtures/sample.expected.json" "--format json"
expect_exit 1 "--json --format json" "${sample[@]}" --json --format json
expect_same "$fixtures/sample.expected.json" "--json --format json"
expect_exit 1 "--format markdown" "${sample[@]}" --format markdown
expect_same "$fixtures/sample.expected.md" "--format markdown"
expect_exit 1 "--format github" "${sample[@]}" --format github
expect_same "$fixtures/sample.expected.github" "--format github"
expect_exit 1 "--format sarif" "${sample[@]}" --format sarif
expect_same "$fixtures/sample.expected.sarif" "--format sarif"
# sarif_results COUNT NAME: the last output must be SARIF 2.1.0 with COUNT results.
sarif_results() {
  python3 -I -c 'import json, sys
log = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(log["version"] != "2.1.0" or len(log["runs"][0]["results"]) != int(sys.argv[2]))' "$tmp/out" "$1" ||
    { echo "e2e FAIL: $2: SARIF is not valid or does not have $1 results" >&2; exit 1; }
}
sarif_results 1 "--format sarif"
expect_exit 0 "--format markdown, all functions pass" "${full[@]}" --format markdown
[ "$(grep -c '| PASS |$' "$tmp/out")" -eq 6 ] || { echo "e2e FAIL: Markdown does not have 6 PASS rows" >&2; exit 1; }
[ "$(tail -n 1 "$tmp/out")" = 'PASS 6 functions' ] || { echo "e2e FAIL: Markdown has no PASS line" >&2; exit 1; }
expect_exit 0 "--format github, all functions pass" "${full[@]}" --format github
expect_same /dev/null "--format github, all functions pass"
expect_exit 0 "--format sarif, all functions pass" "${full[@]}" --format sarif
sarif_results 0 "--format sarif, all functions pass"
# The display options and the exclusions apply to the new formats. A hidden failure keeps exit code 1.
expect_exit 1 "--format markdown --failed" "${sample[@]}" --format markdown --failed
sed -e '/| PASS |$/d' "$fixtures/sample.expected.md" >"$tmp/failed.md"
expect_same "$tmp/failed.md" "--format markdown --failed"
expect_exit 1 "--format github --sort file --top 1 hides the failing function" "${sample[@]}" --format github --sort file --top 1
expect_same /dev/null "--format github --sort file --top 1"
expect_exit 1 "--format sarif --sort file --top 1 hides the failing function" "${sample[@]}" --format sarif --sort file --top 1
sarif_results 0 "--format sarif --sort file --top 1"
expect_exit 0 "--format markdown with exclusions" "${both[@]}" --format markdown
sed -e '/| FAIL |$/d' -e 's/^FAIL .*/PASS 5 functions/' "$fixtures/sample.expected.md" >"$tmp/exclude.md"
expect_same "$tmp/exclude.md" "--format markdown with exclusions"
expect_exit 0 "--format github with exclusions" "${both[@]}" --format github
expect_same /dev/null "--format github with exclusions"
expect_exit 0 "--format sarif with exclusions" "${both[@]}" --format sarif
sarif_results 0 "--format sarif with exclusions"
expect_exit 1 "--summary --format table" "${sample[@]}" --summary --format table
expect_same "$fixtures/sample-summary.expected" "--summary --format table"
expect_exit 1 "--summary --format json" "${sample[@]}" --summary --format json
expect_same "$fixtures/sample-summary.expected.json" "--summary --format json"
expect_exit 1 "--summary --format markdown" "${sample[@]}" --summary --format markdown
expect_same "$fixtures/sample-summary.expected.md" "--summary --format markdown"
for other in table markdown github sarif; do
  expect_usage_error --json --format "$other"
  expect_usage_error --format "$other" --json
done
for bad in xml JSON ""; do
  expect_usage_error --format "$bad"
done
expect_usage_error --format
expect_usage_error --summary --format github
expect_usage_error --format sarif --summary
# The score 20 of sample.untested is a boundary: a score equal to the threshold fails.
for format in "" "--json" "--format markdown" "--format github" "--format sarif"; do
  expect_exit 1 "--threshold 20 $format (score equals threshold)" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --threshold 20 $format
  expect_exit 0 "--threshold 20.5 $format" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --threshold 20.5 $format
  expect_exit 1 "--threshold 1 $format" "$bin" tests/sample --lcov "$fixtures/sample-full.lcov" --threshold 1 $format
done
for bad in 0 -1 nan inf abc 1e999 ""; do
  expect_exit 2 "--threshold '$bad'" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --threshold "$bad"
  expect_exit 2 "--threshold '$bad' --json" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --threshold "$bad" --json
done
expect_exit 2 "--threshold without value" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --threshold
expect_exit 2 "unknown option" "$bin" tests/sample --lcov "$fixtures/sample.lcov" --bogus
expect_exit 2 "extra argument" "$bin" tests/sample extra --lcov "$fixtures/sample.lcov"
expect_exit 2 "malformed LCOV" "$bin" tests/sample --lcov "$fixtures/sample-malformed.lcov"
expect_exit 2 "missing LCOV file" "$bin" tests/sample --lcov "$fixtures/none.lcov"
expect_exit 2 "missing project" "$bin" tests/none --lcov "$fixtures/sample.lcov"
# An invalid config is an error before bloodwork starts. This PATH contains no bloodwork.
configured="$tmp/configured"
cp -r tests/sample "$configured"
expect_exit 2 "no bloodwork" env PATH="$tmp/none" "$bin" "$configured"
grep -q '^crap4blood: bloodwork is not installed' "$tmp/err" || { echo "e2e FAIL: the PATH contains bloodwork" >&2; exit 1; }
cp "$fixtures/config/bad-value.json" "$configured/crap4blood.json"
expect_exit 2 "invalid config, no bloodwork" env PATH="$tmp/none" "$bin" "$configured"
grep -q '^crap4blood: invalid config .*crap4blood.json: threshold needs' "$tmp/err" || { echo "e2e FAIL: no config error" >&2; exit 1; }
expect_exit 0 "--version" "$bin" --version
expect_exit 0 "--help" "$bin" --help
# Symbolic links to the project in the project argument, the current directory and the LCOV paths.
python3 -I scripts/e2e_symlink.py "$bin"
wait "$baseline" || { cat "$tmp/baseline.log" >&2; exit 1; }
cat "$tmp/baseline.log"
wait "$config" || { cat "$tmp/config.log" >&2; exit 1; }
cat "$tmp/config.log"
wait "$windows" || { cat "$tmp/windows.log" >&2; exit 1; }
cat "$tmp/windows.log"
echo "e2e: all checks passed"
