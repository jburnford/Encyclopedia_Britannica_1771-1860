#!/bin/bash
# Run ON SPARK (detached). Until all 54 volumes are on Nibi: convert newly downloaded
# scans to page images and transfer them. Jobs are held unless RELEASE exists.
cd /mnt/data/jic823/britannica_later_editions
while :; do
  pgrep -f "_download/prepare_pages.py" >/dev/null || python3 -I _download/prepare_pages.py . pages >> _download/prepare.log 2>&1
  if [ -e _download/RELEASE ]; then bash nibi_scripts/to_nibi.sh all; else SEND_ONLY=1 bash nibi_scripts/to_nibi.sh all; fi
  n=$(ssh -n -o BatchMode=yes nibi "ls /project/def-jic823/britannica_later/arrived | wc -l; ls /project/def-jic823/britannica_later/sent | wc -l" | tr '\n' ' ')
  echo "$(date +%T) on Nibi / submitted: $n"
  [ "$n" = "54 54 " ] && { echo "ALL SUBMITTED"; exit 0; }
  sleep 120
done
