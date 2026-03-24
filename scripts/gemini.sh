#!/usr/bin/env bash
#═══════════════════════════════════════════════════════════════
# Gemini CLI wrapper for Zynapse-KG orchestration
#
# Usage:
#   ./scripts/gemini.sh video   <url>   [--pre-extract]   Watch & summarize video
#   ./scripts/gemini.sh pdf     <file>  [--pre-extract]   Analyze PDF document
#   ./scripts/gemini.sh image   <file>  [--pre-extract]   Describe image
#   ./scripts/gemini.sh ask     <prompt>                   General prompt
#   ./scripts/gemini.sh check                              Verify installation
#
# Options:
#   --pre-extract   After creating .txt, also have Gemini extract KG as .json
#                   (saves Claude tokens — 0 Claude tokens needed)
#
# Requires:
#   npm install -g @google/gemini-cli
#   gemini  (run once for Google Account auth)
#═══════════════════════════════════════════════════════════════
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DOC_DIR="$ROOT/data/documents"
EXT_DIR="$ROOT/data/extractions"
GEMINI="${GEMINI_CMD:-gemini}"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'
DIM='\033[2m'; BOLD='\033[1m'; NC='\033[0m'

log()  { echo -e "${CYAN}▸${NC} $*" >&2; }
ok()   { echo -e "${GREEN}✓${NC} $*" >&2; }
warn() { echo -e "${YELLOW}⚠${NC} $*" >&2; }
err()  { echo -e "${RED}✗${NC} $*" >&2; }

# Cleanup temp files on exit/signal
_cleanup_tmps=()
cleanup() { for f in ${_cleanup_tmps[@]+"${_cleanup_tmps[@]}"}; do rm -f "$f"; done; }
trap cleanup EXIT INT TERM

check_gemini() {
  if ! command -v "$GEMINI" &>/dev/null; then
    err "Gemini CLI not found"
    echo "  Install: npm install -g @google/gemini-cli" >&2
    echo "  Auth:    gemini  (run once to login)" >&2
    exit 1
  fi
  local ver
  ver=$("$GEMINI" --version 2>/dev/null || echo "unknown")
  ok "Gemini CLI: $ver"
}

# ── HASH CHECK ────────────────────────────────────────────

hash_check() {
  local file="$1"
  local source="${2:-}"
  if python3 "$ROOT/scripts/hash_util.py" check "$file" --source "$source" >/dev/null 2>&1; then
    return 0  # new or changed
  else
    return 1  # unchanged
  fi
}

# ── PRE-EXTRACT KG ────────────────────────────────────────

