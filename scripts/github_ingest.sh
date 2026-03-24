#!/usr/bin/env bash
#═══════════════════════════════════════════════════════════════
# Clone a GitHub repo and prepare code analysis documents
#
# Usage:
#   ./scripts/github_ingest.sh <repo-url> [branch] [--skeleton]
#
# Examples:
#   ./scripts/github_ingest.sh https://github.com/go-chi/chi
#   ./scripts/github_ingest.sh https://github.com/labstack/echo main
#   ./scripts/github_ingest.sh gofiber/fiber        # shorthand
#   ./scripts/github_ingest.sh gofiber/fiber --skeleton  # signatures only
#
# Output:
#   data/repos/<name>/           Cloned repo
#   data/documents/<name>__overview.txt     Repo overview
#   data/documents/<name>__structure.txt    File tree + analysis
#   data/documents/<name>__code_*.txt       Key source files
#═══════════════════════════════════════════════════════════════
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DOC_DIR="$ROOT/data/documents"
REPO_DIR="$ROOT/data/repos"

RED='\033[0;31m'; GREEN='\033[0;32m'; CYAN='\033[0;36m'
DIM='\033[2m'; BOLD='\033[1m'; NC='\033[0m'

log()  { echo -e "${CYAN}▸${NC} $*" >&2; }
ok()   { echo -e "${GREEN}✓${NC} $*" >&2; }
err()  { echo -e "${RED}✗${NC} $*" >&2; }

# ── Parse arguments ──────────────────────────────────────

SKELETON=false
input=""
branch=""

for arg in "$@"; do
  case "$arg" in
    --skeleton) SKELETON=true ;;
    *)
      if [ -z "$input" ]; then
        input="$arg"
      elif [ -z "$branch" ]; then
        branch="$arg"
      fi
      ;;
  esac
done

if [ -z "$input" ]; then
  err "Usage: github_ingest.sh <repo-url|owner/repo> [branch] [--skeleton]"
  exit 1
fi

$SKELETON && log "Skeleton mode: extracting signatures only"

# Normalize: owner/repo → full URL
if [[ "$input" != http* ]]; then
  input="https://github.com/$input"
fi

# Extract repo name
repo_name=$(echo "$input" | sed 's|.*/||; s|\.git$||')
owner_name=$(echo "$input" | sed 's|https://github.com/||; s|/.*||')
full_name="${owner_name}/${repo_name}"
safe_name="${owner_name}__${repo_name}"

mkdir -p "$DOC_DIR" "$REPO_DIR"

# ── Clone ────────────────────────────────────────────────

clone_dir="$REPO_DIR/$safe_name"

if [ -d "$clone_dir" ]; then
  log "Repo already cloned, pulling latest..."
  cd "$clone_dir"
  git pull --quiet 2>/dev/null || true
  cd "$ROOT"
else
  log "Cloning: $input"
  clone_args=(--depth 1 --single-branch)
  [ -n "$branch" ] && clone_args+=(--branch "$branch")
  git clone "${clone_args[@]}" "$input" "$clone_dir" 2>&1 | tail -1
fi

ok "Cloned: $clone_dir"

# ── 1. Overview Document ─────────────────────────────────

overview_file="$DOC_DIR/${safe_name}__overview.txt"

{
  echo "SOURCE: $input"
  echo "TYPE: github repository overview"
  echo "REPO: $full_name"
  echo "PROCESSED: $(date '+%Y-%m-%d %H:%M:%S')"
  printf '=%.0s' {1..60}
  echo ""
  echo ""

  # README
  for readme in README.md README.rst README.txt README; do
    if [ -f "$clone_dir/$readme" ]; then
      echo "## README"
      echo ""
      cat "$clone_dir/$readme"
      echo ""
      break
    fi
  done

  # License type
  for lic in LICENSE LICENSE.md LICENSE.txt COPYING; do
    if [ -f "$clone_dir/$lic" ]; then
      echo "## LICENSE"
      head -5 "$clone_dir/$lic"
      echo "..."
      echo ""
      break
    fi
  done

  # Changelog highlights
  for cl in CHANGELOG.md CHANGES.md HISTORY.md; do
    if [ -f "$clone_dir/$cl" ]; then
      echo "## CHANGELOG (first 100 lines)"
      head -100 "$clone_dir/$cl"
      echo ""
      break
    fi
  done

} > "$overview_file"

