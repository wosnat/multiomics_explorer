# cluster_enrichment

## What it does

Over-representation analysis (Fisher + BH) over one clustering analysis in ONE organism — one test per cluster × term.

Use when the gene sets are published clusters, after an `ontology_landscape` check; DE gene sets are `pathway_enrichment`, your own gene sets against DE `gene_set_enrichment`.
Filters: analysis_id, organism, ontology, level / term_ids, tree, background, set / cluster size, trust filters.
Returns: n_significant, by_cluster, by_term, by_background_mode, clusters_tested, clusters_skipped, term_validation; one row = one test.
docs://tools/cluster_enrichment; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| analysis_id | string | — | Clustering analysis ID. Get from list_clustering_analyses. |
| organism | string | — | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'). Must resolve to ONE organism — an ambiguous match (e.g. a genus word) raises; see list_organisms. |
| ontology | string ('go_bp', 'go_mf', 'go_cc', 'ec', 'kegg', 'cog_category', 'cyanorak_role', 'tigr_role', 'pfam', 'brite', 'tcdb', 'cazy', 'subcellular_localization', 'signal_peptide_type', 'interpro', 'ncbifam', 'merops', 'kegg_module') | — | Ontology for pathway definitions. Run ontology_landscape first. |
| tree | string \| None | None | BRITE tree name. REQUIRED when ontology='brite' — a tree-less BRITE run raises, since it would mix taxonomy and function terms. Invalid for any other ontology. Values: list_filter_values(filter_type='brite_tree'). |
| level | int \| None | None | Hierarchy level (0 = root). At least one of `level` or `term_ids` required. See docs://guide/conventions. |
| term_ids | list[string] \| None | None | Specific term IDs to test. Bare ids are accepted (e.g. 'ko00910', 'GO:0006979') and coerced to canonical (see `term_validation.resolved_aliases`). |
| background | string \| list[string] | cluster_union | 'cluster_union' (default — union of all clustered genes), 'organism', 'annotated' (clustered genes with >=1 edge in this ontology under the same filters; pass level=), or a locus_tag list. See docs://analysis/enrichment. |
| p_adjust_across | string ('terms', 'clusters') | terms | BH family: 'terms' (default; all terms within one cluster) or 'clusters' (one term across every cluster in this call). See docs://analysis/enrichment. |
| min_gene_set_size | int | 5 | Skip a term with fewer than this many members in the cluster's background. |
| max_gene_set_size | int \| None | 500 | Upper bound on the same count. None disables. |
| min_cluster_size | int | 3 | Skip clusters with fewer members than this. |
| max_cluster_size | int \| None | None | Skip clusters with more members. None disables. |
| pvalue_cutoff | float | 0.05 | Significance threshold for p_adjust. |
| include_nonsignificant | bool | False | Include rows with `p_adjust >= pvalue_cutoff`. Default False — only significant rows are returned and `total_matching` == `n_significant`; pass True to page through every tested row. |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| limit | int | 25 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |
| informative_only | bool | True | True drops terms the KG flags uninformative (roots, catch-alls). |
| sources | list[string] \| None | None | Keep rows whose edge sources[] contains any of these values. Valid on every ontology except PSORTb / SignalP. See list_filter_values('sources'). |
| evidence | list[string] \| None | None | Keep rows whose compact evidence-ladder value is in this list. Valid on every ontology except PSORTb / SignalP. See docs://analysis/annotation_evidence. |
| max_tier | int \| None | None | Keep rows with tier <= this OR tier null (1-3; e.g. TCDB eggnog). tcdb, merops only. TCDB: consensus tier on diamond_tier, identity band on diamond_best_hit; gated rows are never tier 3. Never compare tiers across kinds or ontologies. |
| min_evidence_score | float \| None | None | Keep rows with edge evidence_score >= this cutoff (0-1; the only native-scalar cutoff allowed). Valid on go_bp/mf/cc, ec, pfam, cazy, merops; TCDB carries no evidence_score (raises). |
| call_class | list[string ('peptidase', 'inhibitor', 'nonpeptidase_homolog')] \| None | None | MEROPS peptidase-call filter: keep rows whose call_class is in this list. Merops only; unfiltered mixes in catalytically-dead nonpeptidase_homolog rows. |
| tcdb_call | list[string] \| None | None | TCDB only: keep edges whose tcdb_call is in this list, applied before the representative edge is picked, so an ancestor-term row reports a surviving call kind. Values: list_filter_values('tcdb_call'). |
| interpro_type | string ('FAMILY', 'DOMAIN', 'HOMOLOGOUS_SUPERFAMILY', 'REPEAT', 'CONSERVED_SITE', 'ACTIVE_SITE', 'BINDING_SITE', 'PTM') \| None | None | Restrict to this InterPro entry type (e.g. 'DOMAIN', 'FAMILY'). InterPro only; required on interpro enrichment/landscape strata - ranking across mixed entry types is not meaningful. |
| module_type | string ('pathway', 'signature') \| None | None | KEGG module type (kegg_module only): 'pathway' = routes, 'signature' = marker sets such as drug resistance. Default both. |

