#!/bin/bash
cd /d/qarina/data/saudi-laws/decisions/uqn/_pages
n=0
while read -r u; do n=$((n+1)); f="sm/s$n.xml"; [ -s "$f" ] && continue
  code=$(curl -sS -A "Mozilla/5.0" -o "$f" -w "%{http_code}" "$u"); echo "$n $code $u"
  case $code in 403|429) echo STOP; exit 2;; esac; sleep 4
done < sitemaps.txt
echo END
