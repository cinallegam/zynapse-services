#!/usr/bin/env python3
"""
Content hash utility for Zynapse-KG — track file changes to skip redundant ingest/extract.

Usage:
  python3 scripts/hash_util.py check  <filepath> [--source <src>]   # exit 0=new/changed, 1=unchanged
  python3 scripts/hash_util.py update <filepath> [--source <src>]   # force update hash
  python3 scripts/hash_util.py status                               # show manifest

Manifest stored at: data/documents/.manifest.json
Format: {"filename": {"hash": "sha256:...", "source": "...", "ingested_at": "...", "size": N}}
"""

import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "data" / "documents" / ".manifest.json"


def _load_manifest():
    if MANIFEST_PATH.exists():
        try:
            return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_manifest(manifest):
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(dir=str(MANIFEST_PATH.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, str(MANIFEST_PATH))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _hash_file(filepath):
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return f"sha256:{h.hexdigest()}"


def cmd_check(filepath, source=""):
    """Check if file content has changed. Exit 0=new/changed, 1=unchanged."""
    path = Path(filepath)
    if not path.exists():
        print(f"File not found: {filepath}", file=sys.stderr)
        sys.exit(2)

    manifest = _load_manifest()
    filename = path.name
    current_hash = _hash_file(path)

    entry = manifest.get(filename)
    if entry and entry.get("hash") == current_hash:
        # Unchanged
        print(f"unchanged:{filename}")
        sys.exit(1)

    # New or changed — update manifest
    manifest[filename] = {
        "hash": current_hash,
        "source": source or (entry.get("source", "") if entry else ""),
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "size": path.stat().st_size,
    }
    _save_manifest(manifest)
    print(f"updated:{filename}")
    sys.exit(0)


def cmd_update(filepath, source=""):
    """Force update hash in manifest."""
    path = Path(filepath)
    if not path.exists():
        print(f"File not found: {filepath}", file=sys.stderr)
        sys.exit(2)

    manifest = _load_manifest()
    filename = path.name
    current_hash = _hash_file(path)

    manifest[filename] = {
        "hash": current_hash,
        "source": source,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "size": path.stat().st_size,
    }
    _save_manifest(manifest)
    print(f"updated:{filename}")


def cmd_status():
    """Show manifest contents."""
    manifest = _load_manifest()
    if not manifest:
        print("No entries in manifest.")
        return

    print(f"{'FILE':<40} {'SIZE':>8}  {'HASH':>12}  {'SOURCE'}")
    print(f"{'-'*40} {'-'*8}  {'-'*12}  {'-'*30}")
    for filename, entry in sorted(manifest.items()):
        size = entry.get("size", 0)
        short_hash = entry.get("hash", "")[-8:]
        source = entry.get("source", "")
        print(f"{filename:<40} {size:>8}  ...{short_hash}  {source}")
    print(f"\n{len(manifest)} entries")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "check":
        if len(sys.argv) < 3:
            print("Usage: hash_util.py check <filepath> [--source <src>]", file=sys.stderr)
            sys.exit(1)
        filepath = sys.argv[2]
        source = ""
        if "--source" in sys.argv:
            idx = sys.argv.index("--source")
            if idx + 1 < len(sys.argv):
                source = sys.argv[idx + 1]
        cmd_check(filepath, source)

    elif cmd == "update":
        if len(sys.argv) < 3:
            print("Usage: hash_util.py update <filepath> [--source <src>]", file=sys.stderr)
            sys.exit(1)
        filepath = sys.argv[2]
        source = ""
        if "--source" in sys.argv:
            idx = sys.argv.index("--source")
            if idx + 1 < len(sys.argv):
                source = sys.argv[idx + 1]
        cmd_update(filepath, source)

    elif cmd == "status":
        cmd_status()

    else:
        print(f"Unknown command: {cmd}", file=sys.stderr)
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
