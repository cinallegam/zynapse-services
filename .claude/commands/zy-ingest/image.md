---
description: Use Gemini CLI to describe an image/diagram and save for KG extraction
argument-hint: <file.png>
---

Use Gemini CLI to analyze the image at `$ARGUMENTS`.

Steps:
1. Verify the file exists: `$ARGUMENTS`
2. Run: `./scripts/gemini.sh image $ARGUMENTS`
3. Report output filename and size
4. Suggest: "Run `/zy-extract` to build the knowledge graph"
