# Using the Python API

The `multiomics_explorer` package exposes the same 45 tools available
via MCP, plus a handful of analysis utilities, as ordinary Python
functions. Use the package when you need bulk extraction, multi-step
pipelines, custom plotting, or DataFrame workflows. Use MCP when you
need reasoning, interactive exploration, or single-question slices.

**Domain-specific deep references** (read these for methodology + worked
code beyond what this guide covers):

- `docs://analysis/enrichment` — the three enrichment tools (pathway,
  gene-set, cluster), `EnrichmentResult`, background and BH-family
  semantics, `informative_only` rationale, custom TERM2GENE.
- `docs://analysis/metabolites` — chemistry layer (metabolism, transport —
  TCDB and GO routes, metabolomics) with a track-by-track decision tree.
- `docs://analysis/transport` — the three gene↔compound routes (KEGG
  metabolism, TCDB and GO transport) side by side: biases, agreement, what an empty answer means.
- `docs://analysis/derived_metrics` — DerivedMetric family (numeric /
  boolean / categorical drill-downs, rankable / has_p_value gating).
- `docs://analysis/expression` — the DE-family tools plus `response_matrix`
  / `gene_set_compare` for cross-experiment matrix views.

**Runnable example scripts** (`uv run python examples/<file>`):

- `docs://examples/pathway_enrichment.py` — `EnrichmentResult` accessors,
  custom term2gene, `informative_only` side-by-side comparison.
- `docs://examples/metabolites.py` — 7 worked metabolite scenarios.
- `docs://examples/annotation_evidence.py` — annotation-trust filters,
  rank-vs-filter, MEROPS `call_class`, InterPro enrichment (4 scenarios).
- `docs://examples/ontology_terms.py` — browse, multi-ontology search, term
  details, bridge walk (4 scenarios).

**Other guides:**

- `docs://guide/start_here` — tool-selection map (which tool for which question).
- `docs://guide/concepts` — node and edge meanings, evidence layers, cross-cutting axes.
- `docs://guide/conventions` — `not_found`, tested-absent rows, filter
  semantics, pagination, TCDB direct vs family transport rows,
  AQ / informative_only defaults.
- `docs://analysis/annotation_evidence` — annotation-trust surface
  (per-ontology trust profile, rank-vs-filter rule).
- `docs://ontologies/index` — per-ontology reference pages.

---

## When to use Python vs MCP

| Use case | Surface |
|---|---|
| "What does gene X do?" — single question | MCP |
| "Pick the right ontology level for enrichment" — exploratory recon | MCP |
| "Run enrichment on 12 experiments and write a CSV" | Python |
| "Build a gene × treatment response matrix and plot a heatmap" | Python |
| "Need all matching rows without pagination" | Python |
| "Need the `EnrichmentResult` accessors (`.explain()`, `.overlap_genes()`)" | Python |
| "Reuse a Neo4j connection across many calls" | Python |
| "One-off DataFrame for a CSV export" | Python (`to_dataframe`) |

The two surfaces share signatures (parameter names match) but differ in
**pagination** and **return shape** — see below.

---

## Import topology

The public-facing package surface is **one namespace**:
`multiomics_explorer`. Everything you need is reachable from the top
level.

```python
from multiomics_explorer import (
    # 45 API functions — same names as the MCP tools.
    list_metabolites, gene_overview,
    differential_expression_by_gene, pathway_enrichment,
    discussed_by_publication,  # paper → discussed genes + KEGG pathways

    # Enrichment building blocks (9 names — see docs://analysis/enrichment).
    EnrichmentInputs, EnrichmentResult,
    de_enrichment_inputs, cluster_enrichment_inputs,
    fisher_ora, signed_enrichment_score,
    DEStats, GeneRef, EnrichmentExplanation,

    # Analysis utilities (3 names).
    response_matrix, gene_set_compare, to_dataframe,

    # Connection management — only when sharing a Neo4j driver across calls.
    GraphConnection,
)
```

That's the contract. `multiomics_explorer.__all__` lists every public
name (58 total: 45 API + 9 enrichment + 3 analysis utilities + `GraphConnection`).

Deeper paths (`multiomics_explorer.api`, `multiomics_explorer.analysis`,
`multiomics_explorer.analysis.frames`,
`multiomics_explorer.analysis.enrichment`,
`multiomics_explorer.analysis.expression`,
`multiomics_explorer.kg.connection`) are internal implementation
detail. They are reachable because the public surface re-exports them, but
**don't import from them in user code** — the top-level re-export
contract is what's stable.

