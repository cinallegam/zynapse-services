#!/usr/bin/env bash
# ─────────────────────────────────────────────
# Zynapse-KG — MCP Server Launcher
# Start the MCP server for AI tool integration
# ─────────────────────────────────────────────
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
MCP_PORT="${MCP_PORT:-3100}"

# Ensure python3 is available
if ! command -v python3 &>/dev/null; then
  echo "ERROR: python3 is required but not found in PATH" >&2
  exit 1
fi

usage() {
  echo "Zynapse-KG — MCP Server"
  echo ""
  echo "Usage:"
  echo "  ./mcp.sh                Start MCP server (stdio mode, for .mcp.json)"
  echo "  ./mcp.sh --http         Start MCP server (HTTP/SSE mode, port $MCP_PORT)"
  echo "  ./mcp.sh --http 4000    Start MCP server (HTTP/SSE mode, custom port)"
  echo "  ./mcp.sh --stop         Stop running MCP server"
  echo "  ./mcp.sh --status       Check if MCP server is running"
  echo ""
  echo "Environment:"
  echo "  MCP_PORT=3100           Default HTTP port (override with env var)"
  echo ""
  echo "Examples:"
  echo "  # Use in .mcp.json (stdio):"
  echo "  {\"command\": \"$DIR/mcp.sh\"}"
  echo ""
  echo "  # Remote access (HTTP/SSE):"
  echo "  ./mcp.sh --http"
  echo "  # Then connect to: http://localhost:$MCP_PORT/sse"
  echo ""
}

check_graph() {
  if [ ! -f "$DIR/data/graph/kg.db" ] && [ ! -f "$DIR/data/graph/nodes.json" ]; then
    echo -e "\033[33m⚠  No graph data found. Run: ./kg build\033[0m" >&2
  fi
}

start_stdio() {
  check_graph
  exec python3 "$DIR/mcp-knowledge/server.py"
}

start_http() {
  local port="${1:-$MCP_PORT}"
  port="${port:-$MCP_PORT}"

  # Validate port is a number in valid range
  if ! [[ "$port" =~ ^[0-9]+$ ]] || [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
    echo "ERROR: Invalid port: $port (must be 1-65535)" >&2
    exit 1
  fi

  # Kill only existing MCP server instances on same port (not arbitrary processes)
  local existing
  existing=$(pgrep -f "mcp-knowledge/server.py.*--port $port" 2>/dev/null || true)
  if [ -n "$existing" ]; then
    echo "$existing" | xargs kill 2>/dev/null || true
    sleep 0.3
  fi

  check_graph
  echo "🧠 Zynapse-KG MCP Server (HTTP/SSE)"
  echo "   SSE endpoint: http://localhost:$port/sse"
  echo "   Health check: http://localhost:$port/health"
  echo "   Press Ctrl+C to stop"
  echo ""
  python3 "$DIR/mcp-knowledge/server.py" --http --port "$port"
}

stop_mcp() {
  echo "Stopping Zynapse-KG MCP server..."
  pgrep -f "mcp-knowledge/server.py" | xargs kill 2>/dev/null \
    && echo "  ✓ MCP server stopped" \
    || echo "  - No MCP server running"
}

status_mcp() {
  local pids
  pids=$(pgrep -f "mcp-knowledge/server.py" 2>/dev/null || true)
  if [ -n "$pids" ]; then
    echo "🧠 MCP server is running (PID: $pids)"
    # Check if HTTP mode
    local is_http=false
    while read -r pid; do
      if ps -p "$pid" -o args= 2>/dev/null | grep -q -- "--http"; then
        is_http=true
        break
      fi
    done <<< "$pids"
    if $is_http; then
      echo "   Mode: HTTP/SSE"
    else
      echo "   Mode: stdio"
    fi
  else
    echo "- MCP server is not running"
  fi
}

case "${1:-}" in
  --help|-h)    usage ;;
  --http)       start_http "${2:-}" ;;
  --stop)       stop_mcp ;;
  --status)     status_mcp ;;
  *)            start_stdio ;;
esac
