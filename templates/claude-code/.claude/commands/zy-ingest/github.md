---
description: Clone a GitHub repo and prepare documents for KG extraction
argument-hint: <repo-url-or-owner/repo> [branch]
---

Clone a GitHub repository and prepare it for knowledge graph extraction.

Run: `./scripts/github_ingest.sh $ARGUMENTS`

This will:
1. Clone the repo (shallow, single branch) into `data/repos/`
2. Generate 3 types of documents in `data/documents/`:
   - `*__overview.txt` — README, license, changelog
   - `*__structure.txt` — file tree, dependencies, configs, CI/CD
   - `*__code_*.txt` — key source files (entry points, core modules, types)

Accepts multiple formats:
- `https://github.com/owner/repo`
- `owner/repo` (shorthand)
- Optional branch: `owner/repo main`

After completion, suggest: "Run `/zy-extract` to build the knowledge graph"
