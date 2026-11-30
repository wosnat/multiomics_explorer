# Spec: `warnings` on the last 5 envelopes (backlog 2d.14)

Mode B (cross-tool small change). No KG change, no new Cypher.

## Purpose

`docs://guide/conventions` promises `warnings: list[str]` on every envelope,
always present, `[]` when clean. 39 of 44 tools comply. Close the gap on:
`resolve_gene`, `search_homolog_groups`, `discussed_by_publication`,
`kg_schema`, `kg_release_info`.

## Behaviour per tool

| Tool | `warnings` content |
|---|---|
| `resolve_gene` | `_organism_zero_match_warning(conn, organism, names=<resolved names>)` — reuses the already-resolved organism list, no extra query. Verified live: `resolve_gene('dnaN', organism='NOTANORG')` returns `total_matching=0` with no signal today. Message: `"organism 'NOTANORG' matched no organism — see list_organisms()"`. Otherwise `[]`. |
| `search_homolog_groups` | Always `[]` (enum params already raise; the Lucene escape retry is silent on `genes_by_function` too — kept consistent). |
| `discussed_by_publication` | Always `[]` (`not_found` / `not_matched` already cover bad DOIs). |
| `kg_schema` | Always `[]` (`not_found_labels` / `not_found_relationship_types` already cover unknown inputs). |
| `kg_release_info` | Always `[]` (failed checks already in `asserts` + `verdict`; also on the `unknown` short-circuit path). |

"Always `[]`" = shape parity, like `metabolites_by_flags_assay.excluded_assays`.

## Layers

- **api/functions.py** — each envelope gains `"warnings"` on every return path
  (summary/`limit=0` early returns, `kg_release_info` unknown path).
  Docstring "Returns dict with keys" lists `warnings`.
- **mcp_server/tools.py** — `warnings: list[str] = Field(default_factory=list, description=...)`
  on `ResolveGeneResponse`, `SearchHomologGroupsResponse`,
  `DiscussedByPublicationResponse`, `KgSchemaResponse`, `KGReleaseInfoResponse`;
  wrappers pass `result.get("warnings", [])`. `kg_release_info` serves a
  lifespan cache — the cached dict must carry the key.
- **queries_lib.py** — no change.
- **inputs/tools/*.yaml** — regen picks up the new envelope key; add a mistake/
  example line only for `resolve_gene` (unmatched organism → read `warnings`).
- **Goldens** — 5 tools' regression goldens gain `warnings: []` (`--force-regen`,
  diff must be that key only). Example responses refreshed via `refresh_examples.py`.

## Tests (RED first)

- Unit api: each of the 5 returns `warnings` (list) on every path; resolve_gene
  unmatched organism → one warning, matched → `[]`.
- Unit wrapper: each response model has `warnings` defaulting to `[]`.
- Edge-case harness: existing scenarios already check envelope shape — add
  `resolve_gene` unmatched-organism scenario if not present.
- Backlog: delete 2d.14 on ship; conventions doc unchanged (already says "always present").