ok "Overview: $(wc -c < "$overview_file" | tr -d ' ') bytes"

# Hash check
if ! python3 "$ROOT/scripts/hash_util.py" check "$overview_file" --source "$input" >/dev/null 2>&1; then
  log "Overview: content unchanged since last ingest"
fi

# ── 2. Structure Document ────────────────────────────────

structure_file="$DOC_DIR/${safe_name}__structure.txt"

{
  echo "SOURCE: $input"
  echo "TYPE: github repository structure"
  echo "REPO: $full_name"
  echo "PROCESSED: $(date '+%Y-%m-%d %H:%M:%S')"
  printf '=%.0s' {1..60}
  echo ""
  echo ""

  # File tree (max 3 levels, ignore common noise)
  echo "## FILE TREE"
  echo ""
  cd "$clone_dir"
  find . -maxdepth 3 \
    -not -path './.git/*' \
    -not -path './node_modules/*' \
    -not -path './vendor/*' \
    -not -path './.next/*' \
    -not -path './dist/*' \
    -not -path './build/*' \
    -not -path './__pycache__/*' \
    -not -path './.venv/*' \
    -not -name '*.lock' \
    -not -name 'package-lock.json' \
    -not -name 'yarn.lock' \
    | sort
  echo ""
  cd "$ROOT"

  # Language detection
  echo "## LANGUAGES"
  echo ""
  cd "$clone_dir"
  find . -type f -not -path './.git/*' -not -path './node_modules/*' -not -path './vendor/*' \
    | sed 's/.*\.//' | sort | uniq -c | sort -rn | head -20
  echo ""
  cd "$ROOT"

  # Dependencies
  echo "## DEPENDENCIES"
  echo ""

  # Go
  if [ -f "$clone_dir/go.mod" ]; then
    echo "### go.mod"
    cat "$clone_dir/go.mod"
    echo ""
  fi

  # Node
  if [ -f "$clone_dir/package.json" ]; then
    echo "### package.json"
    python3 -c "
import json, sys
with open(sys.argv[1]) as f:
    pkg = json.load(f)
for k in ('name','version','description','main','scripts','dependencies','devDependencies','peerDependencies'):
    if k in pkg:
        print(f'{k}: {json.dumps(pkg[k], indent=2)}')
" "$clone_dir/package.json" 2>/dev/null || cat "$clone_dir/package.json"
    echo ""
  fi

  # Python
  for reqfile in requirements.txt pyproject.toml setup.py setup.cfg; do
    if [ -f "$clone_dir/$reqfile" ]; then
      echo "### $reqfile"
      head -80 "$clone_dir/$reqfile"
      echo ""
    fi
  done

  # Rust
  if [ -f "$clone_dir/Cargo.toml" ]; then
    echo "### Cargo.toml"
    cat "$clone_dir/Cargo.toml"
    echo ""
  fi

  # Docker
  if [ -f "$clone_dir/Dockerfile" ]; then
    echo "### Dockerfile"
    cat "$clone_dir/Dockerfile"
    echo ""
  fi
  if [ -f "$clone_dir/docker-compose.yml" ] || [ -f "$clone_dir/docker-compose.yaml" ]; then
    echo "### docker-compose"
    cat "$clone_dir"/docker-compose.y*ml 2>/dev/null
    echo ""
  fi

  # Config files
  for cfg in Makefile justfile taskfile.yml .github/workflows/*.yml .github/workflows/*.yaml; do
    # shellcheck disable=SC2086
    for f in $clone_dir/$cfg; do
      if [ -f "$f" ]; then
        rel=$(echo "$f" | sed "s|$clone_dir/||")
        echo "### $rel"
        head -60 "$f"
        echo "..."
        echo ""
      fi
    done
  done

} > "$structure_file"

ok "Structure: $(wc -c < "$structure_file" | tr -d ' ') bytes"

# Hash check
if ! python3 "$ROOT/scripts/hash_util.py" check "$structure_file" --source "$input" >/dev/null 2>&1; then
  log "Structure: content unchanged since last ingest"
fi

# ── Skeleton extractor ───────────────────────────────────

extract_skeleton() {
  local file="$1"
  local ext="${file##*.}"

  case "$ext" in
    go)
      # Go: package, import, func/type/struct/interface/var/const signatures + doc comments
      python3 -c "
import re, sys

lines = open(sys.argv[1], encoding='utf-8', errors='replace').readlines()
out = []
i = 0
while i < len(lines):
    line = lines[i]
    stripped = line.strip()

    # Always keep: package, import, blank lines between declarations
    if stripped.startswith(('package ', 'import ')):
        out.append(line)
        # Multi-line import block
        if 'import (' in stripped or stripped == 'import (':
            i += 1
            while i < len(lines):
                out.append(lines[i])
                if lines[i].strip() == ')':
                    break
                i += 1
        i += 1
        continue

    # Doc comments (// or /* before declarations)
    if stripped.startswith('//'):
        # Buffer comments, emit only if followed by a declaration
        comment_buf = [line]
        j = i + 1
        while j < len(lines) and lines[j].strip().startswith('//'):
            comment_buf.append(lines[j])
            j += 1
        if j < len(lines) and re.match(r'\s*(func |type |var |const |//go:)', lines[j]):
            out.extend(comment_buf)
        i = j
        continue

    # Declarations: func, type, var, const
    if re.match(r'\s*(func |type |var |const )', stripped):
        out.append(line)
        # Func signature only (skip body)
        if re.match(r'\s*func\b', stripped) and '{' in stripped:
            i += 1
            depth = stripped.count('{') - stripped.count('}')
            while i < len(lines) and depth > 0:
                depth += lines[i].count('{') - lines[i].count('}')
                i += 1
            continue
        # For type struct/interface, include field signatures
        if re.search(r'\b(struct|interface)\b', stripped) and '{' in stripped:
            depth = stripped.count('{') - stripped.count('}')
            i += 1
            while i < len(lines) and depth > 0:
                inner = lines[i].strip()
                depth += inner.count('{') - inner.count('}')
                if depth >= 1 and inner and not inner.startswith('//'):
                    out.append(lines[i])
                elif inner == '}' or depth <= 0:
                    out.append(lines[i])
                i += 1
            i += 1
            continue
        i += 1
        continue

    i += 1

sys.stdout.write(''.join(out))
" "$file"
      ;;

    py)
      # Python: import, from, class, def/async def + decorators + docstrings
      python3 -c "
import re, sys

lines = open(sys.argv[1], encoding='utf-8', errors='replace').readlines()
out = []
i = 0
while i < len(lines):
    line = lines[i]
    stripped = line.strip()

    # Imports
    if re.match(r'^(import |from \S+ import )', stripped):
        out.append(line)
        i += 1
        continue

    # Decorators
    if stripped.startswith('@'):
        dec_buf = [line]
        i += 1
        while i < len(lines) and lines[i].strip().startswith('@'):
            dec_buf.append(lines[i])
            i += 1
        if i < len(lines) and re.match(r'\s*(class |def |async def )', lines[i].strip()):
            out.extend(dec_buf)
        continue

    # Class / def / async def
    if re.match(r'\s*(class |def |async def )', stripped):
        out.append(line)
        # Multi-line signature
        if stripped.endswith('\\\\') or '(' in stripped and ')' not in stripped:
            i += 1
            while i < len(lines):
                out.append(lines[i])
                if ')' in lines[i]:
                    break
                i += 1
        # Capture docstring if next non-blank line is one
        i += 1
        while i < len(lines) and lines[i].strip() == '':
            i += 1
        if i < len(lines):
            ds = lines[i].strip()
            if ds.startswith(('\"\"\"', \"'''\")):
                out.append(lines[i])
                if ds.count('\"\"\"') >= 2 or ds.count(\"'''\") >= 2:
                    i += 1
                else:
                    i += 1
                    quote = '\"\"\"' if '\"\"\"' in ds else \"'''\"
                    while i < len(lines):
                        out.append(lines[i])
                        if quote in lines[i]:
                            break
                        i += 1
                    i += 1
        continue

    i += 1

sys.stdout.write(''.join(out))
" "$file"
      ;;

    ts|tsx|js|jsx|mjs|mts)
      # TypeScript/JavaScript: import, export, class, function, interface, type, const, enum
      python3 -c "
import re, sys

lines = open(sys.argv[1], encoding='utf-8', errors='replace').readlines()
out = []
i = 0
while i < len(lines):
    line = lines[i]
    stripped = line.strip()

    # Imports and exports (single or multi-line)
    if re.match(r'^(import |export (default )?(function|class|interface|type|enum|const|async ))', stripped) or stripped.startswith('import '):
        out.append(line)
        # Multi-line import
        if '{' in stripped and '}' not in stripped:
            i += 1
            while i < len(lines):
                out.append(lines[i])
                if '}' in lines[i]:
                    break
                i += 1
        i += 1
        continue

    # Re-exports
    if stripped.startswith('export {') or stripped.startswith('export *'):
        out.append(line)
        i += 1
        continue

    # JSDoc comments before declarations
    if stripped.startswith('/**'):
        comment_buf = [line]
        i += 1
        while i < len(lines) and '*/' not in lines[i-1]:
            comment_buf.append(lines[i])
            i += 1
        if i < len(lines) and re.match(r'\s*(export |function |class |interface |type |const |enum |async |abstract )', lines[i].strip()):
            out.extend(comment_buf)
        continue

    # Declarations
    if re.match(r'\s*(export )?(default )?(function\*? |class |interface |type |const |let |enum |abstract |async function)', stripped):
        out.append(line)
        # For interface/type/enum, keep the body (field definitions)
        if re.search(r'\b(interface|type|enum)\b', stripped) and '{' in stripped:
            depth = stripped.count('{') - stripped.count('}')
            i += 1
            while i < len(lines) and depth > 0:
                depth += lines[i].count('{') - lines[i].count('}')
                out.append(lines[i])
                i += 1
            i += 1
            continue
        # For function/class, skip body
        if '{' in stripped:
            depth = stripped.count('{') - stripped.count('}')
            i += 1
            while i < len(lines) and depth > 0:
                depth += lines[i].count('{') - lines[i].count('}')
                i += 1
            continue
        i += 1
        continue

    i += 1

sys.stdout.write(''.join(out))
" "$file"
      ;;

    rs)
      # Rust: use, mod, fn, struct, enum, trait, impl, type, pub
      python3 -c "
