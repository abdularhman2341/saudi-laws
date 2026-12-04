#!/bin/bash
cd /d/qarina/data/saudi-laws/decisions/mc/_pages
mkdir -p pages
while IFS=$'\t' read -r id t; do f="pages/$id.html"; [ -s "$f" ] && continue
  code=$(curl -sS -L -A "Mozilla/5.0" -o "$f" -w "%{http_code}" "https://mc.gov.sa/ar/Regulations/pages/details.aspx?lawId=$id"); echo "$code $id $(grep -c RDV2_CONFIG "$f")"
  case $code in 403|429) echo STOP; exit 2;; esac; sleep 4
done < list.tsv
echo END
