# KG Studio

Build knowledge graphs from **any source** — code, videos, docs, research, images.
Use them as domain-specific memory for AI agents via MCP.

**[ภาษาไทยอยู่ด้านล่าง](#kg-studio-ภาษาไทย)**

---

## Overview

KG Studio turns unstructured knowledge into a searchable, visual graph. It works with multiple AI tools:

- **Claude Code** = brain (researches, extracts KG, answers queries)
- **Gemini CLI** = eyes (watches videos, reads PDFs, describes images)
- **No API keys needed** — works with Claude Max + Google Account free tier

## Quick Start

```bash
./setup                                 # Interactive setup wizard
```

Then in Claude Code:

```
/zy-research eBPF observability            # Research topic → KG
/zy-pipeline gofiber/fiber                 # GitHub repo → KG
/zy-pipeline https://youtu.be/xxx          # Video → KG
/zy-learn Kubernetes networking            # Deep learn: web + repos + videos → KG
/zy-compare chi vs fiber vs echo           # Compare frameworks → KG
/zy-serve                                  # View graph → localhost:8765
```

## Prerequisites

| Dependency | Required | Notes |
|---|---|---|
| **python3** | Yes | 3.10+ |
| **git** | Yes | For repo ingestion |
| **Claude Code** | Recommended | Slash commands + MCP |
| **Gemini CLI** | Optional | Video/PDF/image support (`npm i -g @google/gemini-cli`) |
| **Codex CLI** | Optional | Experimental support |

## Setup

```bash
./setup              # Interactive first-time setup
./setup --check      # Check current status
./setup --rerun      # Reconfigure
```

The wizard will:
1. Check dependencies
2. Choose your AI tool (Claude Code / Gemini CLI / Codex CLI)
3. Choose execution mode (single / subagent) — Claude Code only
4. Enable multimedia support (Gemini CLI)
5. Enable voice interaction (speak/listen via microphone)
6. Choose skill profile (minimal / standard / full)
7. Install templates and MCP configs

### Execution Modes

| Mode | Description |
|---|---|
| **single** | Sequential execution — simple, reliable (default) |
| **subagent** | Parallel workers via Task tool — faster for large jobs |

Override anytime with: `ZYNAPSE_KG_MODE=single` or `ZYNAPSE_KG_MODE=subagent`

## Commands

### Research & Learning

| Command | Description |
|---|---|
| `/zy-research <topic>` | Research from web, compile findings, build KG |
| `/zy-learn <topic>` | Deep learn: web + repos + Gemini + videos → KG |
| `/zy-compare <A> vs <B>` | Compare technologies/tools with matrix → KG |

### Ingestion

| Command | Description |
|---|---|
| `/zy-pipeline <source>` | Auto-detect source type (URL, repo, video) → KG |
| `/zy-ingest:url <url>` | Fetch web page → document |
| `/zy-ingest:github <repo>` | Clone GitHub repo → documents |
| `/zy-ingest:video <url>` | Gemini watches video → summary (`--pre-extract` for 0-token KG) |
| `/zy-ingest:pdf <file>` | Gemini reads PDF → text (`--pre-extract` for 0-token KG) |
| `/zy-ingest:image <file>` | Gemini describes image → text (`--pre-extract` for 0-token KG) |
| `/zy-ingest:file <path>` | Copy local file → document |

### Processing

| Command | Description |
|---|---|
| `/zy-extract` | Extract entities & relationships from all documents |
| `/zy-build` | Merge extractions into unified graph |
| `/zy-analyze` | Deep analysis of cloned repo code |

### Viewing

| Command | Description |
|---|---|
| `/zy-serve` | Start web UI at localhost:8765 |
| `/zy-start-mcp` | Start MCP server (stdio or HTTP/SSE) for other AI tools |
| `/zy-query <question>` | Search the knowledge graph |
| `/zy-graph-stats` | Show graph statistics |
| `/zy-clear-data` | Reset all data |

### Gemini

| Command | Description |
|---|---|
| `/zy-gemini:ask <prompt>` | Send prompt to Gemini CLI |
| `/zy-gemini:video <url>` | Send video to Gemini CLI |
| `/zy-gemini:check` | Verify Gemini CLI installation |

## CLI Usage (without AI tools)

```bash
./kg ingest url https://go.dev/doc/effective_go
./kg ingest github gofiber/fiber
./kg ingest video https://youtu.be/xxx --pre-extract   # Gemini creates .txt + .json (0 Claude tokens)
./kg build
./kg serve
./kg mcp                                                # Start MCP server (stdio)
./kg mcp --http                                         # Start MCP server (HTTP/SSE, port 3100)
./kg query "middleware"
./kg stats
./kg hash                                               # Show content hash manifest
./kg clear
```

### Pre-extract Workflow (0 Claude tokens)

For video/PDF/image sources, add `--pre-extract` to have Gemini extract the knowledge graph JSON directly — skipping the Claude extraction step entirely:

```bash
./kg ingest video https://youtu.be/xxx --pre-extract    # Gemini creates .txt + .json
./kg build                                               # Merge into graph (no /zy-extract needed)
./kg serve
```

### Content Deduplication

Re-ingesting the same content is automatically detected via SHA-256 content hashing. The manifest is stored at `data/documents/.manifest.json`:

```bash
./kg ingest url https://example.com                     # First time: ingests normally
./kg ingest url https://example.com                     # Second time: "Content unchanged"
./kg hash                                               # View manifest status
```

## Skill Management

Skills are sourced from 3 locations: built-in (`templates/`), custom (`skills/*.md`), external (`skills/external/`).

### Profiles

| Profile | Skills | Use case |
|---|---|---|
| `minimal` | 8 core skills | Basic query + ingest only |
| `standard` | 17 skills | General usage (default) |
| `full` | All skills | Everything including custom/external |
| `custom` | User-defined | Pick your own |

### Skill CLI

```bash
./kg skill list                          # Show all skills + status
./kg skill profile [name]               # Show/switch profile
./kg skill enable <name>                # Enable a skill
./kg skill disable <name>               # Disable a skill
./kg skill install <source>             # Install from .md file, directory, or git URL
./kg skill uninstall <name>             # Remove custom/external skill
./kg skill update                       # Git pull all external repos
./kg skill create <name>                # Create new skill template
```

### Installing External Skills

```bash
# From a local .md file
./kg skill install ./my-skill.md

# From a local directory (all .md files)
./kg skill install ./my-skills/

# From a git repository
./kg skill install https://github.com/user/skill-pack
```

## Using the Knowledge Graph in Other Projects

### Claude Code

```json
// any-project/.mcp.json
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["/path/to/kg-studio/mcp-knowledge/server.py"]
    }
  }
}
```

### Gemini CLI

```json
// ~/.gemini/settings.json
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["/path/to/kg-studio/mcp-knowledge/server.py"],
      "trust": true
    }
  }
}
```

### Codex CLI

```toml
# ~/.codex/config.toml
[mcp_servers.zynapse-kg]
command = "python3"
args = ["/path/to/kg-studio/mcp-knowledge/server.py"]
```

Or run `./scripts/setup_mcp.sh --apply` to write configs automatically.

### MCP Tools Available

| Tool | Description |
|---|---|
| `search_entities` | Search entities by name, type, or description |
| `query_graph` | Natural language question answering |
| `explain_concept` | Deep info about a single entity |
| `get_neighbors` | Find connected entities |
| `find_path` | Shortest path between two entities |
| `list_by_type` | List all entities of a type |
| `get_stats` | Graph statistics |
| `list_sources` | Source documents in the knowledge base |
| `get_source_summary` | Outline of a source document |
| `get_source_section` | Read a specific section from a source |
| `search_sources` | Full-text search across all document content (FTS5) |

### Skills Tools (v2.0)

A second MCP server (`mcp-skills/server.py`) exposes slash commands, execution tools, and skill management to any AI tool — no extra dependencies:

| Tool | Description |
|---|---|
| `list_skills` | Discover enabled skills (filtered by active profile) |
| `get_skill` | Get skill instructions (markdown) for AI to follow step-by-step |
| `ingest` | Ingest a source (url, file, github, video, pdf, image). Supports `pre_extract` for 0-token KG |
| `build_graph` | Merge extractions into unified graph |
| `start_server` | Start web UI for graph visualization |
| `start_mcp_server` | Start KG MCP server in HTTP/SSE mode for remote access |
| `clear_data` | Delete all KG data |
| `install_skill` | Install skill from local .md file, directory, or git URL |
| `uninstall_skill` | Remove a custom/external skill |
| `enable_skill` | Enable a specific skill |
| `disable_skill` | Disable a specific skill |
| `set_profile` | Switch skill profile (minimal/standard/full/custom) |

### Voice Tools (optional)

Enable voice during `./setup` to add these MCP tools:

| Tool | Description |
|---|---|
| `speak` | Text-to-speech — AI speaks to the user |
| `listen` | Speech-to-text — record from microphone, transcribe with Whisper |
| `converse` | Speak a message, then listen for response |
| `voice_status` | Check microphone, TTS engine, STT model availability |

**Requirements:** `faster-whisper`, `sounddevice`, `numpy` (installed automatically during setup)

| OS | TTS Engine | Audio |
|---|---|---|
| macOS | `say` (built-in) | PortAudio bundled |
| Windows | SAPI5 (built-in) | PortAudio bundled |
| Linux | `espeak` (install) | `libportaudio2` (install) |

Optional: install `piper-tts` for neural TTS quality.

## Security

KG Studio is designed for **local development use**. The following security measures are in place:

### Network

- **Localhost only** — All servers bind to `127.0.0.1` by default (not `0.0.0.0`)
- **Restricted CORS** — Only `localhost` and `127.0.0.1` origins are allowed
- Use `--host 0.0.0.0` explicitly if you need remote access (not recommended without a reverse proxy)

### Input Validation

- **Query length limits** — MCP tool inputs are capped at 1000 chars (queries) / 200 chars (entity names)
- **Port validation** — Only ports 1024-65535 are accepted
- **SQL injection safe** — All SQLite queries use parameterized `?` placeholders
- **FTS5 sanitization** — User queries are cleaned of special characters before FTS5 matching

### Skill Installation

- **Git URL allowlist** — Only repos from `github.com`, `gitlab.com`, `bitbucket.org` are accepted
- **Git hooks disabled** — Cloned repos cannot execute post-checkout hooks
- **Path traversal protection** — Destination paths are validated to stay within the `skills/` directory
- **Name sanitization** — Repo and file names must match `[a-zA-Z0-9_.-]`

### Recommendations for Production

If you plan to expose KG Studio beyond localhost:

1. Put the HTTP server behind a reverse proxy (nginx/Caddy) with TLS
2. Set `MCP_AUTH_TOKEN` environment variable and add token validation
3. Pin dependency versions in `requirements.txt`
4. Run in a container or isolated environment

## Project Structure

```
kg-studio/
├── setup                    # Interactive setup wizard
├── kg                       # CLI entry point
├── mcp.sh                   # Standalone MCP server launcher (stdio/HTTP)
├── serve.sh                 # Manual web UI / MCP server launcher
├── CLAUDE.md                # Claude Code project instructions
├── skills/                  # Skill management
│   ├── registry.json        # Skill manifest (profiles, enabled/disabled)
│   └── external/            # Git-cloned skill packs
├── mcp-knowledge/
│   └── server.py            # MCP server — knowledge graph (stdio + HTTP/SSE)
├── mcp-skills/
│   └── server.py            # MCP server — skills + management (stdio)
├── mcp-voice/
│   ├── server.py            # MCP server — voice interaction (stdio)
│   ├── requirements.txt     # pip dependencies
│   └── install.sh           # Cross-platform installer
├── scripts/
│   ├── db.py                # Shared SQLite layer (FTS5 + vector search)
│   ├── build_graph.py       # Merge extractions → graph + SQLite
│   ├── serve.py             # Web UI HTTP server + API
│   ├── gemini.sh            # Gemini CLI wrapper (--pre-extract support)
│   ├── gemini_video.py      # Video processing helper
│   ├── github_ingest.sh     # GitHub repo cloner + analyzer
│   ├── hash_util.py         # Content hash manifest (SHA-256 dedup)
│   ├── ingest_url.sh        # URL fetcher
│   └── setup_mcp.sh         # MCP config generator (standalone)
├── templates/
│   ├── claude-code/         # Claude Code slash commands + .mcp.json
│   ├── gemini-cli/          # GEMINI.md instructions
│   └── codex-cli/           # CODEX.md instructions
├── web/                     # 3D graph visualization frontend
└── data/                    # Working data (created by setup)
    ├── documents/           # Ingested source documents
    │   └── .manifest.json   # Content hash manifest (auto-generated)
    ├── extractions/         # Extracted entity/relationship JSONs
    ├── graph/               # Unified graph
    │   ├── nodes.json       # Node data (JSON fallback)
    │   ├── edges.json       # Edge data (JSON fallback)
    │   └── kg.db            # SQLite DB (FTS5 + vector, primary)
    └── repos/               # Cloned repositories
```

---

# KG Studio (ภาษาไทย)

สร้าง Knowledge Graph จาก**แหล่งข้อมูลใดก็ได้** — โค้ด, วิดีโอ, เอกสาร, งานวิจัย, รูปภาพ
ใช้เป็นหน่วยความจำเฉพาะทางสำหรับ AI agents ผ่าน MCP

## ภาพรวม

KG Studio แปลงความรู้ที่ไม่มีโครงสร้างให้เป็น graph ที่ค้นหาและแสดงผลได้ ทำงานร่วมกับ AI tools หลายตัว:

- **Claude Code** = สมอง (วิจัย, สกัด KG, ตอบคำถาม)
- **Gemini CLI** = ตา (ดูวิดีโอ, อ่าน PDF, อธิบายรูปภาพ)
- **ไม่ต้องใช้ API key** — ใช้ Claude Max + Google Account ฟรี

## เริ่มต้นใช้งาน

```bash
./setup                                 # ตัวช่วยตั้งค่าแบบ interactive
```

จากนั้นใน Claude Code:

```
/zy-research eBPF observability            # วิจัยหัวข้อ → KG
/zy-pipeline gofiber/fiber                 # GitHub repo → KG
/zy-pipeline https://youtu.be/xxx          # วิดีโอ → KG
/zy-learn Kubernetes networking            # เรียนรู้เชิงลึก: เว็บ + repo + วิดีโอ → KG
/zy-compare chi vs fiber vs echo           # เปรียบเทียบ framework → KG
/zy-serve                                  # ดู graph → localhost:8765
```

## ความต้องการของระบบ

| Dependency | จำเป็น | หมายเหตุ |
|---|---|---|
| **python3** | ใช่ | 3.10 ขึ้นไป |
| **git** | ใช่ | สำหรับ ingest repo |
| **Claude Code** | แนะนำ | Slash commands + MCP |
| **Gemini CLI** | ไม่จำเป็น | รองรับวิดีโอ/PDF/รูปภาพ (`npm i -g @google/gemini-cli`) |

## การตั้งค่า

```bash
./setup              # ตั้งค่าครั้งแรกแบบ interactive
./setup --check      # ดูสถานะปัจจุบัน
./setup --rerun      # ตั้งค่าใหม่
```

ตัวช่วยจะ:
1. ตรวจ dependency
2. เลือก AI tool (Claude Code / Gemini CLI / Codex CLI)
3. เลือกโหมดการทำงาน (single / subagent) — เฉพาะ Claude Code
4. เปิด/ปิดการรองรับมัลติมีเดีย (Gemini CLI)
5. เปิด/ปิดการสั่งงานด้วยเสียง (พูด/ฟังผ่านไมค์)
6. เลือก skill profile (minimal / standard / full)
7. ติดตั้ง template และ MCP config

### โหมดการทำงาน

| โหมด | คำอธิบาย |
|---|---|
| **single** | ทำงานทีละขั้นตอน — เรียบง่าย, เสถียร (ค่าเริ่มต้น) |
| **subagent** | ใช้ parallel workers ผ่าน Task tool — เร็วกว่าสำหรับงานใหญ่ |

เปลี่ยนได้ตลอดด้วย: `ZYNAPSE_KG_MODE=single` หรือ `ZYNAPSE_KG_MODE=subagent`

## คำสั่งทั้งหมด

### วิจัยและเรียนรู้

| คำสั่ง | คำอธิบาย |
|---|---|
| `/zy-research <หัวข้อ>` | วิจัยจากเว็บ, รวบรวมผล, สร้าง KG |
| `/zy-learn <หัวข้อ>` | เรียนรู้เชิงลึก: เว็บ + repo + Gemini + วิดีโอ → KG |
| `/zy-compare <A> vs <B>` | เปรียบเทียบเทคโนโลยีพร้อมตารางเปรียบเทียบ → KG |

### นำเข้าข้อมูล

| คำสั่ง | คำอธิบาย |
|---|---|
| `/zy-pipeline <source>` | ตรวจจับประเภทอัตโนมัติ (URL, repo, วิดีโอ) → KG |
| `/zy-ingest:url <url>` | ดึงหน้าเว็บ → เอกสาร |
| `/zy-ingest:github <repo>` | Clone GitHub repo → เอกสาร |
| `/zy-ingest:video <url>` | Gemini ดูวิดีโอ → สรุป (`--pre-extract` สร้าง KG ไม่เสีย token) |
| `/zy-ingest:pdf <file>` | Gemini อ่าน PDF → ข้อความ (`--pre-extract` สร้าง KG ไม่เสีย token) |
| `/zy-ingest:image <file>` | Gemini อธิบายรูป → ข้อความ (`--pre-extract` สร้าง KG ไม่เสีย token) |
| `/zy-ingest:file <path>` | คัดลอกไฟล์ → เอกสาร |

### ประมวลผล

| คำสั่ง | คำอธิบาย |
|---|---|
| `/zy-extract` | สกัด entity และ relationship จากเอกสารทั้งหมด |
| `/zy-build` | รวม extraction เป็น graph เดียว |
| `/zy-analyze` | วิเคราะห์โค้ด repo เชิงลึก |

### แสดงผล

| คำสั่ง | คำอธิบาย |
|---|---|
| `/zy-serve` | เปิด web UI ที่ localhost:8765 |
| `/zy-start-mcp` | เริ่ม MCP server (stdio หรือ HTTP/SSE) สำหรับ AI tools อื่น |
| `/zy-query <คำถาม>` | ค้นหาใน knowledge graph |
| `/zy-graph-stats` | แสดงสถิติของ graph |
| `/zy-clear-data` | ล้างข้อมูลทั้งหมด |

## ใช้งาน CLI (ไม่ต้องมี AI tool)

```bash
./kg ingest url https://go.dev/doc/effective_go
./kg ingest github gofiber/fiber
./kg ingest video https://youtu.be/xxx --pre-extract   # Gemini สร้าง .txt + .json (ไม่เสีย Claude token)
./kg build
./kg serve
./kg mcp                                                # เริ่ม MCP server (stdio)
./kg mcp --http                                         # เริ่ม MCP server (HTTP/SSE, พอร์ต 3100)
./kg query "middleware"
./kg stats
./kg hash                                               # ดู content hash manifest
./kg clear
```

### Pre-extract Workflow (ไม่เสีย Claude token)

สำหรับวิดีโอ/PDF/รูปภาพ เพิ่ม `--pre-extract` เพื่อให้ Gemini สร้าง KG JSON โดยตรง — ข้ามขั้นตอน extraction ของ Claude:

```bash
./kg ingest video https://youtu.be/xxx --pre-extract    # Gemini สร้าง .txt + .json
./kg build                                               # รวมเป็น graph (ไม่ต้อง /zy-extract)
./kg serve
```

### Content Deduplication

การ ingest ซ้ำจะถูกตรวจจับอัตโนมัติด้วย SHA-256 content hash เก็บไว้ที่ `data/documents/.manifest.json`:

```bash
./kg ingest url https://example.com                     # ครั้งแรก: ingest ปกติ
./kg ingest url https://example.com                     # ครั้งที่ 2: "Content unchanged"
./kg hash                                               # ดูสถานะ manifest
```

## ใช้ Knowledge Graph ในโปรเจกต์อื่น

เพิ่ม MCP server ใน config ของ AI tool ที่ใช้:

```json
{
  "mcpServers": {
    "zynapse-kg": {
      "command": "python3",
      "args": ["/path/to/kg-studio/mcp-knowledge/server.py"]
    }
  }
}
```

หรือรัน `./scripts/setup_mcp.sh --apply` เพื่อเขียน config อัตโนมัติ

## Skills MCP Server (v2.0)

MCP server ตัวที่สอง (`mcp-skills/server.py`) เปิดให้ AI tool ใดก็ได้ใช้ slash commands, execution tools และจัดการ skills — ไม่ต้องติดตั้งอะไรเพิ่ม:

| MCP Tool | คำอธิบาย |
|---|---|
| `list_skills` | ดูรายชื่อ skills ที่เปิดอยู่ (filter ตาม profile) |
| `get_skill` | ดึงคำสั่งละเอียด (markdown) ให้ AI ทำตาม |
| `ingest` | นำเข้าข้อมูล (url, file, github, video, pdf, image) รองรับ `pre_extract` สำหรับ 0-token KG |
| `build_graph` | รวม extraction เป็น graph เดียว |
| `start_server` | เปิด web UI แสดงผล graph |
| `start_mcp_server` | เริ่ม KG MCP server แบบ HTTP/SSE สำหรับเข้าถึงระยะไกล |
| `clear_data` | ลบข้อมูล KG ทั้งหมด |
| `install_skill` | ลง skill จากไฟล์ .md, โฟลเดอร์, หรือ git URL |
| `uninstall_skill` | ลบ skill (custom/external) |
| `enable_skill` | เปิด skill |
| `disable_skill` | ปิด skill |
| `set_profile` | สลับ profile (minimal/standard/full/custom) |

## จัดการ Skills

Skills มาจาก 3 แหล่ง: built-in (`templates/`), custom (`skills/*.md`), external (`skills/external/`)

### Profiles

| Profile | Skills | ใช้เมื่อ |
|---|---|---|
| `minimal` | 8 skills หลัก | ใช้แค่ query + ingest |
| `standard` | 17 skills | งานทั่วไป (ค่าเริ่มต้น) |
| `full` | ทุก skills | ต้องการทุกอย่างรวม custom/external |
| `custom` | เลือกเอง | จัดเอง |

### Skill CLI

```bash
./kg skill list                          # แสดง skills ทั้งหมด + สถานะ
./kg skill profile [name]               # ดู/เปลี่ยน profile
./kg skill enable <name>                # เปิด skill
./kg skill disable <name>               # ปิด skill
./kg skill install <source>             # ลงจากไฟล์ .md, โฟลเดอร์, หรือ git URL
./kg skill uninstall <name>             # ลบ skill (custom/external)
./kg skill update                       # git pull ทุก external repos
./kg skill create <name>                # สร้าง template skill ใหม่
```

## เสียง (ไม่บังคับ)

เปิดใช้งานตอน `./setup` เพื่อให้ AI พูดและฟังผ่านไมค์

| MCP Tool | คำอธิบาย |
|---|---|
| `speak` | AI พูดข้อความให้ผู้ใช้ฟัง |
| `listen` | อัดเสียงจากไมค์ แปลงเป็นข้อความด้วย Whisper |
| `converse` | พูดข้อความ แล้วรอฟังคำตอบ |
| `voice_status` | ตรวจสอบไมค์, TTS, STT |

ต้องการ: `faster-whisper`, `sounddevice`, `numpy` (ติดตั้งอัตโนมัติตอน setup)

## ความปลอดภัย

KG Studio ออกแบบมาสำหรับ**การใช้งานในเครื่อง (local development)** มีมาตรการรักษาความปลอดภัยดังนี้:

### เครือข่าย

- **เฉพาะ localhost** — ทุกเซิร์ฟเวอร์ bind ที่ `127.0.0.1` (ไม่ใช่ `0.0.0.0`)
- **CORS จำกัด** — อนุญาตเฉพาะ origin จาก `localhost` และ `127.0.0.1`
- ใช้ `--host 0.0.0.0` หากต้องการเข้าถึงจากเครือข่าย (ไม่แนะนำโดยไม่มี reverse proxy)

### ตรวจสอบ input

- **จำกัดความยาว query** — MCP tool รับได้สูงสุด 1000 ตัวอักษร (query) / 200 ตัวอักษร (entity name)
- **ตรวจสอบพอร์ต** — รับเฉพาะพอร์ต 1024-65535
- **ป้องกัน SQL injection** — ทุก query ใช้ parameterized `?` placeholders
- **ทำความสะอาด FTS5** — ลบอักขระพิเศษก่อนส่ง query

### การติดตั้ง Skill

- **Allowlist โดเมน Git** — รับเฉพาะ repo จาก `github.com`, `gitlab.com`, `bitbucket.org`
- **ปิด Git hooks** — repo ที่ clone มาไม่สามารถรัน hook ได้
- **ป้องกัน path traversal** — ตรวจสอบ path ปลายทางให้อยู่ใน `skills/` เท่านั้น
- **ตรวจสอบชื่อ** — ชื่อ repo และไฟล์ต้องตรงกับ `[a-zA-Z0-9_.-]`

### คำแนะนำสำหรับ production

หากต้องการเปิดให้เข้าถึงจากภายนอก:

1. ใส่ reverse proxy (nginx/Caddy) หน้าเซิร์ฟเวอร์พร้อม TLS
2. ตั้ง environment variable `MCP_AUTH_TOKEN` และเพิ่มการตรวจสอบ token
3. ล็อกเวอร์ชัน dependency ใน `requirements.txt`
4. รันใน container หรือ environment ที่แยกออกมา

## โครงสร้างโปรเจกต์

```
kg-studio/
├── setup                    # ตัวช่วยตั้งค่า
├── kg                       # CLI หลัก
├── mcp.sh                   # ตัวเปิด MCP server (stdio/HTTP)
├── serve.sh                 # เปิด web UI / MCP server
├── CLAUDE.md                # คำสั่งสำหรับ Claude Code
├── skills/                  # จัดการ skills
│   ├── registry.json        # Manifest (profiles, enabled/disabled)
│   └── external/            # Skill packs จาก git
├── mcp-knowledge/
│   └── server.py            # MCP server — knowledge graph (stdio + HTTP/SSE)
├── mcp-skills/
│   └── server.py            # MCP server — skills + จัดการ (stdio)
├── mcp-voice/               # MCP server — เสียง (พูด/ฟัง)
├── scripts/
│   ├── db.py                # SQLite layer กลาง (FTS5 + vector search)
│   ├── build_graph.py       # รวม extraction → graph + SQLite
│   ├── serve.py             # เว็บเซิร์ฟเวอร์ + API
│   ├── gemini.sh            # Gemini CLI wrapper
│   └── ...                  # สคริปต์อื่นๆ
├── templates/               # Template สำหรับ AI tools ต่างๆ
├── web/                     # หน้าเว็บแสดง 3D graph
└── data/                    # ข้อมูล (สร้างโดย setup)
    ├── documents/           # เอกสารที่นำเข้า
    ├── extractions/         # JSON ที่สกัดได้
    ├── graph/
    │   ├── nodes.json       # Node data (JSON fallback)
    │   ├── edges.json       # Edge data (JSON fallback)
    │   └── kg.db            # SQLite DB หลัก (FTS5 + vector)
    └── repos/               # Repository ที่ clone มา
```
