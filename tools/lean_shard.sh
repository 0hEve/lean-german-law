#!/bin/sh
# Check one shard: lean_shard.sh Gen/Checks/C000.lean OUTDIR
# Writes OUTDIR/<name>.status: "PASS|FAIL <shard> <seconds>s <peakRSS>MB",
# and the error output to OUTDIR/<name>.err on failure.
f="$1"; out="$2"; n=$(basename "$f" .lean)
s=$(date +%s)
if /usr/bin/time -l lake env lean "$f" > "$out/$n.log" 2> "$out/$n.time"; then st=PASS; else st=FAIL; fi
e=$(date +%s)
# macOS time -l reports bytes; GNU time -v is not used here
rss=$(awk '/maximum resident set size/ {printf "%d", $1/1048576}' "$out/$n.time")
echo "$st $f $((e - s))s ${rss}MB" > "$out/$n.status"
if [ "$st" = FAIL ]; then
  echo "FAIL $f" >&2
  head -c 2000 "$out/$n.log" >&2
fi
