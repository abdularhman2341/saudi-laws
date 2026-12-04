#!/bin/bash
cd /d/qarina/data/saudi-laws/decisions/uqn/_pages
mkdir -p pages
tac dec-urls.txt | while read -r u; do id=${u##*/}; f="pages/$id.html"; [ -s "$f" ] && continue
  code=$(curl -sS -L -A "Mozilla/5.0" -o "$f" -w "%{http_code}" "$u"); echo "$code $id"
  case $code in 403|429) echo STOP; exit 2;; esac; sleep 4
done
echo END
