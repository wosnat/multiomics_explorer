# kg_release_info

## What it does

KG release identity (version, built_at, node counts) plus a compatibility verdict against this explorer build.

Use as the first call of a session; for the graph shape use `kg_schema`, for live vocabulary values `list_filter_values`.
Filters: none.
Returns: verdict, explorer_version, kg (incl. *_excluded_targets: why a transport answer is empty), data_sources (version + DOIs per source database, keyed like contributing_sources), asserts, summary. `warn` from a vocabulary-hash miss only stales quoted value lists; from a version or label miss, calls can fail.
docs://tools/kg_release_info.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|

## Response format

### Envelope

```expected-keys
verdict, explorer_version, kg, data_sources, asserts, summary, warnings
```

- **verdict** (string ('ok', 'warn', 'unknown')): 'ok' = explorer satisfies mcp_min_version and every assert passes. 'warn' = ≥1 assert failed (see `asserts`); a vocabulary-hash miss alone only stales quoted value lists. 'unknown' = no release metadata (wrong DB or older build).
- **explorer_version** (string): Installed multiomics-explorer version (PEP 440 form, e.g. '0.1.0a1').
- **kg** (KGIdentity): The KG's self-declared release identity.
- **data_sources** (list[DataSourceInfo]): One entry per source database the KG was built from, with version and DOIs to cite (e.g. source='kegg'); join on `source`. [] when the KG has no DataSource nodes.
- **asserts** (list[KGAssert]): Every assertion evaluated, pass + fail. Filter `passed=False` for the failure list.
- **summary** (string): One-line human-readable verdict.
- **warnings** (list[string]): Always [] (failed checks are in `asserts` + `verdict`) — the field exists for envelope-shape parity with the other tools.

### Assert kinds

Each `asserts[]` entry belongs to one of six families (`kind`):
`schema_info_prop` — the named `Schema_info` property is present and
non-null on the live KG; `node_label` — the named node label exists
in `db.labels()`; `relationship_type` — the named relationship type
exists in `db.relationshipTypes()`; `nonzero_count` — the named
`Schema_info` count property is a positive int; `version_compat` —
the installed explorer version satisfies `KG.mcp_min_version` under
PEP 440; `controlled_vocabularies_hash` — the live
`Schema_info.controlled_vocabularies_hash` equals the hash this
explorer was built against (a miss yields `warn`, never worse).


## Few-shot examples

### Example 1: First call in a new session (illustrative — not a live response)

```example-call
kg_release_info()
```

*Version strings, hashes and counts below are placeholders for the shape — every field is read live from Schema_info and changes with each KG / explorer release.*

```example-response
{"verdict": "ok", "explorer_version": "0.1.0a5", "kg": {"version": "0.1.0-alpha.7", "mcp_min_version": "0.1.0a5", "deployment_role": "local-dev", "controlled_vocabularies_hash": "sha256:6170...e0ae", "gene_count": 127458, "organism_count": 48, "experiment_count": 209, "paper_count": 49}, "asserts": [{"name": "node_label:Gene", "kind": "node_label", "passed": true, "detail": null}, "...15 more entries...", {"name": "controlled_vocabularies_hash", "kind": "controlled_vocabularies_hash", "passed": true, "expected": "sha256:6170...e0ae", "actual": "sha256:6170...e0ae", "detail": null}], "summary": "OK: explorer 0.1.0a5 satisfies KG mcp_min_version 0.1.0a5; 17/17 schema asserts pass."}

# kg.deployment_role is the KG's self-declared environment ('local-dev' |
# 'staging' | 'production'), stamped at build time. null on legacy KGs
# built before the property existed — treat null as unknown.
```

### Example 2: Vocabulary set differs from the pinned one (controlled_vocabularies_hash assert fails, verdict warn) (illustrative — not a live response)

```example-call
kg_release_info()
```

*A warn verdict cannot be reproduced against a matching KG — this shows the shape you get after a KG rebuild changes the vocabulary set.*

```example-response
# The KG stamps Schema_info.controlled_vocabularies_hash — a sha256 over
# every ControlledVocabulary entry's {id, value_type, closed, values,
# sparse, expected_empty, exhaustive, min_value, max_value,
# signal_count, signals}. `description` is excluded, so doc-only
# vocabulary edits do not change it. The explorer pins the hash of the
# KG it was built against; the controlled_vocabularies_hash assert compares the two.
{"verdict": "warn", "kg": {"controlled_vocabularies_hash": "sha256:e81d...efd4", "...": "..."}, "asserts": ["...16 schema asserts, all passed...", {"name": "controlled_vocabularies_hash", "kind": "controlled_vocabularies_hash", "passed": false, "expected": "sha256:6170...e0ae", "actual": "sha256:e81d...efd4", "detail": "Schema_info.controlled_vocabularies_hash is sha256:e81d...efd4, explorer was built against sha256:6170...e0ae."}], "summary": "WARN: ... Vocabulary set differs from the one this explorer was built against — filters still validate live and list_filter_values reads live, but docs://ontologies/{key} pages and parameter descriptions may list stale values."}

# What this warn means in practice: nothing is broken. Every filter
# value is validated against the live KG at call time and
# list_filter_values reads the live ControlledVocabulary nodes, so
# calls keep working. What may be stale is the DOCUMENTATION — the
# value lists quoted in docs://ontologies/{key} pages and in parameter
# descriptions were rendered from the pinned vocabulary. When in doubt,
# trust list_filter_values(filter_type=...) over any quoted list.
# A KG built before the vocabulary contract has no hash at all; that
# also fails this bucket (detail "KG predates the vocabulary contract")
# and is likewise only a warn.
```

