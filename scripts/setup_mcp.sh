#!/usr/bin/env bash
# ─────────────────────────────────────────────
# Zynapse-KG — MCP Config Generator
# Generate/apply MCP configs for Claude Code, Gemini CLI, Codex CLI
# ─────────────────────────────────────────────

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
KG_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SERVER_PATH="$KG_DIR/mcp-knowledge/server.py"

# Colors
BOLD='\033[1m'
DIM='\033[2m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
CYAN='\033[0;36m'
RED='\033[0;31m'
RESET='\033[0m'

# ─── Helpers ───

info()  { echo -e "${GREEN}✓${RESET} $*"; }
warn()  { echo -e "${YELLOW}⚠${RESET} $*"; }
err()   { echo -e "${RED}✗${RESET} $*"; }
header() { echo -e "\n${BOLD}$*${RESET}"; }

confirm() {
  local prompt="$1"
  echo -en "$prompt ${DIM}[y/N]${RESET} "
  read -r answer
  [[ "$answer" =~ ^[Yy]$ ]]
}

# ─── Preflight checks ───

preflight() {
  if [[ ! -f "$SERVER_PATH" ]]; then
    err "MCP server not found at: $SERVER_PATH"
    exit 1
  fi

  if ! command -v python3 &>/dev/null; then
    err "python3 not found in PATH"
    exit 1
  fi

  info "Zynapse-KG path: $KG_DIR"
  info "MCP server:     $SERVER_PATH"
  info "Python:         $(command -v python3)"
}

# ─── Config snippets ───

show_claude_config() {
  header "1. Claude Code  (.mcp.json)"
  echo -e "${DIM}Add to your project's .mcp.json:${RESET}"
  echo ""
  cat <<EOF
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["$SERVER_PATH"]
    }
  }
}
EOF
}

show_gemini_config() {
  header "2. Gemini CLI  (~/.gemini/settings.json)"
  echo -e "${DIM}Add to ~/.gemini/settings.json:${RESET}"
  echo ""
  cat <<EOF
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["$SERVER_PATH"],
      "trust": true
    }
  }
}
EOF
}

show_codex_config() {
  header "3. Codex CLI  (~/.codex/config.toml)"
  echo -e "${DIM}Add to ~/.codex/config.toml:${RESET}"
  echo ""
  cat <<EOF
[mcp_servers.zynapse-kg]
command = "python3"
args = ["$SERVER_PATH"]
EOF
  echo ""
  echo -e "${DIM}Note: Codex CLI has a known issue (#3441) where MCP servers"
  echo -e "from config.toml may not work in all cases.${RESET}"
}

show_all_configs() {
  echo ""
  echo -e "${BOLD}━━━ Zynapse-KG MCP — Config Snippets ━━━${RESET}"
  show_claude_config
  echo ""
  show_gemini_config
  echo ""
  show_codex_config
  echo ""
  echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
  echo ""
  echo -e "Run ${CYAN}./scripts/setup_mcp.sh --apply${RESET} to write configs automatically."
  echo -e "Run ${CYAN}./scripts/setup_mcp.sh --apply ~/myproject${RESET} to target a specific project."
}

# ─── Apply configs ───

apply_claude_config() {
  local target_dir="${1:-.}"
  local config_file="$target_dir/.mcp.json"

  header "Claude Code → $config_file"

  if [[ -f "$config_file" ]]; then
    # Check if python3 is available for JSON merging
    if command -v python3 &>/dev/null; then
      local has_entry
      has_entry=$(_KG_CFG="$config_file" python3 -c "
import json, sys, os
try:
    data = json.load(open(os.environ['_KG_CFG']))
    servers = data.get('mcpServers', {})
    if 'zynapse-kg' in servers:
        print('exists')
    else:
        print('merge')
except:
    print('error')
" 2>/dev/null)

      if [[ "$has_entry" == "error" ]]; then
        warn "Could not parse existing $config_file — skipping (fix JSON manually)"
        return 0
      elif [[ "$has_entry" == "exists" ]]; then
        info "Zynapse-KG already configured in $config_file"
        return 0
      elif [[ "$has_entry" == "merge" ]]; then
        if confirm "  Merge Zynapse-KG into existing $config_file?"; then
          _KG_CFG="$config_file" _KG_SERVER="$SERVER_PATH" python3 -c "
import json, os, tempfile
cfg = os.environ['_KG_CFG']
with open(cfg) as f:
    data = json.load(f)
if 'mcpServers' not in data:
    data['mcpServers'] = {}
data['mcpServers']['zynapse-kg'] = {
    'command': 'python3',
    'args': [os.environ['_KG_SERVER']]
}
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(cfg))
with os.fdopen(fd, 'w') as f:
    json.dump(data, f, indent=2)
    f.write('\n')
os.replace(tmp, cfg)
"
          info "Merged Zynapse-KG into $config_file"
          return 0
        else
          warn "Skipped"
          return 0
        fi
      else
        warn "Unexpected result checking $config_file — skipping"
        return 0
      fi
    fi
  fi

  # Create new file
  if confirm "  Create $config_file?"; then
    mkdir -p "$(dirname "$config_file")"
    cat > "$config_file" <<EOF
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["$SERVER_PATH"]
    }
  }
}
EOF
    info "Created $config_file"
  else
    warn "Skipped"
  fi
}