**Discovery:** use `list_organisms` for valid organism names.

## Response format

### Envelope

```expected-keys
analysis_id, analysis_name, organism_name, cluster_method, cluster_type, omics_type, treatment_type, background_factors, growth_phases, experiment_ids, ontology, level, tree, total_matching, returned, truncated, offset, n_significant, by_cluster, by_term, by_background_mode, clusters_tested, not_found, not_matched, warnings, clusters_skipped, term_validation, enrichment_params, filters_applied, trust_axes, background_filtered, interpro_type, module_type, results
```

- **analysis_id** (string | None): Clustering analysis ID
- **analysis_name** (string | None): Clustering analysis name
- **organism_name** (string): Single organism
- **cluster_method** (string | None): Clustering method
- **cluster_type** (string | None): Cluster type
- **omics_type** (string | None): Omics type
- **treatment_type** (list[string]): Treatment types
- **background_factors** (list[string]): Background factors
- **growth_phases** (list[string]): Growth phases
- **experiment_ids** (list[string]): Linked experiment IDs
- **ontology** (string): Ontology used
- **level** (int | None): Hierarchy level
- **tree** (string | None): BRITE tree (if applicable)
- **total_matching** (int): Rows pageable under the active `include_nonsignificant` filter, pre-offset/limit: all Fisher tests run when True, or just `n_significant` when False (the default) — so an empty `results` page always means total_matching=0.
- **returned** (int): Rows in this response
- **truncated** (bool): True when total_matching exceeds offset+returned
- **offset** (int): Pagination offset
- **n_significant** (int): Rows with p_adjust below cutoff
- **by_cluster** (list[ClusterEnrichmentByCluster]): Per-cluster significance counts
- **by_term** (list[ClusterEnrichmentByTerm]): Top terms by number of clusters
- **by_background_mode** (list[EnrichmentByBackgroundMode]): Tests per background mode actually used (one entry per mode). See docs://analysis/enrichment.
- **clusters_tested** (int): Clusters passing size filter
- **not_found** (list[string]): Analysis IDs absent from KG
- **not_matched** (list[string]): Analysis IDs wrong organism
- **warnings** (list[string]): Diagnostic strings: an analysis with zero cluster→gene rows (a normal empty result, not the not_found raise); its experiments that carry data caveats, or whose values the KG changed from the paper. [] when clean.
- **clusters_skipped** (list[ClusterEnrichmentClusterSkipped]): Clusters filtered out or producing no rows
- **term_validation** (PathwayEnrichmentTermValidation): Namespaced passthrough of term_id validation from genes_by_ontology
- **enrichment_params** (object | None): ORA parameters used for this call. See docs://analysis/enrichment.
- **filters_applied** (object): Echo of the trust filters actually set on this call. See docs://analysis/annotation_evidence.
- **trust_axes** (object): Trust axes the chosen ontology carries, e.g. {'tcdb': ['sources','evidence','tier']} (TCDB has no evidence_score).
- **background_filtered** (bool): True when a trust filter narrowed the background.
- **interpro_type** (string | None): Echo of the interpro_type stratum used (sparse: only when ontology='interpro').
- **module_type** (string | None): Echo of the module_type filter used; null when none was given (kegg_module only).

### Per-result fields