---

## Three return shapes

The 45 API functions plus the analysis utilities cluster into three
return types:

### 1. `dict` (default — 42 of 45 API functions)

```python
result = list_metabolites(organism_names=["Prochlorococcus MED4"], elements=["N"])
# {
#   "total_matching": <int>,
#   "top_organisms": [...],
#   "top_metabolite_pathways": [...],
#   "results": [ {...}, {...}, ... ],
#   "not_found": {...},
#   ...
# }
```

The dict shape mirrors the MCP envelope but is **unpaginated** by
default on most functions — with `limit=None` the `results` list
contains every matching row and `total_matching == len(result["results"])`.
A handful keep numeric defaults (`genes_by_metabolite` /
`metabolites_by_gene` 10; `assays_by_metabolite` /
`metabolites_by_quantifies_assay` / `metabolites_by_flags_assay` 5;
`discussed_by_publication` / `ontology_term_details` 50;
`gene_aa_sequence` / `gene_neighbors` 25) — pass `limit=None` explicitly
there for bulk extraction. `returned` and `truncated` are present in the
dict; they only diverge from the full set when a `limit` is in effect.

Parameters declared `list[str]` also accept a single bare string, read
as a one-element list: `list_experiments(omics_type="RNASEQ")` is
`omics_type=["RNASEQ"]`. (The MCP tools are stricter — their schemas
require a JSON array.)

### 2. `EnrichmentResult` (3 API functions — `pathway_enrichment`, `gene_set_enrichment`, `cluster_enrichment` — plus the building block `fisher_ora`)

```python
result = pathway_enrichment(
    organism="MED4", experiment_ids=["exp1"],
    ontology="cyanorak_role", level=1,
)
# EnrichmentResult object with:
#   result.results          ← pandas DataFrame, one row per (cluster × term)
#   result.inputs           ← EnrichmentInputs (gene_sets, background, metadata)
#   result.term2gene        ← DataFrame used for overlap
#   result.params           ← dict of ORA parameters for reproducibility
#   result.kind             ← "pathway", "gene_set" or "cluster"
#   result.warnings         ← list[str], same as to_envelope()["warnings"]
#                             (data-caveat notes etc.; [] when clean)
# Accessors (compute non-trivially):
#   result.explain(cluster, term_id)         → EnrichmentExplanation (Jupyter-rendered)
#   result.overlap_genes(cluster, term_id)   → list[GeneRef]
#   result.background_genes(cluster, term_id)→ list[GeneRef]
#   result.cluster_context(cluster)          → dict
#   result.why_skipped(cluster)              → str | None
#   result.to_compare_cluster_frame()        → clusterProfiler-style DataFrame
#   result.missing_terms()                   → dict[str, list[str]]
#   result.generate_summary()                → aggregate dict
#   result.to_envelope(summary=False, limit=None, offset=0)  → MCP-shaped dict
```

`fisher_ora` returns the same object when called directly with custom
gene sets / TERM2GENE. See `docs://analysis/enrichment` for the
full accessor reference.

### 3. `pandas.DataFrame` (2 analysis utilities: `response_matrix`, `gene_set_compare`)

Both wrap `gene_response_profile` and reshape its result. The profile's
`warnings` travel along: `df.attrs["warnings"]` on `response_matrix`
(plus `df.attrs["not_found"]`), a `"warnings"` key in `gene_set_compare`'s
dict. They are the right entry points when you need a matrix view across treatments
rather than per-gene response stats. Full reference, including the
DE-family tools these utilities build on: `docs://analysis/expression`.

---

## Result → pandas DataFrame

`to_dataframe(result)` is the single entry point (the result's `warnings`
land in `df.attrs["warnings"]`). It auto-dispatches
based on the result shape:

```python
from multiomics_explorer import to_dataframe, genes_by_function

# Most tools — flat one-row-per-result conversion.
df = to_dataframe(genes_by_function(search_text="nitrogen", organism="MED4"))

# gene_response_profile result — auto-unwound to gene × treatment group.
df = to_dataframe(gene_response_profile(locus_tags=["PMM0370"]))

# list_experiments result — auto-unwound to experiment × time point.
df = to_dataframe(list_experiments(organism="MED4"))

# list_clustering_analyses result — auto-unwound to analysis × cluster.
df = to_dataframe(list_clustering_analyses(organism="MED4"))
```

