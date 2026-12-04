cd /d/qarina/data/saudi-laws/qadha
while IFS=$'\t' read id slug; do
  url=$(grep -o 'https://qadha.org.sa/files/[^"]*\.pdf' _pages/book-$id.html | head -1)
  enc=$(python -c "import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=':/'))" "$url")
  curl -sSL -A "Mozilla/5.0" -o "$slug.pdf" -w "$id %{http_code} %{size_download} %{content_type}\n" "$enc"
  printf '%s\t%s\t%s\n' "$id" "$slug" "$url" >> _pages/downloaded.tsv
  sleep 4
done < _pages/editions.tsv
echo END