| Field | Type | Description |
|---|---|---|
| cluster | string | Cluster name from the clustering analysis |
| cluster_id | string | Cluster ID from KG |
| term_id | string | Ontology term ID |
| term_name | string | Ontology term display name |
| level | int \| None (optional) | Hierarchy depth (0 = root) |
| is_informative | bool | True if the KG does not flag the term uninformative. Always present; with the default informative_only=True every row is True — pass informative_only=False to see uninformative terms. |
| tree | string \| None (optional) | BRITE tree name (sparse: BRITE only) |
| tree_code | string \| None (optional) | BRITE tree code (sparse: BRITE only) |
| module_type | string \| None (optional) | KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only. |
| gene_ratio | string | 'k/n' string — cluster genes in pathway over total cluster genes (clusterProfiler: GeneRatio) |
| gene_ratio_numeric | float | k/n as float |
| bg_ratio | string | 'M/N' string — pathway members over background size (clusterProfiler: BgRatio) |
| bg_ratio_numeric | float | M/N as float |
| rich_factor | float | k/M — fraction of pathway's background members in cluster (clusterProfiler: RichFactor) |
| fold_enrichment | float | (k/n) / (M/N) — observed over null (clusterProfiler: FoldEnrichment) |
| pvalue | float | Fisher-exact p-value (one-sided enrichment) |
| p_adjust | float | Benjamini-Hochberg FDR over the family set by p_adjust_across: all terms in this cluster ('terms') or this term across all clusters ('clusters'). clusterProfiler: p.adjust |
| count | int | k — cluster genes in pathway (clusterProfiler: Count) |
| bg_count | int | M — pathway members in cluster's background |
| background_mode | string \| None (optional) | Background this test used: 'cluster_union', 'organism', 'annotated' or 'explicit'. |

**Verbose-only fields** (included when `verbose=True`):

| Field | Type | Description |
|---|---|---|
| cluster_functional_description | string \| None (optional) | Verbose: functional description of cluster |
| cluster_expression_dynamics | string \| None (optional) | Verbose: expression dynamics of cluster |
| cluster_temporal_pattern | string \| None (optional) | Verbose: temporal pattern of cluster |
| cluster_member_count | int \| None (optional) | Verbose: total genes in this cluster |

### `informative_only` filter

When True (default), exclude ontology terms flagged uninformative
in the KG (e.g. GO root go:0008150, catch-all Cyanorak / TIGR roles,
KEGG KOs named "uncharacterized protein"). Term-side filter — never
restricts the gene set, background, or cluster membership. Pass
False to include uninformative terms; per-row `is_informative` still
surfaces in either mode. KEGG is flagged at KO level (catch-all
KOs) and at pathway level (the global / overview maps, `ko01100` and
kin), so a `level=2` KEGG run loses those rows under the default.

See `docs://analysis/enrichment` (section "Informative-only filtering")
for rationale, Fisher denominator behavior, and opt-out guidance.


## Few-shot examples

### Example 1: Single analysis, CyanoRak level 1

```example-call
cluster_enrichment(analysis_id="clustering_analysis:journal.pone.0005135:med4_diel_clusters", organism="MED4", ontology="cyanorak_role", level=1)
```

### Example 2: Summary-only (envelope, no rows)

```example-call
cluster_enrichment(analysis_id="clustering_analysis:journal.pone.0005135:med4_diel_clusters", organism="MED4", ontology="cyanorak_role", level=1, summary=True)
```

### Example 3: BRITE tree-scoped

```example-call
cluster_enrichment(analysis_id="clustering_analysis:journal.pone.0005135:med4_diel_clusters", organism="MED4", ontology="brite", tree="transporters", level=1)
```

### Example 4: Organism background instead of cluster union

```example-call
cluster_enrichment(analysis_id="clustering_analysis:journal.pone.0005135:med4_diel_clusters", organism="MED4", ontology="cyanorak_role", level=1, background="organism")
```

### Example 5: BH across clusters

```example-call
cluster_enrichment(analysis_id="clustering_analysis:journal.pone.0005135:med4_diel_clusters", organism="MED4", ontology="cyanorak_role", level=1, p_adjust_across="clusters", summary=True)
```

*`p_adjust_across='clusters'` corrects each term across all clusters of the analysis instead of within each cluster, so `n_significant` can differ from the default run; the choice is echoed in `enrichment_params`.*