| Input | Output |
|---|---|
| Any tool result with no nested fields | One row per `result["results"]` entry, list columns joined by ` \| `, dict columns inlined as `{col}_{key}` |
| `gene_response_profile()` result | One row per gene × treatment group (`response_summary` unwound) |
| `list_experiments()` result | One row per experiment × time point (`timepoints` unwound; `genes_by_status` inlined at both levels) |
| `list_clustering_analyses()` result | One row per analysis × cluster (`clusters` unwound; verbose adds cluster description columns) |
| `EnrichmentResult` (any) | `result.results` is already a DataFrame — no conversion needed |

### Notes

- Avoid `pd.DataFrame(result["results"])` directly — it doesn't process list/dict columns, so anything non-scalar causes downstream pain.
- `df.attrs["warnings"]` is set on every `to_dataframe` dispatch, including on empty results. pandas does not reliably carry `attrs` through `merge` / `concat` — read them right after the call.
- Unrecognized nested columns (rare) get dropped with a `UserWarning`; the three known nested-content tools auto-dispatch. `list_experiments` verbose `coculture_partners` flattens to `name (role) | …`.

---

## Pagination & bulk extraction

The biggest behavioral difference between MCP and the package is
**pagination**:

- **MCP:** every tool paginates with `limit` (default per tool —
  `docs://guide/conventions` "Pagination") and `offset`. `truncated=true` indicates more rows beyond the page.
- **Package:** the same `limit` / `offset` parameters exist, but
  defaults are wide-open — most tools default to `limit=None`,
  returning every matching row in a single call (the exceptions with
  numeric defaults are listed under "Return shapes" above).

For bulk extraction, use `limit=None` (the default on most package
functions — pass it explicitly on the exceptions) and let the function
return the full set:

```python
from multiomics_explorer import differential_expression_by_gene

# Returns every DE row for the experiment, regardless of count.
result = differential_expression_by_gene(
    organism="MED4",
    experiment_ids=["my_experiment"],
    significant_only=True,
)
# len(result["results"]) == result["total_matching"]
```

If you need MCP-style pagination from Python (e.g. to feed a UI), pass
explicit `limit=` and `offset=` and inspect `truncated`.

### `EnrichmentResult.to_envelope`

Conversion in the other direction — package result → MCP-shaped
paginated dict — is supported on `EnrichmentResult`:

```python
result = pathway_enrichment(organism="MED4", experiment_ids=["exp1"], ...)
mcp_dict = result.to_envelope(limit=20, offset=0)
# Same shape as docs://tools/pathway_enrichment, with truncated/returned set.
```

The MCP tool wrapper calls `.to_envelope()` internally; Python callers
rarely need it.

---

## Connection management

Every API function accepts `conn: GraphConnection | None = None` as a
**keyword-only** argument (`conn=conn`; passing it positionally raises
`TypeError`), including `kg_release_info()` / `kg_release_info(conn=conn)`.
When `conn=None` (the default), the function creates a fresh
`GraphConnection` per call.

`GraphConnection` is lazy — the underlying Neo4j driver is created on
first use. For one-off scripts the default is fine; the connection
overhead per call is small.

For multi-call workflows (a notebook session, a pipeline that fans
out 50+ tool calls), share a single connection to avoid opening 50+
drivers:

```python
from multiomics_explorer import (
    gene_overview, differential_expression_by_gene, GraphConnection,
)

with GraphConnection() as conn:
    overview = gene_overview(locus_tags=["PMM0001", "PMM0002"], conn=conn)
    de = differential_expression_by_gene(
        organism="MED4",
        locus_tags=[r["locus_tag"] for r in overview["results"]],
        conn=conn,
    )
# Driver closed cleanly on context-manager exit.
```

`GraphConnection()` reads connection settings from `.env` /
environment variables (`NEO4J_URI`, `NEO4J_USERNAME` — or back-compat
alias `NEO4J_USER` — `NEO4J_PASSWORD`, optional `NEO4J_DATABASE`).
Pass an explicit `Settings` object only when overriding programmatically.

---

## Two worked recipes

### Recipe 1: DE → pathway enrichment → CSV