import re, sys

lines = open(sys.argv[1], encoding='utf-8', errors='replace').readlines()
out = []
i = 0
while i < len(lines):
    line = lines[i]
    stripped = line.strip()

    # use, mod, extern crate
    if re.match(r'\s*(pub(\(.*?\))?\s+)?(use |mod |extern crate )', stripped):
        out.append(line)
        # Multi-line use
        if '{' in stripped and '}' not in stripped:
            i += 1
            while i < len(lines):
                out.append(lines[i])
                if '}' in lines[i]:
                    break
                i += 1
        i += 1
        continue

    # Doc comments
    if stripped.startswith('///') or stripped.startswith('//!'):
        comment_buf = [line]
        i += 1
        while i < len(lines) and (lines[i].strip().startswith('///') or lines[i].strip().startswith('//!')):
            comment_buf.append(lines[i])
            i += 1
        if i < len(lines) and re.match(r'\s*(pub|fn |struct |enum |trait |impl |type |const |static |async |unsafe |#\[)', lines[i].strip()):
            out.extend(comment_buf)
        continue

    # Attributes
    if stripped.startswith('#[') or stripped.startswith('#!['):
        attr_buf = [line]
        i += 1
        while i < len(lines) and (lines[i].strip().startswith('#[') or lines[i].strip().startswith('#![')):
            attr_buf.append(lines[i])
            i += 1
        if i < len(lines) and re.match(r'\s*(pub|fn |struct |enum |trait |impl |type |const |static |async |unsafe )', lines[i].strip()):
            out.extend(attr_buf)
        continue

    # Declarations
    if re.match(r'\s*(pub(\(.*?\))?\s+)?(async\s+)?(fn |struct |enum |trait |impl |type |const |static )', stripped):
        out.append(line)
        # struct/enum/trait/impl — keep signatures
        if re.search(r'\b(struct|enum|trait|impl)\b', stripped) and '{' in stripped:
            depth = stripped.count('{') - stripped.count('}')
            i += 1
            while i < len(lines) and depth > 0:
                inner = lines[i].strip()
                depth += inner.count('{') - inner.count('}')
                # Keep field/method signatures, skip fn bodies
                if re.match(r'\s*(pub(\(.*?\))?\s+)?(async\s+)?fn ', inner):
                    out.append(lines[i])
                    if '{' in inner:
                        fn_depth = inner.count('{') - inner.count('}')
                        i += 1
                        while i < len(lines) and fn_depth > 0:
                            fn_depth += lines[i].count('{') - lines[i].count('}')
                            depth += lines[i].count('{') - lines[i].count('}')
                            i += 1
                        continue
                elif depth >= 1 and inner and not inner.startswith('//'):
                    out.append(lines[i])
                elif inner == '}' or depth <= 0:
                    out.append(lines[i])
                i += 1
            i += 1
            continue
        # fn — signature only, skip body
        if re.search(r'\bfn\b', stripped) and '{' in stripped:
            depth = stripped.count('{') - stripped.count('}')
            i += 1
            while i < len(lines) and depth > 0:
                depth += lines[i].count('{') - lines[i].count('}')
                i += 1
            continue
        i += 1
        continue

    i += 1