```example-response
{
  "analysis_id": "clustering_analysis:journal.pone.0005135:med4_diel_clusters",
  "analysis_name": "MED4 diel cycling expression clusters",
  "organism_name": "Prochlorococcus MED4",
  "cluster_method": "Soft clustering (Mfuzz, c=16, m=1.25)",
  "cluster_type": "diel",
  "omics_type": "MICROARRAY",
  "treatment_type": ["diel"],
  "background_factors": ["axenic", "diel"],
  "...": "7 empty fields omitted",
  "experiment_ids": ["10.1371/journal.pone.0005135_diel_cycling_med4_microarray"],
  "ontology": "cyanorak_role",
  "level": 1,
  "total_matching": 17,
  "returned": 0,
  "truncated": true,
  "offset": 0,
  "n_significant": 17,
  "by_cluster": [
    {
      "cluster_id": "cluster:journal.pone.0005135:med4_diel_clusters:1",
      "cluster_name": "Prochlorococcus cluster 1 (photosystem I and II)",
      "member_count": 57,
      "significant_terms": 2
    },
    {
      "cluster_id": "cluster:journal.pone.0005135:med4_diel_clusters:10",
      "cluster_name": "Prochlorococcus cluster 10",
      "member_count": 76,
      "significant_terms": 0
    },
    {
      "cluster_id": "cluster:journal.pone.0005135:med4_diel_clusters:11",
      "cluster_name": "Prochlorococcus cluster 11",
      "member_count": 91,
      "significant_terms": 1
    },
    ...
  ],
  "by_term": [
    {
      "term_id": "cyanorak.role:J.3",
      "term_name": "Photosynthesis and respiration > Cytochrome b6/f complex",
      "n_clusters": 2
    },
    {
      "term_id": "cyanorak.role:J.8",
      "term_name": "Photosynthesis and respiration > Photosystem II",
      "n_clusters": 2
    },
    {
      "term_id": "cyanorak.role:F.1",
      "term_name": "DNA metabolism > DNA replication, recombination, and repair",
      "n_clusters": 1
    },
    ...
  ],
  "by_background_mode": [{"background_mode": "cluster_union", "n_tests": 1206, "n_significant": 17}],
  "clusters_tested": 18,
  "not_found": [],
  "not_matched": [],
  "term_validation": {"not_found": [], "wrong_ontology": [], "wrong_level": [], "filtered_out": [], "resolved_aliases": {}},
  "enrichment_params": {
    "analysis_id": "clustering_analysis:journal.pone.0005135:med4_diel_clusters",
    "organism": "MED4",
    "ontology": "cyanorak_role",
    "level": 1,
    "term_ids": null,
    "tree": null,
    "...": "+20 more"
  },
  "trust_axes": {"cyanorak_role": ["sources", "evidence"]},
  "background_filtered": false,
  "results": []
}
```

### Example 6: InterPro enrichment requires interpro_type

```example-call
cluster_enrichment(analysis_id="clustering_analysis:journal.pone.0005135:med4_diel_clusters", organism="MED4", ontology="interpro", interpro_type="HOMOLOGOUS_SUPERFAMILY", level=0)
```

*Same requirement as pathway_enrichment: ontology='interpro' without interpro_type raises (InterPro types size too differently to pool).*

### Example 7: MEROPS enrichment restricted to peptidase calls (call_class)

```example-call
cluster_enrichment(analysis_id="clustering_analysis:journal.pone.0005135:med4_diel_clusters", organism="MED4", ontology="merops", call_class=["peptidase"], level=0)
```

### Example 8: From landscape to cluster enrichment

```
Step 1: list_clustering_analyses(organism="MED4")
        → pick an analysis_id

Step 2: ontology_landscape(organism="MED4")
        → pick (ontology, level) by relevance_rank

Step 3: cluster_enrichment(analysis_id=<picked>, organism="MED4", ontology=<picked>, level=<picked>)
        → Fisher ORA results per cluster
```

## Chaining patterns

