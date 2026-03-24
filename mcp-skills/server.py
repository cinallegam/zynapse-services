#!/usr/bin/env python3
"""
MCP Skills Server for Zynapse-KG v2.0 — Skill discovery, execution, and management.

Tools:
  list_skills      — discover enabled skills (filtered by profile + registry)
  get_skill        — get skill instructions (markdown) with arguments substituted
  ingest           — ingest a source (url, file, github, video, pdf, image)
  build_graph      — merge extractions into unified knowledge graph
  start_server     — start the web UI for graph visualization
  start_mcp_server — start the KG MCP server (HTTP/SSE) for remote access
  clear_data       — reset all KG data
  install_skill    — install a skill from local file, directory, or git repo
  uninstall_skill  — remove a custom/external skill
  enable_skill     — enable a skill
  disable_skill    — disable a skill
  set_profile      — switch skill profile (minimal/standard/full/custom)

Usage:
  python3 mcp-skills/server.py

Configure in .mcp.json:
  {"mcpServers": {"skills": {"command": "python3", "args": ["mcp-skills/server.py"]}}}
"""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
BUILTIN_DIR = BASE / "templates" / "claude-code" / ".claude" / "commands"
CUSTOM_DIR = BASE / "skills"
EXTERNAL_DIR = BASE / "skills" / "external"
REGISTRY_PATH = BASE / "skills" / "registry.json"

DEFAULT_REGISTRY = {
    "version": "2.0.0",
    "active_profile": "standard",
    "profiles": {
        "minimal": [
            "zy-build", "zy-clear-data", "zy-serve", "zy-graph-stats", "zy-query",
            "zy-ingest:url", "zy-ingest:file", "zy-ingest:github",
        ],
        "standard": [
            "zy-build", "zy-clear-data", "zy-serve", "zy-graph-stats", "zy-query",
            "zy-ingest:url", "zy-ingest:file", "zy-ingest:github",
            "zy-ingest:video", "zy-ingest:pdf", "zy-ingest:image",
            "zy-research", "zy-extract", "zy-pipeline", "zy-compare", "zy-learn", "zy-analyze",
        ],
        "full": ["*"],
        "custom": [],
    },
    "skills": {},
    "external_repos": {},
}


# ── Registry Management ─────────────────────────────────────

def _load_registry():
    """Load registry from disk, or create default if missing."""
    if REGISTRY_PATH.exists():
        try:
            return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return _init_registry()