sys.stdout.write(''.join(out))
" "$file"
      ;;

    java|cs)
      # Java/C#: package, import, using, class, interface, method signatures
      python3 -c "
import re, sys

lines = open(sys.argv[1], encoding='utf-8', errors='replace').readlines()
out = []
i = 0
while i < len(lines):
    line = lines[i]
    stripped = line.strip()

    # Package/import/using/namespace
    if re.match(r'^(package |import |using |namespace )', stripped):
        out.append(line)
        i += 1
        continue

    # Javadoc/XML doc comments
    if stripped.startswith('/**') or stripped.startswith('///'):
        comment_buf = [line]
        i += 1
        while i < len(lines):
            comment_buf.append(lines[i])
            if '*/' in lines[i] or not lines[i].strip().startswith('///'):
                break
            i += 1
        i += 1
        if i < len(lines) and re.match(r'\s*(@|public |private |protected |static |abstract |class |interface |enum |record |sealed |internal )', lines[i].strip()):
            out.extend(comment_buf)
        continue

    # Annotations/attributes
    if stripped.startswith('@') or stripped.startswith('['):
        out.append(line)
        i += 1
        continue

    # Class/interface/enum declarations and method signatures
    if re.match(r'\s*(public |private |protected |static |abstract |final |sealed |internal |override |virtual )*(class |interface |enum |record |struct )', stripped):
        out.append(line)
        if '{' in stripped:
            depth = stripped.count('{') - stripped.count('}')
            i += 1
            # Keep field and method declarations inside class
            while i < len(lines) and depth > 0:
                inner = lines[i].strip()
                depth += inner.count('{') - inner.count('}')
                # Method/field signatures at depth 1
                if depth == 1 and inner and not inner.startswith('//') and not inner.startswith('/*'):
                    out.append(lines[i])
                    # Skip method body
                    if '{' in inner:
                        m_depth = inner.count('{') - inner.count('}')
                        i += 1
                        while i < len(lines) and m_depth > 0:
                            m_depth += lines[i].count('{') - lines[i].count('}')
                            depth += lines[i].count('{') - lines[i].count('}')
                            i += 1
                        continue
                elif inner == '}' and depth == 0:
                    out.append(lines[i])
                i += 1
            i += 1
            continue
        i += 1
        continue

    i += 1

