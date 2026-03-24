#!/usr/bin/env bash
# ─────────────────────────────────────────────
# Zynapse-KG — Manual Start Script
# Start the web UI and/or MCP server without AI
# ─────────────────────────────────────────────

DIR="$(cd "$(dirname "$0")" && pwd)"
WEB_PORT="${1:-8765}"
MCP_LOG="$DIR/mcp-knowledge.log"

# Hint: run ./setup if not yet configured
if [[ ! -f "$DIR/data/.zynapse-kg-setup.json" ]] && [[ "${1:-}" != "--setup" ]]; then
  echo -e "\033[2mTip: run ./setup for first-time configuration\033[0m"
  echo ""
fi

usage() {
  echo "Zynapse-KG — Manual Start"
  echo ""
  echo "Usage:"
  echo "  ./serve.sh              Start web UI on port 8765"
  echo "  ./serve.sh 9000         Start web UI on port 9000"
  echo "  ./serve.sh --mcp        Start MCP server only (stdio)"
  echo "  ./serve.sh --all        Start both web UI + MCP server"
  echo "  ./serve.sh --stop       Stop all running Zynapse-KG processes"
  echo "  ./serve.sh --setup      Generate MCP configs for Claude/Gemini/Codex"
  echo ""
}

start_web() {
  local port="$1"
  # Kill any existing server on this port
  lsof -ti :"$port" 2>/dev/null | xargs kill 2>/dev/null
  sleep 0.3

  echo "🌐 Starting Zynapse-KG Web UI..."
  echo "   URL:  http://localhost:$port"
  echo "   Data: $DIR/data/graph/"
  echo "   Press Ctrl+C to stop"
  echo ""
  python3 "$DIR/scripts/serve.py" --port "$port"
}

start_mcp() {
  echo "🧠 Starting Zynapse-KG MCP Server..."
  echo "   Graph: $DIR/data/graph/"
  echo "   Mode:  stdio (for Claude Code / other MCP clients)"
  echo ""
  python3 "$DIR/mcp-knowledge/server.py"
}

start_all() {
  local port="$1"
  # Kill any existing server on this port
  lsof -ti :"$port" 2>/dev/null | xargs kill 2>/dev/null
  sleep 0.3

  echo "🚀 Starting Zynapse-KG (Web + MCP)..."
  echo ""

  # Start web server in background
  python3 "$DIR/scripts/serve.py" --port "$port" &
  WEB_PID=$!
  echo "🌐 Web UI:     http://localhost:$port  (PID: $WEB_PID)"

  # Start MCP server in background
  python3 "$DIR/mcp-knowledge/server.py" > "$MCP_LOG" 2>&1 &
  MCP_PID=$!
  echo "🧠 MCP Server: stdio → $MCP_LOG  (PID: $MCP_PID)"

  echo ""
  echo "Press Ctrl+C to stop both..."
  echo ""

  trap "kill $WEB_PID $MCP_PID 2>/dev/null; echo ''; echo '👋 Stopped'; exit 0" INT TERM
  wait
}

stop_all() {
  echo "Stopping Zynapse-KG processes..."
  # Stop web server
  pgrep -f "scripts/serve.py" | xargs kill 2>/dev/null && echo "  ✓ Web server stopped" || echo "  - No web server running"
  # Stop MCP server
  pgrep -f "mcp-knowledge/server.py" | xargs kill 2>/dev/null && echo "  ✓ MCP server stopped" || echo "  - No MCP server running"
}

case "${1:-}" in
  --help|-h)  usage ;;
  --mcp)      start_mcp ;;
  --all)      start_all "${2:-8765}" ;;
  --stop)     stop_all ;;
  --setup)    bash "$DIR/scripts/setup_mcp.sh" "${@:2}" ;;
  *)          start_web "$WEB_PORT" ;;
esac