pre_extract_kg() {
  local txt_file="$1"
  local source_info="${2:-}"

  mkdir -p "$EXT_DIR"

  # Guard against excessively large files that would overflow shell argument limits
  local file_size
  file_size=$(wc -c < "$txt_file" 2>/dev/null | tr -d ' ')
  if [ "${file_size:-0}" -gt 200000 ]; then
    echo "  ⚠ File too large for pre-extraction (${file_size} bytes). Use /extract instead." >&2
    return
  fi

  local basename
  basename=$(basename "$txt_file")
  local json_file="$EXT_DIR/${basename}.json"

  log "Pre-extracting KG via Gemini CLI..."
  local start=$SECONDS

  # Build prompt in a temp file for readability + safe document append
  local prompt_file
  prompt_file=$(mktemp)
  _cleanup_tmps+=("$prompt_file")
  local src_name
  src_name=$(basename "$txt_file")
  local extract_ts
  extract_ts=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
  # Heredoc with expansion for controlled metadata, then raw document via cat
  {
    cat <<PROMPT_HEADER
You are a knowledge graph extraction engine. Read the following document and extract entities and relationships.

OUTPUT FORMAT: Return ONLY valid JSON, no markdown fences, no explanation. The JSON must match this exact schema:

{
  "source": "${src_name}",
  "extracted_at": "${extract_ts}",
  "entities": [
    {"name": "Entity Name", "type": "Concept", "description": "Clear description (1-2 sentences)"}
  ],
  "relationships": [
    {"source": "Entity A", "target": "Entity B", "relation": "uses", "description": "How they relate"}
  ]
}

ENTITY TYPES: Concept, Method, Technology, Pattern, Function, Type, Package, Person, Organization, Protocol, Standard

RELATIONSHIP TYPES: uses, implements, depends_on, extends, contains, related_to, defines, returns, creates, prevents, enables, part_of

RULES:
- Extract 10-30 specific, meaningful entities (not generic words like "code" or "system")
- Each entity needs a clear type and useful description
- Relationships are directional: source → relation → target
- Both source and target must exist in entities
- Consistent naming: always "Goroutine" not sometimes "goroutine"
- Be thorough — extract all important concepts and their connections

DOCUMENT:
PROMPT_HEADER
    cat "$txt_file"
  } > "$prompt_file"

  "$GEMINI" -p "$(cat "$prompt_file")" > "$json_file.tmp" 2>/dev/null || true

  if [ ! -s "$json_file.tmp" ]; then
    err "Gemini CLI returned no output for pre-extraction"
    return 1
  fi

  local elapsed=$(( SECONDS - start ))

  # Clean up: strip markdown fences if present, validate JSON
  # || true prevents set -e from killing the script on validation failure
  python3 -c "
import json, sys, re

raw = open(sys.argv[1], encoding='utf-8', errors='replace').read().strip()

# Strip markdown fences
raw = re.sub(r'^\`\`\`(?:json)?\s*\n?', '', raw)
raw = re.sub(r'\n?\`\`\`\s*$', '', raw)
raw = raw.strip()

try:
    data = json.loads(raw)
    # Validate required fields
    assert 'entities' in data and isinstance(data['entities'], list)
    assert 'relationships' in data and isinstance(data['relationships'], list)
    # Ensure source and extracted_at
    data.setdefault('source', sys.argv[2])
    data.setdefault('extracted_at', sys.argv[3])
    with open(sys.argv[4], 'w') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write('\n')
except Exception as e:
    # Save raw for debugging
    with open(sys.argv[4] + '.raw', 'w') as f:
        f.write(raw)
    sys.exit(1)
" "$json_file.tmp" "$basename" "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$json_file" || true

  rm -f "$json_file.tmp"

  # Check success by verifying the output file exists and is valid JSON
  if [ -f "$json_file" ]; then
    local info
    info=$(python3 -c "
import json, sys
d = json.loads(open(sys.argv[1], encoding='utf-8').read())
print(f\"{len(d['entities'])} entities, {len(d['relationships'])} relationships\")
" "$json_file" 2>/dev/null || echo "unknown")
    ok "Pre-extracted: $json_file ($info, ${elapsed}s)"
  else
    err "Pre-extraction failed — raw output saved as ${json_file}.raw"
    warn "You can still use /extract (Claude) to extract from the .txt"
  fi
}

# ── VIDEO ──────────────────────────────────────────────────

cmd_video() {
  local url=""
  local pre_extract=false

  for arg in "$@"; do
    case "$arg" in
      --pre-extract) pre_extract=true ;;
      *) [ -z "$url" ] && url="$arg" ;;
    esac
  done

  if [ -z "$url" ]; then
    err "Usage: gemini.sh video <url> [--pre-extract]"
    exit 1
  fi

  # Validate URL scheme
  case "$url" in
    http://*|https://*) ;;
    *) err "Only http:// and https:// URLs allowed, got: $url"; exit 1 ;;
  esac

  local fname
  fname=$(echo "$url" | sed -E 's|https?://||; s|[^a-zA-Z0-9]|_|g; s|__*|_|g').txt
  local output="$DOC_DIR/$fname"
  mkdir -p "$DOC_DIR"

  log "Video: $url"
  log "Sending to Gemini CLI..."
  _cleanup_tmps+=("$output.tmp")

  local start=$SECONDS

  "$GEMINI" -p "Watch this video carefully and provide a comprehensive, detailed summary for knowledge graph extraction.

Structure your response as:

## TITLE
The title/topic of the video

## SPEAKERS
List all speakers, their roles/titles, and organizations (if identifiable)

## KEY CONCEPTS
List every important concept, technology, methodology, framework, tool, or idea discussed.
For each, provide a 1-2 sentence explanation.

## KEY RELATIONSHIPS
List relationships between concepts:
- \"X uses Y\"
- \"A depends on B\"
- \"C is a type of D\"

## DETAILED NOTES
Chronological detailed notes: arguments, technical details, examples, data points, recommendations.

## REFERENCES
Tools, papers, books, websites mentioned.

Be thorough. More is better.

Video URL: $url" > "$output.tmp" 2>/dev/null || true

  if [ ! -s "$output.tmp" ]; then
    err "Gemini CLI failed or returned no output for video"
    rm -f "$output.tmp"
    exit 1
  fi

  local elapsed=$(( SECONDS - start ))

  # Add header
  {
    echo "SOURCE: $url"
    echo "TYPE: video (summarized by Gemini CLI)"
    echo "PROCESSED: $(date '+%Y-%m-%d %H:%M:%S')"
    printf '=%.0s' {1..60}
    echo ""
    echo ""
    cat "$output.tmp"
  } > "$output"
  rm -f "$output.tmp"

  local chars
  chars=$(wc -c < "$output" | tr -d ' ')
  ok "Saved: $output ($chars bytes, ${elapsed}s)"

  # Hash check
  if ! hash_check "$output" "$url"; then
    warn "Content unchanged since last ingest"
  fi

  # Pre-extract if requested
  if $pre_extract; then
    pre_extract_kg "$output" "$url" || warn "Pre-extraction failed (document saved successfully)"
  fi
}

# ── PDF ────────────────────────────────────────────────────