apply_gemini_config() {
  local config_file="$HOME/.gemini/settings.json"

  header "Gemini CLI → $config_file"

  if [[ -f "$config_file" ]]; then
    local has_entry
    has_entry=$(_KG_CFG="$config_file" python3 -c "
import json, os
try:
    data = json.load(open(os.environ['_KG_CFG']))
    servers = data.get('mcpServers', {})
    if 'zynapse-kg' in servers:
        print('exists')
    else:
        print('merge')
except:
    print('error')
" 2>/dev/null)

    if [[ "$has_entry" == "error" ]]; then
      warn "Could not parse existing $config_file — skipping (fix JSON manually)"
      return 0
    elif [[ "$has_entry" == "exists" ]]; then
      info "Zynapse-KG already configured in $config_file"
      return 0
    elif [[ "$has_entry" == "merge" ]]; then
      if confirm "  Merge Zynapse-KG into existing $config_file?"; then
        _KG_CFG="$config_file" _KG_SERVER="$SERVER_PATH" python3 -c "
import json, os, tempfile
cfg = os.environ['_KG_CFG']
with open(cfg) as f:
    data = json.load(f)
if 'mcpServers' not in data:
    data['mcpServers'] = {}
data['mcpServers']['zynapse-kg'] = {
    'command': 'python3',
    'args': [os.environ['_KG_SERVER']],
    'trust': True
}
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(cfg))
with os.fdopen(fd, 'w') as f:
    json.dump(data, f, indent=2)
    f.write('\n')
os.replace(tmp, cfg)
"
        info "Merged Zynapse-KG into $config_file"
        return 0
      else
        warn "Skipped"
        return 0
      fi
    else
      warn "Unexpected result checking $config_file — skipping"
      return 0
    fi
  fi

  # Create new file
  if confirm "  Create $config_file?"; then
    mkdir -p "$(dirname "$config_file")"
    cat > "$config_file" <<EOF
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["$SERVER_PATH"],
      "trust": true
    }
  }
}
EOF
    info "Created $config_file"
  else
    warn "Skipped"
  fi
}

apply_codex_config() {
  local config_file="$HOME/.codex/config.toml"

  header "Codex CLI → $config_file"

  if [[ -f "$config_file" ]]; then
    if grep -q '\[mcp_servers\.zynapse-kg\]' "$config_file" 2>/dev/null; then
      info "Zynapse-KG already configured in $config_file"
      return 0
    fi

    if confirm "  Append Zynapse-KG to existing $config_file?"; then
      cat >> "$config_file" <<EOF

[mcp_servers.zynapse-kg]
command = "python3"
args = ["$SERVER_PATH"]
EOF
      info "Appended Zynapse-KG to $config_file"
    else
      warn "Skipped"
    fi
  else
    if confirm "  Create $config_file?"; then
      mkdir -p "$(dirname "$config_file")"
      cat > "$config_file" <<EOF
[mcp_servers.zynapse-kg]
command = "python3"
args = ["$SERVER_PATH"]
EOF
      info "Created $config_file"
    else
      warn "Skipped"
    fi
  fi

  echo -e "  ${DIM}Note: Codex CLI has a known issue (#3441) where MCP servers"
  echo -e "  from config.toml may not work in all cases.${RESET}"
}

apply_all() {
  local target_dir="${1:-.}"

  echo ""
  echo -e "${BOLD}━━━ Zynapse-KG MCP — Apply Configs ━━━${RESET}"
  echo ""

  apply_claude_config "$target_dir"
  apply_gemini_config
  apply_codex_config

  echo ""
  echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
  echo ""
  info "Done! Restart your AI tool to pick up the new MCP config."
}

# ─── Usage ───

usage() {
  echo "Zynapse-KG — MCP Config Generator"
  echo ""
  echo "Usage:"
  echo "  ./scripts/setup_mcp.sh                    Show config snippets for all tools"
  echo "  ./scripts/setup_mcp.sh --apply             Write configs (asks for confirmation)"
  echo "  ./scripts/setup_mcp.sh --apply ~/myproject  Write .mcp.json to a specific project"
  echo ""
  echo "Supported tools:"
  echo "  - Claude Code  (.mcp.json)"
  echo "  - Gemini CLI   (~/.gemini/settings.json)"
  echo "  - Codex CLI    (~/.codex/config.toml)"
}

# ─── Main ───

case "${1:-}" in
  --help|-h)
    usage
    ;;
  --apply)
    preflight
    apply_all "${2:-$(pwd)}"
    ;;
  *)
    preflight
    show_all_configs
    ;;
esac
