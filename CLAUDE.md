# Zynapse-KG

Build knowledge graphs from **any source** — code, videos, docs, research, images.
Use them as domain-specific memory for AI agents via MCP.

**Claude Code** = brain (researches, extracts KG, answers queries)
**Gemini CLI** = eyes (watches videos, reads PDFs, describes images, cross-references research)
**No API keys** = Claude Max + Google Account free tier

## Quick Start

```
./setup                                 Interactive setup wizard
/zy-research eBPF observability         Research topic → KG
/zy-pipeline gofiber/fiber              GitHub repo → KG
/zy-pipeline https://youtu.be/xxx       Video → KG
/zy-learn Kubernetes networking         Deep learn: web + repos + videos → KG
/zy-compare chi vs fiber vs echo        Compare frameworks → KG
/zy-serve                               View graph → localhost:8765
```

## Using Knowledge in Other Projects

### Claude Code (.mcp.json)

```json
// any-project/.mcp.json
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["/path/to/zynapse-kg/mcp-knowledge/server.py"]
    }
  }
}
```

### Gemini CLI (~/.gemini/settings.json)

```json
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["/path/to/zynapse-kg/mcp-knowledge/server.py"],
      "trust": true
    }
  }
}
```

### Codex CLI (~/.codex/config.toml)

```toml
[mcp_servers.zynapse-kg]
command = "python3"
args = ["/path/to/zynapse-kg/mcp-knowledge/server.py"]
```

> **Note:** Codex CLI has a known issue ([#3441](https://github.com/openai/codex/issues/3441)) where MCP servers from config.toml may not work in all cases.

### Auto-setup

Run `./setup` for interactive setup, or `./scripts/setup_mcp.sh --apply` to write MCP configs automatically.

All commands → `templates/` — run `./setup` to install for your AI tool.

## Skills MCP Server (v2.0)

A second MCP server (`mcp-skills/server.py`) exposes slash commands, execution tools, and skill management to any AI tool:

| MCP Tool | Description |
|---|---|
| `list_skills()` | Discover enabled skills (filtered by active profile) |
| `get_skill(name, arguments)` | Get skill instructions (markdown) for AI to follow |
| `ingest(type, source)` | Ingest a source (url, file, github, video, pdf, image) |
| `build_graph()` | Merge extractions into unified graph |
| `start_server(port)` | Start web UI at localhost:8765 |
| `clear_data()` | Delete all KG data |
| `install_skill(source)` | Install skill from local .md file, directory, or git URL |
| `uninstall_skill(name)` | Remove a custom/external skill |
| `enable_skill(name)` | Enable a specific skill |
| `disable_skill(name)` | Disable a specific skill |
| `set_profile(name)` | Switch skill profile (minimal/standard/full/custom) |

No extra dependencies — uses Python stdlib + subprocess to call existing scripts.

## Skill Management

Skills are sourced from 3 locations: built-in (`templates/`), custom (`skills/*.md`), external (`skills/external/`).

### Profiles

| Profile | Skills | Use case |
|---|---|---|
| `minimal` | 8 core skills | Basic query + ingest only |
| `standard` | 17 skills (default) | General usage |
| `full` | All skills | Everything including custom/external |
| `custom` | User-defined | Pick your own |

### CLI

```
./kg skill list                          # Show all skills + status
./kg skill profile [name]               # Show/switch profile
./kg skill enable <name>                # Enable a skill
./kg skill disable <name>               # Disable a skill
./kg skill install <source>             # Install from .md file, directory, or git URL
./kg skill uninstall <name>             # Remove custom/external skill
./kg skill update                       # Git pull all external repos
./kg skill create <name>                # Create new skill template
```

## Voice Interaction (optional)

Enable during `./setup` to let AI tools speak and listen via microphone.

| MCP Tool | Description |
|---|---|
| `speak(text)` | Text-to-speech — AI speaks to user |
| `listen(timeout_seconds)` | Speech-to-text — user speaks to AI |
| `converse(message)` | Speak then listen in one call |
| `voice_status()` | Check mic, TTS, STT availability |

Requires: `pip install faster-whisper sounddevice numpy` (~150MB Whisper model auto-downloads on first use)