cmd_pdf() {
  local file=""
  local pre_extract=false

  for arg in "$@"; do
    case "$arg" in
      --pre-extract) pre_extract=true ;;
      *) [ -z "$file" ] && file="$arg" ;;
    esac
  done

  if [ -z "$file" ]; then
    err "Usage: gemini.sh pdf <file> [--pre-extract]"
    exit 1
  fi

  if [ ! -f "$file" ]; then
    err "File not found: $file"
    exit 1
  fi

  local fname
  fname=$(basename "$file" | sed 's|[^a-zA-Z0-9.]|_|g').txt
  local output="$DOC_DIR/$fname"
  mkdir -p "$DOC_DIR"

  log "PDF: $file"
  log "Sending to Gemini CLI..."
  _cleanup_tmps+=("$output.tmp")

  "$GEMINI" -p "Read and analyze this PDF document. Extract all text content, key concepts, and relationships. Provide a comprehensive summary suitable for knowledge graph extraction.

Structure as: TITLE, KEY CONCEPTS (with descriptions), KEY RELATIONSHIPS, and DETAILED NOTES.

File: $file" > "$output.tmp" 2>/dev/null || true

  if [ ! -s "$output.tmp" ]; then
    err "Gemini CLI failed or returned no output for PDF"
    rm -f "$output.tmp"
    exit 1
  fi

  {
    echo "SOURCE: local file — $(basename "$file")"
    echo "TYPE: pdf (analyzed by Gemini CLI)"
    echo "PROCESSED: $(date '+%Y-%m-%d %H:%M:%S')"
    printf '=%.0s' {1..60}
    echo ""
    echo ""
    cat "$output.tmp"
  } > "$output"
  rm -f "$output.tmp"

  ok "Saved: $output"

  # Hash check
  if ! hash_check "$output" "$file"; then
    warn "Content unchanged since last ingest"
  fi

  # Pre-extract if requested
  if $pre_extract; then
    pre_extract_kg "$output" "$file" || warn "Pre-extraction failed (document saved successfully)"
  fi
}

# ── IMAGE ──────────────────────────────────────────────────

cmd_image() {
  local file=""
  local pre_extract=false

  for arg in "$@"; do
    case "$arg" in
      --pre-extract) pre_extract=true ;;
      *) [ -z "$file" ] && file="$arg" ;;
    esac
  done

  if [ -z "$file" ]; then
    err "Usage: gemini.sh image <file> [--pre-extract]"
    exit 1
  fi

  if [ ! -f "$file" ]; then
    err "File not found: $file"
    exit 1
  fi

  local fname
  fname=$(basename "$file" | sed 's|[^a-zA-Z0-9.]|_|g').txt
  local output="$DOC_DIR/$fname"
  mkdir -p "$DOC_DIR"

  log "Image: $file"
  _cleanup_tmps+=("$output.tmp")

  "$GEMINI" -p "Analyze this image in detail. Describe everything visible: text, diagrams, architecture, code, charts, people, objects. Extract all information suitable for knowledge graph extraction.

File: $file" > "$output.tmp" 2>/dev/null || true

  if [ ! -s "$output.tmp" ]; then
    err "Gemini CLI failed or returned no output for image"
    rm -f "$output.tmp"
    exit 1
  fi

  {
    echo "SOURCE: local file — $(basename "$file")"
    echo "TYPE: image (analyzed by Gemini CLI)"
    echo "PROCESSED: $(date '+%Y-%m-%d %H:%M:%S')"
    printf '=%.0s' {1..60}
    echo ""
    echo ""
    cat "$output.tmp"
  } > "$output"
  rm -f "$output.tmp"

  ok "Saved: $output"

  # Hash check
  if ! hash_check "$output" "$file"; then
    warn "Content unchanged since last ingest"
  fi

  # Pre-extract if requested
  if $pre_extract; then
    pre_extract_kg "$output" "$file" || warn "Pre-extraction failed (document saved successfully)"
  fi
}

# ── ASK (general prompt) ──────────────────────────────────

cmd_ask() {
  local prompt="$*"
  if [ -z "$prompt" ]; then
    err "Usage: gemini.sh ask <prompt>"
    exit 1
  fi

  "$GEMINI" -p "$prompt"
}

# ── ROUTER ─────────────────────────────────────────────────

case "${1:-help}" in
  video)  shift; check_gemini; cmd_video "$@" ;;
  pdf)    shift; check_gemini; cmd_pdf "$@" ;;
  image)  shift; check_gemini; cmd_image "$@" ;;
  ask)    shift; check_gemini; cmd_ask "$@" ;;
  check)  check_gemini ;;
  *)
    cat << 'EOF'
Gemini CLI Wrapper for Zynapse-KG

  ./scripts/gemini.sh video  <url>   [--pre-extract]   Watch & summarize video
  ./scripts/gemini.sh pdf    <file>  [--pre-extract]   Analyze PDF
  ./scripts/gemini.sh image  <file>  [--pre-extract]   Describe image
  ./scripts/gemini.sh ask    <prompt>                   General prompt
  ./scripts/gemini.sh check                             Verify installation

Options:
  --pre-extract   Also extract KG as JSON (0 Claude tokens)

Requires: npm install -g @google/gemini-cli
EOF
    ;;
esac