```
Cluster-anchored ORA: cluster_enrichment tests each cluster of one clustering analysis; the sibling pathway_enrichment runs the same Fisher + BH test over DE gene sets (experiment × time point × direction), and gene_set_enrichment over your own gene sets against DE tables. Same row/envelope shape.
list_clustering_analyses → cluster_enrichment
ontology_landscape → cluster_enrichment
cluster_enrichment → gene_overview
cluster_enrichment → genes_in_cluster
cluster_enrichment(ontology='kegg', ...) → list_metabolites(pathway_ids=[<enriched_pathway_id>]) — inspect the chemistry of an enriched KEGG pathway (compound-anchored membership, distinct from the gene-KO membership the enrichment used). See docs://analysis/metabolites for the pathway-anchor disambiguation.
See `docs://analysis/enrichment` for the full methodology and the `informative_only` filter semantics.
See `docs://analysis/annotation_evidence` for the trust-axis registry and rank-vs-filter guidance for evidence_score.
```

## Common mistakes

- cluster_enrichment is cluster-anchored (needs `analysis_id`); for DE gene sets use `pathway_enrichment(experiment_ids=...)`, for your own gene sets against DE tables `gene_set_enrichment(gene_sets=...)`. `enrichment_params` (incl. `term2gene_row_count`) echoes what was tested, same as pathway_enrichment.

- No rows ≠ nothing tested: read `n_significant`, always the full tested-set count. Default `limit=25` + `include_nonsignificant=False` return only significant rows (`p_adjust < pvalue_cutoff`); `total_matching` then counts just that pageable subset (== `n_significant`), so an empty `results` page always means `total_matching=0`. Pass `include_nonsignificant=True` to page through every tested row — `total_matching` then covers all of them; `n_significant` is unaffected either way.

- `informative_only=True` (default) changes the tested term set, and with it the BH-adjusted p-values. For results comparable to a run that kept every term, pass `informative_only=False` and post-filter on `is_informative`. See docs://analysis/enrichment.

- Default background is `cluster_union` (union of all clustered genes, including size-filtered). Use `'organism'` only when clustering covers the full genome. `'annotated'` keeps only clustered genes with at least one edge in the chosen ontology (same filters as the gene sets; intersected with `cluster_union`) — for partial-coverage ontologies such as `tigr_role`. Each row's `background_mode` names the background used; the envelope counts them in `by_background_mode`.

- By default (`p_adjust_across='terms'`) BH runs per cluster over its terms, NOT across clusters. `p_adjust_across='clusters'` corrects each term across all clusters of the call instead; the choice is echoed in `enrichment_params`.

- Single-organism enforced.

- In Python, `include_nonsignificant` defaults to True: `result.results` holds every test, p = 1 rows included; filter on `p_adjust < pvalue_cutoff` yourself. The MCP default is False (significant rows only); `n_significant` counts the same either way.

- A `warnings` entry naming experiments with data caveats means the clustering was built from DE / expression tables with a known problem (meanings: list_filter_values(filter_type='data_caveats')). An analysis with no linked experiment — the sequence-based genomic-island analyses, built from no DE table — has nothing to check and never warns; that silence is not a clean bill. A second entry names experiments whose values the KG changed from the paper (`fold_change_provenance`: significance_rule_differs_from_paper, sign_reversed_by_kg, adjusted_p_value_is_significance_mark) — counts or signs there differ from the paper's own table; meanings: de_table_qc `provenance_descriptions`.

- No signed_score — clusters aren't directional. For direction-aware enrichment, use pathway_enrichment with DE experiments.

- At least one of `level` or `term_ids` must be provided.

- `min/max_gene_set_size` counts a pathway's members within each cluster's background (clusterProfiler's M). `min/max_cluster_size` is the cluster membership filter.

- `ontology='brite'` requires `tree=` (raises without it). Use `list_filter_values('brite_tree')` to discover trees.

- When a KEGG pathway is significantly enriched in a cluster, drill into its chemistry via `list_metabolites(pathway_ids=[<term_id>])`. The cluster's gene-KO membership and the pathway's compound-membership reach the same KEGG map via different relations — name the anchor when answering. See docs://analysis/metabolites.

- `ontology='kegg_module', level=3` is module ORA; `module_type` is optional (default pools routes and signature marker sets; `module_type='pathway'` keeps routes only).

- `ontology='interpro'` requires `interpro_type` (one of the 8 InterPro types) — omitting it raises. Trust filters (`sources`, `evidence`, `max_tier`, `min_evidence_score`, `call_class`, `tcdb_call`) shape the per-cluster TERM2GENE mapping identically to `pathway_enrichment`; defaults never filter. See `docs://analysis/annotation_evidence`.

```mistake
cluster_enrichment(..., background='table_scope')  # not valid
```

```correction
cluster_enrichment(..., background='cluster_union')  # or 'organism', 'annotated', or a locus_tag list
```

- An unknown `analysis_id` and an out-of-range `level` raise `ValueError` instead of returning a vacuous empty envelope. Flat ontologies (e.g. `cog_category`) only accept `level=0`; the raise message says so.

- `informative_only` filters terms only — it never restricts the tested gene set, the background, or the cluster inputs; per-row `is_informative` surfaces either way. See docs://analysis/enrichment.

## Package import equivalent

```python
from multiomics_explorer import cluster_enrichment

result = cluster_enrichment(analysis_id=..., organism=..., ontology=...)
# returns EnrichmentResult; access result.results
# and accessors. Call result.to_envelope() for the
# MCP-equivalent dict shape.
# See docs://examples/pathway_enrichment.py for runnable code.
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
