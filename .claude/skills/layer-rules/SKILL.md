---
name: layer-rules
description: Architecture layer conventions for multiomics_explorer. Apply when writing or reviewing code in kg/, api/, or mcp_server/, or when updating skills.
argument-hint: "[optional: layer name like 'queries_lib', 'api', 'tools', or 'skills']"
---

# Layer rules

See [layer boundaries](references/layer-boundaries.md) for full details.

## Quick reference

| Layer | File | Returns | Must NOT |
|---|---|---|---|
| 1. Query builders | `kg/queries_lib.py` | `tuple[str, dict]` | Execute queries, format output, import from api/ or mcp_server/ |
| 2. API functions | `api/functions.py` | `dict` (summary fields + `results` list) | Format JSON, import from mcp_server/ |
| 3. MCP wrappers | `mcp_server/tools.py` | Pydantic model (same shape as api/ dict) | Call queries_lib directly, compute response fields (api/ owns that), return error strings (use ToolError) |
| 4. Skills | `skills/*/references/tools/*.md` | Markdown (auto-generated from Pydantic + YAML) | Contain stale examples, disagree with tool behavior |

## Layer 1: `kg/queries_lib.py`

Pure Cypher builders. `def build_{name}(*, ...) -> tuple[str, dict]`.
Keyword-only args. `$param` placeholders. `AS snake_case` aliases.
`verbose` param controls RETURN columns. APOC available — use
`apoc.coll.frequencies()` for breakdowns, `apoc.map.*` for dynamic
result construction, `apoc.convert.fromJsonMap` for JSON properties.
No execution, no formatting, no imports from upper layers.

## Layer 2: `api/functions.py`

Build + execute. Assembles the **complete response dict**: summary
fields + `results` + `returned` + `truncated` + `not_found` (for
batch tools). MCP just wraps it — no field computation in MCP.
Accepts `summary`, `verbose`, `limit`, `conn` params.
Validates inputs (raises `ValueError`). Handles Lucene retry.
Re-exported from `multiomics_explorer/__init__.py`.

## Layer 3: `mcp_server/tools.py`

Thin wrapper — calls api/, validates via `Response(**data)`.
Same params as api/ (minus `conn`, plus `ctx`). Adds default `limit`
(small, e.g. 5). `async def` with `await ctx.info/warning/error()`.
Pydantic response models validate the payload; `register_tools` passes
`output_schema=None` for every tool (the model never sees outputSchema —
the docstring's "Returns" slot + docs://tools/{name} carry the shape).
Tool docstrings + every `Field(description=...)` are agent-outfacing
— follow the 9 outfacing-doc rules (see [layer boundaries](references/layer-boundaries.md)
and [readability-pass spec](../../../docs/superpowers/specs/2026-05-07-mcp-docs-readability-pass-design.md)).
Inline `# ...` Python comments are not.

Parameter names (tests/unit/test_param_naming_rules.py enforces):
R1 ranges are `min_x` / `max_x`; R2 vocabulary filters use the KG property
name typed `list[str]` (`treatment_type`, `background_factors`, `growth_phases`,
`omics_type`; `compartment` is single-valued and stays `str`); R3 ID batches
are plural (`locus_tags`, `publication_dois`); R4 a filter is named after the
row field it filters (`metric_bucket`, `flag_value`). Shared params come from
`mcp_server/params.py` — never re-describe `organism`, `limit`, `summary`,
trust filters etc. inline. Python-API renames keep the old keyword one
release behind a `DeprecationWarning` shim, removed at the next breaking
release (the alpha.5 shim module `api/_compat.py` was removed this way);
MCP schemas never carry aliases.

## Layer 4: Skills (MCP resources)

Per-tool about content auto-generated from Pydantic models + input
YAML (`inputs/tools/{name}.yaml`) via `scripts/build_about_content.py`.
Served at `docs://tools/{tool-name}`. Update YAML when tool behavior
changes, then rebuild — the generator writes directly to the skills
tree. **Never hand-edit rendered md.** YAML examples / mistakes /
chaining follow the same 9 outfacing-doc rules as Layer 3. After regen,
run `uv run python scripts/build_about_content.py --lint {tool_name}`.

**Example responses are not hand-typed.** Write the `call:` (real IDs —
verify live), then `uv run python scripts/refresh_examples.py --write {tool}`
fills the `response:` block from the live KG; `--check` reports drift
(`tests/integration/test_about_examples.py::test_example_response_values_match_live`
fails on it). Mark an example `illustrative: true` (+ `note:`) only when its
point cannot be reproduced live (a `warn` verdict, a tool bug).
Responses are capped (3 rows / 3 list entries / 6 dict keys, empty
fields folded); when the note is about an envelope key the cap would
hide, list it under `keep: [key, ...]` on the example. A note must only
point at what the shown response contains.

**Prose may not restate machine-known facts.** Vocabulary values
(`treatment_type`, `background_factors`, `compartment`, …) are quoted at most
once and pointed at `list_filter_values`; `tests/unit/test_docs_lint.py`
checks every quoted value against `inputs/lint/vocab_snapshot.yaml`. A KG
number quoted in prose (a percentage, a count) needs an entry in
`inputs/lint/kg_claims.yaml` with the file in `used_in` and the phrasing in
`quoted` (`--lint` checks each `used_in` file contains one; evaluated live by
`tests/integration/test_docs_kg_claims.py`). The same register holds
**behavioural** claims — a sentence like "`informative_only` drops the KEGG
global maps" or "eggNOG-only edges read `family_inferred`" gets a boolean /
count claim (`expect: {flagged: 13}`), so a KG rebuild that flips the
behaviour fails the test and names the prose to rewrite. Every `docs://`
link must resolve. Backtick-quoted snake_case identifiers must be real params /
fields / vocab values (`--lint`); intentional exceptions go in
`inputs/lint/identifier_allowlist.yaml` with a reason.

**Rename cascade.** When a field / param / envelope key / tool is removed or
renamed, add the old identifier to `inputs/lint/stale_identifiers.yaml` in the
same PR (pattern + reason + replacement, `allow_in` for rename pointers) — the
lint scans docs, YAML, `tools.py`, CLAUDE.md and examples so the prose sweep
can't be skipped. CLAUDE.md tool-table rows stay routing one-liners (≤ 700
chars, no `§` refs, no config internals, no changelog phrasing).