The DE-driven enrichment pipeline in five calls, exposing intermediate
DataFrames. It reproduces `pathway_enrichment(background="table_scope")`;
the tool's default `background="auto"` instead tests significant-only /
filtered tables against the organism's genes (`docs://analysis/enrichment`,
"DE path").

```python
from multiomics_explorer import (
    de_enrichment_inputs, fisher_ora, signed_enrichment_score,
    genes_by_ontology,
)
from multiomics_explorer import to_dataframe

# 1. Build per-cluster gene sets + table_scope backgrounds from DE results.
inputs = de_enrichment_inputs(
    experiment_ids=["my_exp_1", "my_exp_2"],
    organism="MED4",
    direction="both",
    significant_only=True,
)

# 2. Fetch TERM2GENE for the chosen (ontology, level).
term2gene = to_dataframe(
    # no size filter here — fisher_ora applies it per background
    genes_by_ontology(ontology="cyanorak_role", organism="MED4", level=1,
                      min_gene_set_size=1, max_gene_set_size=None)
)

# 3. Run Fisher ORA — returns EnrichmentResult.
result = fisher_ora(inputs, term2gene, min_gene_set_size=5, max_gene_set_size=500)

# 4. Attach direction, compute signed score.
df = result.results.copy()
df["direction"] = df["cluster"].map(lambda c: inputs.cluster_metadata[c]["direction"])
collapsed = signed_enrichment_score(df)

# 5. Export.
collapsed.to_csv("enrichment.csv", index=False)
```

`docs://analysis/enrichment` has the same recipe with full
narrative, plus variants for cluster-membership enrichment, ortholog
groups, and custom gene lists. Runnable: `docs://examples/pathway_enrichment.py`.

### Recipe 2: discovery → drill-down → DataFrame

Standard "explore then materialize" pattern. Use `summary=True` for the
recon pass; drop it for detail; convert to DataFrame for export.

```python
from multiomics_explorer import (
    list_metabolites, genes_by_metabolite, to_dataframe, GraphConnection,
)

with GraphConnection() as conn:
    # Recon — what N-bearing metabolites does MED4 reach?
    summary = list_metabolites(
        organism_names=["Prochlorococcus MED4"],
        elements=["N"],
        summary=True,
        conn=conn,
    )
    # summary["top_metabolite_pathways"], summary["by_evidence_source"], ...

    # Detail — fetch full rows.
    detail = list_metabolites(
        organism_names=["Prochlorococcus MED4"],
        elements=["N"],
        conn=conn,
    )
    df_metabolites = to_dataframe(detail)

    # Drill — gene catalysts/transporters per metabolite.
    metabolite_ids = [r["metabolite_id"] for r in detail["results"][:20]]
    drill = genes_by_metabolite(
        metabolite_ids=metabolite_ids,
        organism="Prochlorococcus MED4",
        limit=None,  # package default is 10 here
        conn=conn,
    )
    df_genes = to_dataframe(drill)
```

For the chemistry-specific worked examples see `docs://examples/metabolites.py`.

---

## Where to go next

- `docs://guide/start_here` — tool-selection map (which tool for which question).
- `docs://guide/concepts` — node types, edge types, what each measurement layer means.
- `docs://guide/conventions` — filter semantics, response shapes, gotchas that apply across tools.
- `docs://analysis/enrichment` — `EnrichmentResult` accessors, custom
  TERM2GENE, background semantics, `informative_only` rationale.
- `docs://analysis/metabolites` — chemistry layer and decision tree.
- `docs://analysis/transport` — routes (KEGG metabolism, TCDB, GO transport) compared.
- `docs://analysis/derived_metrics` — DerivedMetric family in Python.
- `docs://analysis/expression` — DE-family tools, `response_matrix`,
  `gene_set_compare`.
- `docs://analysis/annotation_evidence` — annotation-trust surface.
- `docs://ontologies/index` — per-ontology reference (`docs://ontologies/{key}`).
- `docs://examples/pathway_enrichment.py` — runnable enrichment example.
- `docs://examples/metabolites.py` — runnable metabolites workflow examples (7 scenarios).
- `docs://examples/annotation_evidence.py` — runnable annotation-trust examples (4 scenarios).
- `docs://examples/ontology_terms.py` — runnable term-side examples (4 scenarios).
- Per-tool full docs (`docs://tools/{name}/full`) — every full tool md
  has a "Package import equivalent" section showing the matching
  Python signature, the import statement, and the dict shape returned.
