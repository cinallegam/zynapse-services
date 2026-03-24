---
description: Full pipeline — ingest any source, extract KG, build graph
argument-hint: <url-or-filepath>
---

Run the full Zynapse-KG pipeline on `$ARGUMENTS`:

1. **Detect source type** from `$ARGUMENTS`:
   - GitHub URL (contains `github.com`) or `owner/repo` format → run `/zy-ingest:github`
   - YouTube URL (contains `youtube.com` or `youtu.be`) → run `/zy-ingest:video`
   - Other URL (starts with `http`) → run `/zy-ingest:url`
   - `.pdf` file → run `/zy-ingest:pdf`
   - `.png`/`.jpg`/`.jpeg`/`.gif`/`.webp` file → run `/zy-ingest:image`
   - Other file → run `/zy-ingest:file`

2. **Extract**: Run the full `/zy-extract` workflow

3. **Build**: Run `python3 scripts/build_graph.py`

4. **Report**: Show entity/relationship counts

5. **Suggest**: "Run `/zy-serve` to view at http://localhost:8765"

For GitHub repos, also suggest: "Run `/zy-analyze` for deeper code analysis"