sys.stdout.write(''.join(out))
" "$file"
      ;;

    *)
      # Fallback: full content
      cat "$file"
      ;;
  esac
}

# ── 3. Key Source Files ──────────────────────────────────

log "Scanning key source files..."

cd "$clone_dir"

# Find important source files (entry points, main packages, core modules)
# Prioritize by: main/entry files, core packages, interfaces/types
important_patterns=(
  "main.go" "cmd/*/main.go"
  "app.go" "server.go" "router.go" "handler.go"
  "index.ts" "index.js" "app.ts" "app.js" "server.ts" "server.js"
  "main.py" "app.py" "__init__.py"
  "lib.rs" "main.rs"
  "*.go" "*.ts" "*.py" "*.rs" "*.java" "*.cs"
)

# Collect files, prioritized
collected=()
total_size=0
max_total=500000  # 500KB total budget for code files

# Phase 1: High-priority entry points
for pattern in "main.go" "cmd/*/main.go" "app.go" "server.go" "router.go" \
               "index.ts" "index.js" "app.ts" "server.ts" \
               "main.py" "app.py" "main.rs" "lib.rs"; do
  while IFS= read -r f; do
    [ -z "$f" ] && continue
    size=$(wc -c < "$f" 2>/dev/null | tr -d ' ')
    [ -z "$size" ] && continue
    if (( total_size + size < max_total )); then
      collected+=("$f")
      total_size=$((total_size + size))
    fi
  done < <(find . -name "$(basename "$pattern")" -path "*${pattern%/*}*" -type f \
    -not -path './.git/*' -not -path './node_modules/*' -not -path './vendor/*' \
    -not -path './dist/*' -not -path './__pycache__/*' 2>/dev/null | head -5)
