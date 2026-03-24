---
description: Deep analysis of a cloned GitHub repo — Claude reads code directly for rich KG
argument-hint: "[owner/repo or repo-name]"
---

Perform deep code analysis on a cloned repository for knowledge graph extraction.

If `$ARGUMENTS` is provided, analyze that specific repo in `data/repos/`. Otherwise analyze the most recently cloned repo.

## Workflow

1. **Find repo**: Look in `data/repos/` for the specified or most recent repo
2. **Analyze in passes** — read the code yourself and extract:

### Pass 1: Architecture (from structure + README)
Extract high-level entities:
- Project purpose and domain
- Architecture patterns (MVC, Clean Architecture, Hexagonal, etc.)
- Major modules/packages and their responsibilities
- External dependencies and what they're used for
- API surface (endpoints, CLI commands, exported functions)

### Pass 2: Code Entities (from source files)
Read key source files and extract:
- **Types**: structs, interfaces, classes, enums with descriptions
- **Functions**: important public functions/methods with their purpose
- **Packages**: modules/packages with their role in the system
- **Patterns**: design patterns used (Factory, Observer, Middleware, etc.)
- **Protocols**: communication patterns (HTTP, gRPC, WebSocket, etc.)

### Pass 3: Relationships
Map how entities connect:
- `Package A` **imports** `Package B`
- `Type X` **implements** `Interface Y`
- `Function F` **returns** `Type T`
- `Handler H` **uses** `Service S`
- `Module M` **depends_on** `External Library L`
- `Endpoint E` **calls** `Function F`
- `Middleware MW` **wraps** `Handler H`
- `Config C` **configures** `Service S`

### Pass 4: Domain Knowledge
Extract domain-specific knowledge:
- Business rules and constraints
- Configuration options and their effects
- Error handling patterns
- Security patterns (auth, validation, etc.)
- Performance considerations mentioned in code/comments

3. **Save extraction**: Write to `data/extractions/<repo-name>__deep.json`
4. **Build graph**: Run `python3 scripts/build_graph.py`
5. **Report**: Show entity/relationship counts with breakdown by type

## Output Format

Same as standard extraction but with code-specific entity types:

```json
{
  "source": "owner/repo (deep analysis)",
  "extracted_at": "...",
  "entities": [
    {"name": "chi.Router", "type": "Interface", "description": "Core router interface defining route registration and middleware chaining"},
    {"name": "middleware.Logger", "type": "Function", "description": "HTTP middleware that logs request method, path, and response time"},
    {"name": "Clean Architecture", "type": "Pattern", "description": "Separates business logic from delivery mechanisms using dependency inversion"}
  ],
  "relationships": [
    {"source": "chi.Mux", "target": "chi.Router", "relation": "implements", "description": "Mux is the concrete implementation of the Router interface"},
    {"source": "middleware.Logger", "target": "chi.Mux", "relation": "wraps", "description": "Logger middleware wraps the mux to log all incoming requests"}
  ]
}
```

## Additional Entity Types for Code

| Type | Examples |
|------|----------|
| Interface | Go interface, TS interface, Java interface, Python ABC |
| Struct | Go struct, Rust struct, C# class |
| Endpoint | REST endpoint, GraphQL query, RPC method |
| Middleware | HTTP middleware, interceptor, decorator |
| Config | Configuration struct, env vars, feature flags |
| Error | Custom error types, error codes |
| Migration | Database migration, schema change |
| Test | Test suite, test pattern, benchmark |

## Additional Relationship Types for Code

| Relation | Meaning |
|----------|---------|
| imports | Package imports another package |
| implements | Type implements interface |
| embeds | Type embeds another type (Go) |
| returns | Function returns type |
| wraps | Middleware wraps handler |
| configures | Config configures service |
| migrates | Migration modifies schema |
| validates | Validator checks input |
| serializes | Encoder/decoder handles type |