def _save_registry(registry):
    """Write registry to disk atomically."""
    import tempfile
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(registry, indent=2, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(dir=str(REGISTRY_PATH.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, str(REGISTRY_PATH))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _init_registry():
    """Create default registry and save it."""
    registry = json.loads(json.dumps(DEFAULT_REGISTRY))  # deep copy
    _save_registry(registry)
    return registry


def _is_skill_enabled(name, registry):
    """Check if a skill is enabled based on profile + per-skill overrides."""
    profile = registry.get("active_profile", "standard")
    profile_skills = registry.get("profiles", {}).get(profile, [])

    # Per-skill override in registry.skills
    skill_entry = registry.get("skills", {}).get(name)
    if skill_entry is not None:
        return skill_entry.get("enabled", True)

    # Profile-based: "*" means all
    if "*" in profile_skills:
        return True

    return name in profile_skills


# ── Skill Discovery (3 sources) ──────────────────────────────

def _parse_frontmatter(content):
    """Extract description and argument-hint from YAML frontmatter."""
    desc = ""
    arg_hint = ""
    if content.startswith("---"):
        end = content.find("---", 3)
        if end != -1:
            frontmatter = content[3:end]
            for line in frontmatter.strip().split("\n"):
                if line.startswith("description:"):
                    desc = line.split(":", 1)[1].strip()
                elif line.startswith("argument-hint:"):
                    arg_hint = line.split(":", 1)[1].strip().strip('"').strip("'")
    return desc, arg_hint


def _categorize(name):
    """Auto-categorize a skill by name."""
    if name in ("zy-build", "zy-serve", "zy-clear-data"):
        return "execution"
    if name.startswith("zy-ingest:"):
        return "execution"
    if name in ("zy-research", "zy-extract", "zy-analyze", "zy-compare"):
        return "ai-driven"
    if name in ("zy-pipeline", "zy-learn"):
        return "hybrid"
    return "utility"


def _scan_dir(base_dir, source_type):
    """Scan a directory for .md skill files, return dict of {name: metadata}."""
    skills = {}
    if not base_dir.exists():
        return skills

    for md in sorted(base_dir.rglob("*.md")):
        name = md.relative_to(base_dir).with_suffix("").as_posix()
        name = name.replace("/", ":")

        content = md.read_text(encoding="utf-8", errors="replace")
        desc, arg_hint = _parse_frontmatter(content)

        if not desc:
            body = content
            if content.startswith("---"):
                end = content.find("---", 3)
                if end != -1:
                    body = content[end + 3:].strip()
            for line in body.split("\n"):
                line = line.strip()
                if line and not line.startswith("#"):
                    desc = line[:120]
                    break

        skills[name] = {
            "name": name,
            "description": desc,
            "has_arguments": "$ARGUMENTS" in content,
            "argument_hint": arg_hint,
            "category": _categorize(name),
            "source": source_type,
            "path": str(md),
        }

    return skills


def _discover_all_skills():
    """Scan all 3 sources: built-in, custom, external. Return all skills (unfiltered).
    Built-in scanned LAST so they cannot be overwritten by custom/external."""
    all_skills = {}

    # 1. Custom: skills/*.md (not registry.json, not external/) — scanned first
    if CUSTOM_DIR.exists():
        for md in sorted(CUSTOM_DIR.glob("*.md")):
            name = md.stem
            content = md.read_text(encoding="utf-8", errors="replace")
            desc, arg_hint = _parse_frontmatter(content)
            if not desc:
                body = content
                if content.startswith("---"):
                    end = content.find("---", 3)
                    if end != -1:
                        body = content[end + 3:].strip()
                for line in body.split("\n"):
                    line = line.strip()
                    if line and not line.startswith("#"):
                        desc = line[:120]
                        break
            all_skills[name] = {
                "name": name,
                "description": desc,
                "has_arguments": "$ARGUMENTS" in content,
                "argument_hint": arg_hint,
                "category": _categorize(name),
                "source": "custom",
                "path": str(md),
            }

    # 2. External: skills/external/**/*.md
    if EXTERNAL_DIR.exists():
        for repo_dir in sorted(EXTERNAL_DIR.iterdir()):
            if repo_dir.is_dir():
                for md in sorted(repo_dir.rglob("*.md")):
                    name = md.stem
                    content = md.read_text(encoding="utf-8", errors="replace")
                    desc, arg_hint = _parse_frontmatter(content)
                    if not desc:
                        body = content
                        if content.startswith("---"):
                            end = content.find("---", 3)
                            if end != -1:
                                body = content[end + 3:].strip()
                        for line in body.split("\n"):
                            line = line.strip()
                            if line and not line.startswith("#"):
                                desc = line[:120]
                                break
                    all_skills[name] = {
                        "name": name,
                        "description": desc,
                        "has_arguments": "$ARGUMENTS" in content,
                        "argument_hint": arg_hint,
                        "category": _categorize(name),
                        "source": "external",
                        "path": str(md),
                    }

    # 3. Built-in: templates/ — scanned LAST so they cannot be overwritten
    all_skills.update(_scan_dir(BUILTIN_DIR, "built-in"))

    return all_skills


def _discover_skills():
    """Discover only enabled skills (filtered by registry + profile)."""
    registry = _load_registry()
    all_skills = _discover_all_skills()

    return {
        name: skill for name, skill in all_skills.items()
        if _is_skill_enabled(name, registry)
    }


def _get_skill_path(name):
    """Resolve skill name to .md file path from any source."""
    all_skills = _discover_all_skills()
    if name in all_skills:
        path = Path(all_skills[name]["path"])
        return path if path.exists() else None

    # Fallback: try built-in path directly (with traversal guard)
    rel = name.replace(":", "/") + ".md"
    path = (BUILTIN_DIR / rel).resolve()
    if not str(path).startswith(str(BUILTIN_DIR.resolve()) + os.sep):
        return None
    return path if path.exists() else None


# ── Skill API ────────────────────────────────────────────────

def list_skills() -> str:
    """List enabled skills with descriptions."""
    skills = _discover_skills()
    if not skills:
        registry = _load_registry()
        return json.dumps({
            "error": "No enabled skills found",
            "active_profile": registry.get("active_profile", "standard"),
            "hint": "Try set_profile('full') to enable all skills",
        })

    grouped = {}
    for s in skills.values():
        info = {k: v for k, v in s.items() if k != "path"}
        cat = info["category"]
        grouped.setdefault(cat, []).append(info)

    registry = _load_registry()
    return json.dumps({
        "active_profile": registry.get("active_profile", "standard"),
        "total": len(skills),
        "skills": grouped,
    }, indent=2, ensure_ascii=False)


def get_skill(name: str, arguments: str = "") -> str:
    """Get skill instructions with $ARGUMENTS replaced."""
    registry = _load_registry()
    all_skills = _discover_all_skills()

    if name not in all_skills:
        return json.dumps({
            "error": f"Skill '{name}' not found",
            "available": sorted(all_skills.keys()),
        })

    if not _is_skill_enabled(name, registry):
        return json.dumps({
            "error": f"Skill '{name}' is disabled",
            "hint": f"Use enable_skill('{name}') or set_profile('full') to enable it",
        })

    path = Path(all_skills[name]["path"])
    if not path.exists():
        return json.dumps({"error": f"Skill file not found for '{name}'"})

    content = path.read_text(encoding="utf-8", errors="replace")

    # Strip YAML frontmatter
    if content.startswith("---"):
        end = content.find("---", 3)
        if end != -1:
            content = content[end + 3:].strip()

    if arguments:
        content = content.replace("$ARGUMENTS", arguments)

    return json.dumps({
        "name": name,
        "instructions": content,
    }, indent=2, ensure_ascii=False)


# ── Management Tools (v2.0) ─────────────────────────────────

_ALLOWED_GIT_HOSTS = {"github.com", "gitlab.com", "bitbucket.org"}
_SAFE_NAME_RE = re.compile(r'^[a-zA-Z0-9_.-]+$')


def _validate_git_url(url: str) -> str | None:
    """Validate git URL. Returns error message or None if valid."""
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return f"Only HTTP(S) URLs allowed, got '{parsed.scheme}'"
    if parsed.hostname not in _ALLOWED_GIT_HOSTS:
        return f"Git host '{parsed.hostname}' not in allowlist: {sorted(_ALLOWED_GIT_HOSTS)}"
    # Must look like owner/repo — exactly 2 path segments
    path_parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(path_parts) < 2:
        return "URL must be in format: https://host/owner/repo"
    if len(path_parts) > 2:
        return "URL must be in format: https://host/owner/repo (no extra path segments)"
    if ".." in path_parts:
        return "Path traversal not allowed"
    if not all(_SAFE_NAME_RE.match(p) for p in path_parts):
        return "Invalid characters in owner/repo name"
    return None


def install_skill(source: str) -> str:
    """Install a skill from local file, local directory, or git repo URL."""
    registry = _load_registry()
    installed = []

    source = source.strip()
    if len(source) > 500:
        return json.dumps({"error": "Source string too long (max 500 chars)"})

    # Git repo URL
    if source.startswith("http://") or source.startswith("https://") or source.startswith("git@") or source.startswith("github.com/"):
        url = source
        if url.startswith("github.com/"):
            url = "https://" + url

        # Reject git@ protocol (no SSH)
        if url.startswith("git@"):
            return json.dumps({"error": "Only HTTPS URLs are supported"})

        # Remove trailing .git
        if url.endswith(".git"):
            url = url[:-4]

        # Validate URL
        if err := _validate_git_url(url):
            return json.dumps({"error": err})

        # Derive repo name from URL
        repo_name = url.rstrip("/").split("/")[-1]
        if not _SAFE_NAME_RE.match(repo_name):
            return json.dumps({"error": "Invalid repo name"})

        dest = EXTERNAL_DIR / repo_name

        if dest.exists():
            return json.dumps({"error": f"Already installed: {repo_name}", "path": str(dest)})

        EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            ["git", "clone", "--depth", "1",
             "-c", "core.hooksPath=/dev/null",
             url, str(dest)],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            return json.dumps({"error": "git clone failed. Check the URL and try again."})

        # Find all .md files in cloned repo
        for md in sorted(dest.rglob("*.md")):
            name = md.stem
            if name.lower() in ("readme", "license", "changelog", "contributing"):
                continue
            # Verify path stays within dest
            try:
                md.resolve().relative_to(dest.resolve())
            except ValueError:
                continue
            registry.setdefault("skills", {})[name] = {
                "source": "external",
                "enabled": True,
                "repo": url,
                "path": str(md.relative_to(BASE)),
            }
            installed.append(name)

        now = datetime.now(timezone.utc).isoformat()
        registry.setdefault("external_repos", {})[url] = {
            "cloned_at": now,
            "updated_at": now,
            "path": str(dest.relative_to(BASE)),
        }

        _save_registry(registry)
        return json.dumps({
            "success": True,
            "source": "git",
            "repo": url,
            "installed": installed,
            "total": len(installed),
        }, ensure_ascii=False)

    # Local path
    source_path = Path(source)
    if not source_path.is_absolute():
        source_path = Path.cwd() / source_path

    # Resolve symlinks and check existence
    source_path = source_path.resolve()
    if not source_path.exists():
        return json.dumps({"error": "Source not found"})

    CUSTOM_DIR.mkdir(parents=True, exist_ok=True)

    if source_path.is_file() and source_path.suffix == ".md":
        # Single .md file — verify destination stays in CUSTOM_DIR
        dest = (CUSTOM_DIR / source_path.name).resolve()
        if not str(dest).startswith(str(CUSTOM_DIR.resolve())):
            return json.dumps({"error": "Invalid destination path"})
        shutil.copy2(str(source_path), str(dest))
        name = source_path.stem
        registry.setdefault("skills", {})[name] = {
            "source": "custom",
            "enabled": True,
            "path": str(dest.relative_to(BASE)),
        }
        installed.append(name)

    elif source_path.is_dir():
        # Directory: copy all .md files
        for md in sorted(source_path.glob("*.md")):
            if md.stem.lower() in ("readme", "license", "changelog", "contributing"):
                continue
            dest = (CUSTOM_DIR / md.name).resolve()
            if not str(dest).startswith(str(CUSTOM_DIR.resolve())):
                continue
            shutil.copy2(str(md), str(dest))
            name = md.stem
            registry.setdefault("skills", {})[name] = {
                "source": "custom",
                "enabled": True,
                "path": str(dest.relative_to(BASE)),
            }
            installed.append(name)
    else:
        return json.dumps({"error": "Source must be a .md file or directory"})

    _save_registry(registry)
    return json.dumps({
        "success": True,
        "source": "local",
        "installed": installed,
        "total": len(installed),
    }, ensure_ascii=False)


def uninstall_skill(name: str) -> str:
    """Remove a custom/external skill. Built-in skills can only be disabled."""
    registry = _load_registry()
    all_skills = _discover_all_skills()

    if name not in all_skills:
        return json.dumps({"error": f"Skill '{name}' not found"})

    skill = all_skills[name]

    if skill["source"] == "built-in":
        return json.dumps({
            "error": f"Cannot uninstall built-in skill '{name}'. Use disable_skill() instead.",
        })

    # Delete the file (validate it's within project directory)
    path = Path(skill["path"]).resolve()
    base_resolved = BASE.resolve()
    if path.exists() and str(path).startswith(str(base_resolved) + os.sep):
        path.unlink()
    elif path.exists():
        return json.dumps({"error": f"Refusing to delete file outside project directory"})

    # Remove from registry
    registry.get("skills", {}).pop(name, None)
    _save_registry(registry)

    return json.dumps({
        "success": True,
        "uninstalled": name,
        "source": skill["source"],
    })


def enable_skill(name: str) -> str:
    """Enable a skill."""
    registry = _load_registry()
    all_skills = _discover_all_skills()

    if name not in all_skills:
        return json.dumps({"error": f"Skill '{name}' not found", "available": sorted(all_skills.keys())})

    registry.setdefault("skills", {})[name] = registry.get("skills", {}).get(name, {})
    registry["skills"][name]["enabled"] = True

    # If custom profile, add to the list
    if registry.get("active_profile") == "custom":
        custom_list = registry.get("profiles", {}).get("custom", [])
        if name not in custom_list:
            custom_list.append(name)
            registry["profiles"]["custom"] = custom_list

    _save_registry(registry)
    return json.dumps({"success": True, "enabled": name})


def disable_skill(name: str) -> str:
    """Disable a skill."""
    registry = _load_registry()
    all_skills = _discover_all_skills()

    if name not in all_skills:
        return json.dumps({"error": f"Skill '{name}' not found", "available": sorted(all_skills.keys())})

    registry.setdefault("skills", {})[name] = registry.get("skills", {}).get(name, {})
    registry["skills"][name]["enabled"] = False

    # If custom profile, remove from list
    if registry.get("active_profile") == "custom":
        custom_list = registry.get("profiles", {}).get("custom", [])
        if name in custom_list:
            custom_list.remove(name)
            registry["profiles"]["custom"] = custom_list

    _save_registry(registry)
    return json.dumps({"success": True, "disabled": name})


def set_profile(name: str) -> str:
    """Switch skill profile."""
    registry = _load_registry()
    valid = list(registry.get("profiles", {}).keys())

    if name not in valid:
        return json.dumps({"error": f"Unknown profile '{name}'", "available": valid})

    registry["active_profile"] = name

    # Clear per-skill overrides when switching profiles
    registry["skills"] = {
        k: v for k, v in registry.get("skills", {}).items()
        if v.get("source") in ("custom", "external")
    }

    _save_registry(registry)

    # Return the new skill list
    skills = _discover_skills()
    return json.dumps({
        "success": True,
        "active_profile": name,
        "enabled_skills": sorted(skills.keys()),
        "total": len(skills),
    }, indent=2, ensure_ascii=False)


# ── Execution Tools (unchanged from v1.0) ────────────────────

def ingest(type: str, source: str, pre_extract: bool = False) -> str:
    """Run ingestion via the ./kg CLI."""
    valid_types = ["url", "file", "github", "video", "pdf", "image"]
    if type not in valid_types:
        return json.dumps({"error": f"Invalid type '{type}'. Use: {valid_types}"})

    if not source:
        return json.dumps({"error": "source is required"})

    if len(source) > 2000:
        return json.dumps({"error": "source path too long"})

    # For url type, only allow http/https (prevent file:// SSRF)
    if type == "url":
        from urllib.parse import urlparse
        parsed_url = urlparse(source)
        if parsed_url.scheme not in ("http", "https"):
            return json.dumps({"error": "Only http:// and https:// URLs are allowed"})

    # For video type, only allow http/https
    if type == "video":
        from urllib.parse import urlparse as _urlparse
        _parsed = _urlparse(source)
        if _parsed.scheme not in ("http", "https"):
            return json.dumps({"error": "Only http:// and https:// URLs are allowed for video"})

    # For github type, validate owner/repo format
    if type == "github":
        import re as _re
        if not _re.match(r'^[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+$', source):
            return json.dumps({"error": "GitHub source must be in 'owner/repo' format"})

    # For file/pdf/image types, restrict to project dir or user home
    if type in ("file", "pdf", "image"):
        resolved = Path(source).resolve()
        home = Path.home()
        base_resolved = BASE.resolve()
        if not (str(resolved).startswith(str(base_resolved) + os.sep) or
                str(resolved).startswith(str(home) + os.sep) or
                resolved == base_resolved or resolved == home):
            return json.dumps({"error": "source must be under the project directory or user home"})

    kg_cli = BASE / "kg"
    if not kg_cli.exists():
        return json.dumps({"error": "kg CLI not found at project root"})

    cmd = [str(kg_cli), "ingest", type, source]

    # --pre-extract only for media types (video, pdf, image)
    if pre_extract and type in ("video", "pdf", "image"):
        cmd.append("--pre-extract")

    # Longer timeout when pre-extract is enabled (2 Gemini calls)
    timeout = 300 if pre_extract else 120

    try:
        result = subprocess.run(
            cmd,
            capture_output=True, text=True, cwd=str(BASE), timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return json.dumps({"error": f"Ingestion timed out after {timeout}s"})

    return json.dumps({
        "success": result.returncode == 0,
        "output": result.stdout.strip(),
        "error": result.stderr.strip() if result.returncode != 0 else None,
    }, ensure_ascii=False)


def build_graph() -> str:
    """Run build_graph.py to merge extractions into unified graph."""
    script = BASE / "scripts" / "build_graph.py"
    if not script.exists():
        return json.dumps({"error": "scripts/build_graph.py not found"})

    try:
        result = subprocess.run(
            ["python3", str(script)],
            capture_output=True, text=True, cwd=str(BASE), timeout=300,
        )
    except subprocess.TimeoutExpired:
        return json.dumps({"error": "Graph build timed out after 300s"})

    response = {
        "success": result.returncode == 0,
        "output": result.stdout.strip(),
    }

    if result.returncode == 0:
        nodes_file = BASE / "data" / "graph" / "nodes.json"
        edges_file = BASE / "data" / "graph" / "edges.json"
        if nodes_file.exists() and edges_file.exists():
            nodes = json.loads(nodes_file.read_text())
            edges = json.loads(edges_file.read_text())
            response["nodes"] = len(nodes)
            response["edges"] = len(edges)
    else:
        response["error"] = result.stderr.strip()

    return json.dumps(response, ensure_ascii=False)


def _validate_port(port: int) -> str | None:
    """Validate port number, return error message or None if valid."""
    if not isinstance(port, int) or port < 1024 or port > 65535:
        return f"Port must be an integer between 1024 and 65535, got {port}"
    return None


def start_server(port: int = 8765) -> str:
    """Start the web UI server in the background."""
    if err := _validate_port(port):
        return json.dumps({"error": err})
    script = BASE / "scripts" / "serve.py"
    if not script.exists():
        return json.dumps({"error": "scripts/serve.py not found"})

    proc = subprocess.Popen(
        ["python3", str(script), "--port", str(port)],
        cwd=str(BASE),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

    return json.dumps({
        "success": True,
        "url": f"http://localhost:{port}",
        "pid": proc.pid,
        "message": f"Web UI started at http://localhost:{port} (PID {proc.pid})",
    })


def start_mcp_server(port: int = 3100) -> str:
    """Start the KG MCP server in HTTP/SSE mode in the background."""
    if err := _validate_port(port):
        return json.dumps({"error": err})
    script = BASE / "mcp-knowledge" / "server.py"
    if not script.exists():
        return json.dumps({"error": "mcp-knowledge/server.py not found"})

    log_file = BASE / "mcp-knowledge.log"
    log_fh = open(str(log_file), "a")
    try:
        proc = subprocess.Popen(
            ["python3", str(script), "--http", "--port", str(port)],
            cwd=str(BASE),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    finally:
        log_fh.close()  # subprocess inherits the FD independently

    return json.dumps({
        "success": True,
        "url": f"http://localhost:{port}",
        "sse_endpoint": f"http://localhost:{port}/sse",
        "health_check": f"http://localhost:{port}/health",
        "pid": proc.pid,
        "log": str(log_file),
        "message": f"MCP server started at http://localhost:{port} (PID {proc.pid})",
    })


def clear_data() -> str:
    """Delete all documents, extractions, and graph data."""
    dirs = {
        "documents": BASE / "data" / "documents",
        "extractions": BASE / "data" / "extractions",
        "graph": BASE / "data" / "graph",
    }

    deleted = {}
    for name, d in dirs.items():
        count = 0
        if d.exists():
            for f in d.iterdir():
                if f.is_file():
                    f.unlink()
                    count += 1
        deleted[name] = count

    # Also remove manifest
    manifest = BASE / "data" / "documents" / ".manifest.json"
    if manifest.exists():
        manifest.unlink()

    # Also remove SQLite DB and WAL/SHM files
    for suffix in ["kg.db", "kg.db-wal", "kg.db-shm"]:
        db_file = BASE / "data" / "graph" / suffix
        if db_file.exists():
            db_file.unlink()

    return json.dumps({
        "success": True,
        "deleted": deleted,
        "total_files": sum(deleted.values()),
    })


# ── MCP Protocol ─────────────────────────────────────────────

TOOLS = [
    {
        "name": "list_skills",
        "description": "List all enabled skills (filtered by active profile). Use this to discover what the knowledge graph system can do.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_skill",
        "description": "Get detailed instructions for a skill. Returns markdown instructions that the AI should follow step-by-step. Use list_skills first to see available skills.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Skill name (e.g. 'zy-research', 'zy-extract', 'zy-compare', 'zy-pipeline', 'zy-ingest:url', 'zy-gemini:ask')",
                },
                "arguments": {
                    "type": "string",
                    "description": "Arguments to substitute into the skill instructions (replaces $ARGUMENTS)",
                    "default": "",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "ingest",
        "description": "Ingest a source into the knowledge base. Supports: url (web page), file (local text), github (repo), video (YouTube via Gemini), pdf (via Gemini), image (via Gemini). Use pre_extract=true for video/pdf/image to also extract KG as JSON (0 Claude tokens).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "description": "Source type: url, file, github, video, pdf, image",
                    "enum": ["url", "file", "github", "video", "pdf", "image"],
                },
                "source": {
                    "type": "string",
                    "description": "Source location — URL, file path, or GitHub owner/repo",
                },
                "pre_extract": {
                    "type": "boolean",
                    "description": "If true, Gemini also extracts KG as JSON (only for video/pdf/image). Saves Claude tokens.",
                    "default": False,
                },
            },
            "required": ["type", "source"],
        },
    },
    {
        "name": "build_graph",
        "description": "Merge all extraction JSONs into a unified knowledge graph. Run this after extracting entities from documents.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "start_server",
        "description": "Start the web UI server for knowledge graph visualization. Opens at http://localhost:8765 by default.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "port": {
                    "type": "integer",
                    "description": "Port number (default: 8765)",
                    "default": 8765,
                },
            },
        },
    },
    {
        "name": "start_mcp_server",
        "description": "Start the KG MCP server in HTTP/SSE mode for remote AI tool access. Opens at http://localhost:3100 by default.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "port": {
                    "type": "integer",
                    "description": "Port number (default: 3100)",
                    "default": 3100,
                },
            },
        },
    },
    {
        "name": "clear_data",
        "description": "Delete all knowledge graph data — documents, extractions, and graph files. Use with caution.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    # ── v2.0 Management Tools ──
    {
        "name": "install_skill",
        "description": "Install a skill from a local .md file, local directory, or git repo URL. Examples: install_skill('./my-skill.md'), install_skill('github.com/user/skill-pack')",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    "description": "Source: local .md file path, local directory, or git URL (github.com/user/repo)",
                },
            },
            "required": ["source"],
        },
    },
    {
        "name": "uninstall_skill",
        "description": "Remove a custom or external skill. Built-in skills cannot be uninstalled (use disable_skill instead).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Skill name to uninstall",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "enable_skill",
        "description": "Enable a disabled skill so it appears in list_skills.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Skill name to enable",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "disable_skill",
        "description": "Disable a skill so it no longer appears in list_skills.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Skill name to disable",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "set_profile",
        "description": "Switch skill profile. Profiles: minimal (8 core skills), standard (17 skills, default), full (all skills), custom (user-defined).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Profile name: minimal, standard, full, or custom",
                    "enum": ["minimal", "standard", "full", "custom"],
                },
            },
            "required": ["name"],
        },
    },
]