done

# Phase 2: Core source files (interfaces, types, handlers)
while IFS= read -r f; do
  [ -z "$f" ] && continue

  # Skip already collected
  skip=false
  for c in "${collected[@]+"${collected[@]}"}"; do
    [ "$f" = "$c" ] && skip=true && break
  done
  $skip && continue

  size=$(wc -c < "$f" 2>/dev/null | tr -d ' ')
  [ -z "$size" ] && continue
  if (( size > 200 && size < 50000 && total_size + size < max_total )); then
    collected+=("$f")
    total_size=$((total_size + size))
  fi
done < <(find . -type f \( -name "*.go" -o -name "*.ts" -o -name "*.py" -o -name "*.rs" \
  -o -name "*.java" -o -name "*.cs" \) \
  -not -path './.git/*' -not -path './node_modules/*' -not -path './vendor/*' \
  -not -path './dist/*' -not -path './__pycache__/*' -not -path './*test*' \
  -not -name '*_test.go' -not -name '*.test.*' -not -name '*.spec.*' \
  2>/dev/null | sort | head -50)

cd "$ROOT"

# Write code documents
file_count=0
batch=""
batch_size=0
batch_num=1

for f in "${collected[@]+"${collected[@]}"}"; do
  if $SKELETON; then
    content=$(extract_skeleton "$clone_dir/$f" 2>/dev/null || echo "")
  else
    content=$(cat "$clone_dir/$f" 2>/dev/null || echo "")
  fi
  fsize=${#content}

  # Start new batch if current would exceed ~80KB
  if (( batch_size + fsize > 80000 && batch_size > 0 )); then
    code_file="$DOC_DIR/${safe_name}__code_${batch_num}.txt"
    type_label="github repository source code"
    $SKELETON && type_label="github repository source code skeleton"
    {
      echo "SOURCE: $input"
      echo "TYPE: $type_label (batch $batch_num)"
      echo "REPO: $full_name"
      echo "PROCESSED: $(date '+%Y-%m-%d %H:%M:%S')"
      printf '=%.0s' {1..60}
      echo ""
      echo "$batch"
    } > "$code_file"
    ok "Code batch $batch_num: $(wc -c < "$code_file" | tr -d ' ') bytes ($file_count files)"
    # Hash check
    if ! python3 "$ROOT/scripts/hash_util.py" check "$code_file" --source "$input" >/dev/null 2>&1; then
      log "Code batch $batch_num: content unchanged since last ingest"
    fi
    batch=""
    batch_size=0
    batch_num=$((batch_num + 1))
    file_count=0
  fi

  batch+="
================================================================
FILE: $f
================================================================

$content
"
  batch_size=$((batch_size + fsize))
  file_count=$((file_count + 1))
done

# Write remaining batch
if [ -n "$batch" ]; then
  code_file="$DOC_DIR/${safe_name}__code_${batch_num}.txt"
  type_label="github repository source code"
  $SKELETON && type_label="github repository source code skeleton"
  {
    echo "SOURCE: $input"
    echo "TYPE: $type_label (batch $batch_num)"
    echo "REPO: $full_name"
    echo "PROCESSED: $(date '+%Y-%m-%d %H:%M:%S')"
    printf '=%.0s' {1..60}
    echo ""
    echo "$batch"
  } > "$code_file"
  ok "Code batch $batch_num: $(wc -c < "$code_file" | tr -d ' ') bytes ($file_count files)"
  # Hash check
  if ! python3 "$ROOT/scripts/hash_util.py" check "$code_file" --source "$input" >/dev/null 2>&1; then
    log "Code batch $batch_num: content unchanged since last ingest"
  fi
fi

# ── Summary ──────────────────────────────────────────────

echo ""
log "Documents created for $full_name:"
ls -lh "$DOC_DIR/${safe_name}"__*.txt 2>/dev/null | awk '{print "  " $NF " (" $5 ")"}'
echo ""
ok "Ready! Run /extract to build knowledge graph"
