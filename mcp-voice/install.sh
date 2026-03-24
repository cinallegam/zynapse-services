#!/usr/bin/env bash
#═══════════════════════════════════════════════════════════════════════════════
# mcp-voice — Cross-platform dependency installer
#
# Detects OS and installs:
#   - pip: faster-whisper, sounddevice, numpy
#   - system: PortAudio (Linux), espeak (Linux)
#═══════════════════════════════════════════════════════════════════════════════
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

BOLD='\033[1m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "  ${GREEN}✓${NC} $*"; }
warn()  { echo -e "  ${YELLOW}⚠${NC} $*"; }
err()   { echo -e "  ${RED}✗${NC} $*"; }

echo -e "\n${BOLD}Installing mcp-voice dependencies...${NC}\n"

# ── System dependencies (Linux only) ─────────────────────────────────────────
if [[ "$(uname)" == "Linux" ]]; then
    echo -e "  ${BOLD}System packages (Linux):${NC}"
    if command -v apt-get &>/dev/null; then
        if ! dpkg -s libportaudio2 &>/dev/null 2>&1; then
            warn "Installing libportaudio2 and espeak (may need sudo)..."
            sudo apt-get update -qq && sudo apt-get install -y -qq libportaudio2 espeak
            info "libportaudio2 + espeak installed"
        else
            info "libportaudio2 already installed"
        fi
    elif command -v dnf &>/dev/null; then
        sudo dnf install -y portaudio espeak-ng
        info "portaudio + espeak-ng installed"
    elif command -v pacman &>/dev/null; then
        sudo pacman -S --noconfirm portaudio espeak-ng
        info "portaudio + espeak-ng installed"
    else
        warn "Unknown package manager. Please install: portaudio, espeak"
    fi
elif [[ "$(uname)" == "Darwin" ]]; then
    info "macOS: say (built-in TTS), PortAudio bundled with sounddevice"
else
    info "Windows: SAPI5 (built-in TTS), PortAudio bundled with sounddevice"
fi

# ── Python dependencies ──────────────────────────────────────────────────────
echo ""
echo -e "  ${BOLD}Python packages:${NC}"
pip3 install -r "$SCRIPT_DIR/requirements.txt"
info "faster-whisper, sounddevice, numpy installed"

echo ""
info "mcp-voice ready! Test with: python3 $SCRIPT_DIR/server.py"
echo ""