def handle_request(req):
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}

    method = req.get("method")
    params = req.get("params", {})
    if not isinstance(params, dict):
        params = {}
    req_id = req.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "zynapse-kg-skills", "version": "2.0.0"},
            },
        }
    elif method == "notifications/initialized":
        return None

    # Notifications (no id) must not get a response per JSON-RPC spec
    if req_id is None:
        return None

    elif method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    elif method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {})
        if not isinstance(args, dict):
            args = {}

        # Validate required parameters before dispatch
        _required_params = {
            "get_skill": ["name"],
            "ingest": ["type", "source"],
            "install_skill": ["source"],
            "uninstall_skill": ["name"],
            "enable_skill": ["name"],
            "disable_skill": ["name"],
            "set_profile": ["name"],
        }
        if tool_name in _required_params:
            for p in _required_params[tool_name]:
                if p not in args:
                    return {
                        "jsonrpc": "2.0", "id": req_id,
                        "result": {"content": [{"type": "text",
                                    "text": json.dumps({"error": f"Missing required parameter: {p}"})}],
                                   "isError": True},
                    }

        try:
            dispatch = {
                "list_skills": lambda: list_skills(),
                "get_skill": lambda: get_skill(args["name"], args.get("arguments", "")),
                "ingest": lambda: ingest(args["type"], args["source"], args.get("pre_extract", False)),
                "build_graph": lambda: build_graph(),
                "start_server": lambda: start_server(args.get("port", 8765)),
                "start_mcp_server": lambda: start_mcp_server(args.get("port", 3100)),
                "clear_data": lambda: clear_data(),
                "install_skill": lambda: install_skill(args["source"]),
                "uninstall_skill": lambda: uninstall_skill(args["name"]),
                "enable_skill": lambda: enable_skill(args["name"]),
                "disable_skill": lambda: disable_skill(args["name"]),
                "set_profile": lambda: set_profile(args["name"]),
            }
            result = dispatch.get(tool_name, lambda: json.dumps({"error": f"Unknown tool: {tool_name}"}))()
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"content": [{"type": "text", "text": result}]},
            }
        except Exception as e:
            import sys as _sys
            print(f"Tool error: {e}", file=_sys.stderr)
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"content": [{"type": "text", "text": "Internal error processing request"}], "isError": True},
            }

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Not found: {method}"}}


def main():
    registry = _load_registry()
    skills = _discover_skills()
    all_skills = _discover_all_skills()
    profile = registry.get("active_profile", "standard")

    sys.stderr.write("Zynapse-KG Skills Server v2.0\n")
    sys.stderr.write(f"   Profile: {profile}\n")
    sys.stderr.write(f"   Skills:  {len(skills)}/{len(all_skills)} enabled\n")
    sys.stderr.write(f"   Tools:   {len(TOOLS)}\n")
    sys.stderr.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            err_resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()
            continue
        try:
            response = handle_request(req)
            if response:
                sys.stdout.write(json.dumps(response) + "\n")
                sys.stdout.flush()
        except Exception as e:
            sys.stderr.write(f"Error: {e}\n")
            sys.stderr.flush()
            try:
                err_id = req.get("id") if isinstance(req, dict) else None
                err_resp = {"jsonrpc": "2.0", "id": err_id, "error": {"code": -32603, "message": "Internal error"}}
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()
            except Exception:
                pass


if __name__ == "__main__":
    main()