## Cross-layer: empty-data-layer safety

The KG holds entities that exist genomically but lack a data layer —
genome-only / metabolomics-only organisms (no expression), genes with no
DE / orthologs / chemistry / DMs, coordinate-less genes. Every tool must
return a well-formed **empty** envelope for these — never crash, never mislead:

- **Layer 1 (builders):** summary/stat queries must aggregate
  (`count` / `collect` / `apoc.coll.frequencies`) so they return exactly one
  row even on empty input — never a bare per-row projection that a Layer-2
  `[0]` would index into. When a projected value feeds a **non-nullable**
  Pydantic field, filter nulls in the builder
  (`[x IN collect({...}) WHERE x.field IS NOT NULL]`) — a synthetic null (e.g.
  from `UNWIND CASE WHEN size(xs)>0 THEN xs ELSE [null] END`) crashes model
  construction at Layer 3.
- **Layer 2 (api):** index query results empty-safe (`rows[0] if rows else {}`);
  default counts to `0`, lists to `[]`. Entity/organism resolvers gate on
  *genomic* presence (e.g. `OrganismTaxon.gene_count > 0`), never on
  *expression* (`Experiment`) data — gating genomic lookups on expression made
  genome-only strains unresolvable.
- **Layer 3 (wrappers):** an empty data layer is a normal result
  (`total_matching=0`, `results=[]`), not a `ToolError`.

Enforced by the corner-case harness (`tests/integration/edge_cases/` +
`test_edge_case_contracts.py`): every tool has degenerate-input scenarios
checked against structural invariants, with a coverage gate. See the `testing`
skill and the `add-or-update-tool` skill (Stage 1) for how to add scenarios.

## Analysis utilities (`analysis/expression.py`)

Compose API results into DataFrames. Reference docs live in
`skills/multiomics-kg-guide/references/analysis/`. When function
signatures, return shapes, or behavior change → update corresponding
reference doc. Served at `docs://analysis/{name}`.

**Warnings travel with every result.** API envelopes always carry
`warnings: list[str]` (`[]` when clean). A utility that returns something
other than the envelope dict must carry them on too, never drop them:
DataFrames set `df.attrs["warnings"]` (`response_matrix` also sets
`df.attrs["not_found"]`, the dropped input locus tags), result objects
expose a `.warnings` property (`EnrichmentResult`), and dicts of frames
add a `"warnings"` key (`gene_set_compare`). Set them on the
empty-result path as well. Document them in the analysis md and in
`guide/python_api.md`.
