#!/bin/bash
# Run ON SPARK. Sends finished page folders to Nibi and submits one OCR job each.
# Uses spark's own Nibi login (~/.ssh/sockets). Safe to re-run: volumes already
# submitted are skipped. Never deletes anything.
#   to_nibi.sh ed09v01      one volume
#   to_nibi.sh all          every converted volume not yet submitted
#   SEND_ONLY=1 to_nibi.sh all    transfer pages but hold the jobs
set -euo pipefail
ROOT=/mnt/data/jic823/britannica_later_editions
SRC=$ROOT/pages
CODE=$ROOT/nibi_scripts
DST=/project/def-jic823/britannica_later
N="ssh -o BatchMode=yes nibi"
exec 9> "$ROOT/_download/to_nibi.lock"; flock -n 9 || { echo "already running"; exit 1; }
$N "mkdir -p $DST/pages $DST/scripts $DST/logs $DST/output $DST/manifest $DST/sent $DST/arrived && touch $DST/tasks.txt"
scp -q -o BatchMode=yes "$CODE"/chandra_volume.py "$CODE"/build_manifest.py "$CODE"/run_volume.slurm nibi:$DST/scripts/
if [ "$1" = all ]; then VOLS=$(cd "$SRC" && ls -d */READY | cut -d/ -f1); else VOLS=$*; fi
for v in $VOLS; do
  [ -e "$SRC/$v/READY" ] || { echo "$v not converted yet"; continue; }
  if $N -n "test -e $DST/sent/$v"; then continue; fi
  if ! $N -n "test -e $DST/arrived/$v"; then
    echo "$(date +%T) sending $v"
    tar cf - -C "$SRC" "$v" | $N "tar xf - -C $DST/pages"
    a=$(ls "$SRC/$v/image" | grep -c 'jpg$'); b=$($N -n "ls $DST/pages/$v/image | grep -c 'jpg\$'")
    [ "$a" = "$b" ] || { echo "COUNT MISMATCH $v: $a here, $b there"; exit 1; }
    python3 -c "
import json; r=json.load(open('$SRC/$v/volume.json')); r['volume_dir']='$DST/pages/$v'; print(json.dumps(r,ensure_ascii=False))" \
      | $N "cat >> $DST/manifest/volumes.jsonl"
    $N -n "touch $DST/arrived/$v"
  fi
  [ -n "${SEND_ONLY:-}" ] && continue
  $N -n "echo $v >> $DST/tasks.txt; n=\$(wc -l < $DST/tasks.txt); cd $DST/scripts && sbatch --array=\$n run_volume.slurm && touch $DST/sent/$v"
done
echo "$(date +%T) done"
