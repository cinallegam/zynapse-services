---
description: Use Gemini CLI to read a PDF and save text extraction for KG
argument-hint: <file.pdf>
---

Use Gemini CLI to read and analyze the PDF at `$ARGUMENTS`.

Steps:
1. Verify the file exists: `$ARGUMENTS`
2. Run: `./scripts/gemini.sh pdf $ARGUMENTS`
3. Report output filename and size
4. Suggest: "Run `/zy-extract` to build the knowledge graph"