### Example 3: Diagnose a warn verdict

```
Step 1: kg_release_info()
        → check verdict field; if "warn", inspect the asserts list

Step 2: filter for failed asserts
        failures = [a for a in report["asserts"] if not a["passed"]]

Step 3: read each failure's detail string
        Common causes: KG upgraded but explorer is older (version_compat fails);
        connected to a non-KG Neo4j database (most node-label asserts fail);
        KG rebuilt with a changed vocabulary set (controlled_vocabularies_hash
        fails — docs may quote stale values, calls are unaffected).
```

## Chaining patterns

```
kg_release_info → kg_schema (verify compat, then introspect schema)
kg_release_info → any analysis tool (if verdict != 'ok', surface warning before running real analysis)
kg_release_info (controlled_vocabularies_hash assert failed) → list_filter_values(filter_type=...) for the live value set instead of any quoted list
kg_release_info → kg.go_transport_excluded_targets / kg.tcdb_substrate_excluded_targets → read before interpreting an empty `go_transport` / `transport` answer from genes_by_metabolite / metabolites_by_gene
gene_overview / gene_details (contributing_sources) or gene_ontology_terms(verbose=True) (row sources) → kg_release_info().data_sources — version, DOIs and reference text to cite for each source the results came from
ontology-based result (genes_by_ontology, pathway_enrichment, …) → docs://analysis/annotation_evidence (which sources define the terms and which put genes on them) → kg_release_info().data_sources
```

## Common mistakes

```mistake
Calling kg_release_info on every tool invocation
```

```correction
The check runs once at MCP server startup and caches the result. One call per session is enough — calling it 100 times returns the same answer 100 times.
```

```mistake
Expecting kg_release_info to catch ontology-label mismatches (KeggTerm, EcTerm, TcdbFamily, etc.)
```

```correction
Only the load-bearing core labels are asserted (Gene, Experiment, OrthologGroup, Publication, Schema_info). Ontology-specific labels are not asserted — they fail gracefully at query time. If verdict='ok', an error from an ontology tool is not explained by this check — report it.
```

```mistake
Treating a failed controlled_vocabularies_hash assert as a broken KG and refusing to run analyses
```

```correction
It is a warn, never worse. The hash covers the vocabulary VALUE SETS (ids, values, closed/sparse flags, score signals) — not descriptions. A mismatch means the docs://ontologies/{key} pages and parameter descriptions may list stale values; filters still validate live and list_filter_values reads live. Keep working; prefer list_filter_values over any quoted value list.
```

- `kg.controlled_vocabularies_hash` is passed through from Schema_info like every other identity field; it is null on KGs built before the vocabulary contract existed, and the controlled_vocabularies_hash assert then fails with detail 'KG predates the vocabulary contract' (still a warn).

- Verdict `unknown` means the check could not be evaluated at all — no `Schema_info` node in the KG (a build without release metadata, or the wrong database). Treat quoted value lists the same way as under `warn`. On any non-`ok` verdict the tool also emits a `ctx.warning` so the MCP client surfaces it.

- `kg.go_transport_excluded_targets` lists the canonical ids deliberately removed from the GO transport route (coupling ions H+ and Na+, upper-level ChEBI classes such as ion and chemical entity). `kg.tcdb_substrate_excluded_targets` does the same for the TCDB substrate route and is a superset (it adds placeholders such as molecule, cation, anion), so Na+/H+ antiporters carry no metabolite rows. An empty answer for these ids is curation, not biology; only KEGG rows can still answer. Like the other identity fields both are passed through from Schema_info and are null on a build that does not stamp them.

```mistake
Citing a source database by name only, or by a version guessed from memory
```

```correction
Look the source up in `data_sources` (its `source` key is the same value as `contributing_sources` and the verbose row `sources`) and cite its `citations` (reference text, one per DOI) with its `version`. An ontology key (`ec`, `tcdb`) is not a source key: docs://analysis/annotation_evidence maps each ontology to its sources. KEGG's `version` is its release dates (as `kg.kegg_release`); where `version` is null, cite the KG release (`kg.version`) and its `built_at` as the retrieval point.
```

## Package import equivalent

```python
from multiomics_explorer import kg_release_info

result = kg_release_info()
# returns dict with keys: verdict, explorer_version, kg, data_sources, asserts, summary, warnings
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
