#!/usr/bin/env bash
#───────────────────────────────────────────────────────────────
# Fetch a URL and save as text document for KG extraction
# Usage: ./scripts/ingest_url.sh https://go.dev/doc/effective_go
#───────────────────────────────────────────────────────────────
set -euo pipefail

DOC_DIR="$(cd "$(dirname "$0")/.." && pwd)/data/documents"
mkdir -p "$DOC_DIR"

if [ $# -eq 0 ]; then
  echo "Usage: $0 <url> [url2] ..."
  exit 1
fi

for url in "$@"; do
  # Validate URL scheme — only http/https allowed
  case "$url" in
    http://*|https://*) ;;
    *) echo "ERROR: Only http:// and https:// URLs allowed, got: $url" >&2; continue ;;
  esac

  # Generate filename from URL
  fname=$(echo "$url" | sed -E 's|https?://||; s|[^a-zA-Z0-9]|_|g; s|__*|_|g').txt
  outfile="$DOC_DIR/$fname"

  echo "📥 Fetching: $url"

  # Try python (most portable)
  python3 -c "
import urllib.request, html, re, sys
req = urllib.request.Request(sys.argv[1], headers={'User-Agent': 'Mozilla/5.0'})
resp = urllib.request.urlopen(req, timeout=30)
raw = resp.read(5_000_000).decode('utf-8', errors='replace')  # 5MB limit
# Strip HTML tags
text = re.sub(r'<script[^>]*>.*?</script>', '', raw, flags=re.DOTALL|re.IGNORECASE)
text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL|re.IGNORECASE)
text = re.sub(r'<[^>]+>', ' ', text)
text = html.unescape(text)
# Clean whitespace
text = re.sub(r'[ \t]+', ' ', text)
text = re.sub(r'\n{3,}', '\n\n', text)
text = text.strip()
# Prepend source
header = f'SOURCE: {sys.argv[1]}\nTYPE: webpage\n' + '='*60 + '\n\n'
with open(sys.argv[2], 'w') as f:
    f.write(header + text)
print(f'  ✅ Saved: {sys.argv[2]} ({len(text):,} chars)')
" "$url" "$outfile" || { echo "  ⚠ Failed to fetch: $url" >&2; continue; }

done

echo ""
echo "📂 Documents in $DOC_DIR:"
ls -lh "$DOC_DIR"/*.txt 2>/dev/null || echo "  (none)"
echo ""
echo "Next: Ask Claude Code to extract knowledge graph from documents"
