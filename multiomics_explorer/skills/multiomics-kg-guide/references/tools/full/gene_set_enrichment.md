# gene_set_enrichment

## What it does

Test your own gene sets for over-representation (Fisher + BH) among DE genes in ONE organism, per experiment × time point × direction × set.

Use for sets you supply (a paper list, `genes_by_ontology`, `genes_in_cluster`); KG terms are `pathway_enrichment`. Pick experiment_ids via `de_table_qc` first.
Filters: experiment_ids, gene_sets, direction, background, set size, timepoint_filter.
Returns: n_significant, by_experiment, by_background_mode, not_found_genes, empty_gene_sets; one row = one test.
docs://tools/gene_set_enrichment; docs://analysis/enrichment; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism | string | — | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'). Must resolve to ONE organism — an ambiguous match (e.g. a genus word) raises; see list_organisms. |
| experiment_ids | list[string] | — | Experiments to pull DE from. Get IDs from list_experiments or de_table_qc. |
| gene_sets | object | — | Your gene sets to test, {set_name: [locus_tags]} (>= 1 set, unique non-empty names). Tags unknown to the KG land in not_found_genes; a tag from another organism raises; a set left empty is listed in empty_gene_sets. |
| direction | string ('up', 'down', 'both') | both | DE direction(s) to test as foreground. |
| significant_only | bool | True | If true, only significant DE rows count as foreground. |
| background | string \| list[string] | auto | 'auto' (default: a full table's listed genes, else the genome), 'table_scope' (the table's rows), 'organism', or a locus_tag list. See docs://analysis/enrichment. |
| p_adjust_across | string ('tables', 'terms') | tables | BH family: 'tables' (default; one set across every table × time point × direction in this call) or 'terms' (all sets within one table × time point × direction). See docs://analysis/enrichment. |
| min_gene_set_size | int | 1 | Skip a set with fewer than this many members in a test's background (per table × time point × direction). |
| max_gene_set_size | int \| None | None | Upper bound on the same count. None disables. |
| pvalue_cutoff | float | 0.05 | Significance threshold for `p_adjust`. |
| include_nonsignificant | bool | False | Include rows with `p_adjust >= pvalue_cutoff`. Default False — only significant rows are returned and `total_matching` == `n_significant`; pass True to page through every tested row. |
| timepoint_filter | list[string] \| None | None | Restrict to these time point labels. Useful for 10+ time point experiments. |
| growth_phases | list[string] \| None | None | Keep rows with ≥1 time point whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| limit | int | 25 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_organisms` for valid organism names.

## Response format

### Envelope

```expected-keys
organism_name, total_matching, returned, truncated, offset, n_significant, by_experiment, by_direction, by_omics_type, by_background_mode, cluster_summary, top_clusters_by_min_padj, top_pathways_by_padj, not_found, not_matched, warnings, no_expression, not_found_experiments, not_found_genes, empty_gene_sets, clusters_skipped, enrichment_params, results
```

- **organism_name** (string): Single organism
- **total_matching** (int): Rows pageable under the active `include_nonsignificant` filter, pre-offset/limit: all Fisher tests run when True, or just `n_significant` when False (the default).
- **returned** (int): Rows in this response
- **truncated** (bool): True when total_matching exceeds offset+returned
- **offset** (int): Pagination offset
- **n_significant** (int): Rows with p_adjust below pvalue_cutoff
- **by_experiment** (list[PathwayEnrichmentByExperiment]): Per-experiment tests + significance, sorted desc by n_significant. Capped to the first 10 on detail calls; summary=True returns the full list.
- **by_experiment_truncated** (bool | None): True when the list was capped at 10 — `summary=True` returns the full list.
- **by_direction** (list[PathwayEnrichmentByDirection]): Per-direction aggregates
- **by_omics_type** (list[PathwayEnrichmentByOmicsType]): Per-omics-type aggregates
- **by_background_mode** (list[EnrichmentByBackgroundMode]): Tests per background mode actually used (one entry per mode). See docs://analysis/enrichment.
- **cluster_summary** (PathwayEnrichmentClusterSummary): Distribution stats across clusters
- **top_clusters_by_min_padj** (list[PathwayEnrichmentTopCluster]): Top 5 clusters by smallest p_adjust
- **top_pathways_by_padj** (list[PathwayEnrichmentTopPathway]): Top 10 (cluster, gene set) tests ranked by p_adjust ascending across all clusters (term_id = set name).
- **not_found** (list[string]): Requested experiment_ids absent from KG
- **not_matched** (list[string]): Experiment IDs found but wrong organism
- **warnings** (list[string]): Diagnostic strings: empty gene sets, tested experiments that carry data caveats or whose values the KG changed from the paper, and experiments with no known table_scope (tested against the organism under 'auto'). [] when clean.
- **no_expression** (list[string]): Experiments matching organism but with no DE rows
- **not_found_experiments** (list[string]): experiment_ids absent from the KG (partial-batch bucket; raises instead when every requested experiment_id lands here).
- **not_found_genes** (object): Per set, the locus tags unknown to the KG, {set_name: [locus_tags]}. They are dropped before testing; a tag from another organism raises.
- **empty_gene_sets** (list[string]): Sets left with no gene in the organism; not tested.
- **clusters_skipped** (list[PathwayEnrichmentClusterSkipped]): Clusters that produced no rows, with reason
- **enrichment_params** (object | None): ORA parameters used for this call (incl. background_mode as requested and p_adjust_across). See docs://analysis/enrichment.

### Per-result fields

| Field | Type | Description |
|---|---|---|
| cluster | string | Cluster key '{experiment_id}|{timepoint}|{direction}' |
| experiment_id | string | Experiment identifier |
| name | string \| None (optional) | Experiment display name |
| timepoint | string | Time point label; 'NA' for experiments without time points |
| timepoint_hours | float \| None (optional) | Numeric time in hours |
| timepoint_order | int \| None (optional) | Integer ordinal of the time point |
| direction | string | Expression direction: 'up' or 'down' |
| omics_type | string \| None (optional) | Experiment omics type (transcriptomics, proteomics, ...) |
| table_scope | string \| None (optional) | Coarse table_scope classifier |
| background_mode | string \| None (optional) | Background this test used: 'table_scope' (genes the DE table lists), 'organism' (whole genome) or 'explicit'. Under background='auto' a full table uses 'table_scope', a significant-only or filtered table 'organism'. |
| treatment_type | list[string] \| None (optional) | Treatment-type tags |
| background_factors | list[string] \| None (optional) | Background-condition tags |
| is_time_course | bool \| None (optional) | True for time-course experiments |
| growth_phase | string \| None (optional) | Physiological state of the culture at this time point. Time-point-level, not gene-specific. |
| term_id | string | Gene-set name (the key you passed in gene_sets) |
| term_name | string | Gene-set name (same as term_id) |
| gene_ratio | string | 'k/n' string — DE genes in the set over total DE genes in cluster (clusterProfiler: GeneRatio) |
| gene_ratio_numeric | float | k/n as float |
| bg_ratio | string | 'M/N' string — set members in background over background size (clusterProfiler: BgRatio) |
| bg_ratio_numeric | float | M/N as float |
| rich_factor | float | k/M — fraction of the set's background members that are DE (clusterProfiler: RichFactor) |
| fold_enrichment | float | (k/n) / (M/N) — observed over null (clusterProfiler: FoldEnrichment) |
| pvalue | float | Fisher-exact p-value (one-sided enrichment) |
| p_adjust | float | Benjamini-Hochberg FDR over the family set by p_adjust_across: this set across all tables ('tables') or all sets in this cluster ('terms'). |
| count | int | k — DE genes in the set (clusterProfiler: Count) |
| bg_count | int | M — set members in cluster's background |
| signed_score | float | sign * -log10(p_adjust); sign from direction (up: +, down: -) |

### Cluster naming

Cluster IDs in `results[].cluster` follow the same format as
`pathway_enrichment`: `{experiment_id}|{timepoint}|{direction}`, with
`NA` in the timepoint slot for experiments without time points. The
Python accessors take the cluster string and the set name verbatim:

```python
result.explain("<experiment_id>|NA|up", "hli")
result.overlap_genes("<experiment_id>|NA|up", "hli")
```


## Few-shot examples

### Example 1: Two named sets over a filtered table and a full table, BH across tables

```example-call
gene_set_enrichment(organism="MED4", experiment_ids=["10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray", "10.64898/2026.04.15.718746_extended_light_med4"], gene_sets={"hli": ["PMM0064", "PMM0093", "PMM0471", "PMM0689", "PMM0690", "PMM0815", "PMM0816", "PMM0817", "PMM0818", "PMM1118", "PMM1128", "PMM1135", "PMM1317", "PMM1384", "PMM1385", "PMM1390", "PMM1396", "PMM1397", "PMM1398", "PMM1399", "PMM1404", "PMM1482"], "photosystem_II": ["PMM0223", "PMM0228", "PMM0315", "PMM1157", "PMM1158"]}, p_adjust_across="tables")
```

*The first table lists only selected genes, so `background='auto'` tests it against the organism's genes; the second is a full table and tests against the genes it lists. Each row's `background_mode` says which. `term_id` and `term_name` are the set name.*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "total_matching": 4,
  "returned": 4,
  "truncated": false,
  "offset": 0,
  "n_significant": 4,
  "by_experiment": [
    {
      "experiment_id": "10.64898/2026.04.15.718746_extended_light_med4",
      "name": "MED4 extended light past dusk vs normal dark period (RNA-seq)",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "treatment_type": ["light"],
      "background_factors": ["axenic", "diel"],
      "is_time_course": true,
      "n_tests": 8,
      "n_significant": 3,
      "n_clusters": 4
    },
    ...
  ],
  "...": "6 empty fields omitted",
  "by_direction": [
    {"direction": "down", "n_tests": 6, "n_significant": 3},
    {"direction": "up", "n_tests": 6, "n_significant": 1}
  ],
  "by_omics_type": [
    {"omics_type": "MICROARRAY", "n_tests": 4, "n_significant": 1},
    {"omics_type": "RNASEQ", "n_tests": 8, "n_significant": 3}
  ],
  "by_background_mode": [
    {"background_mode": "organism", "n_tests": 4, "n_significant": 1},
    {"background_mode": "table_scope", "n_tests": 8, "n_significant": 3}
  ],
  "cluster_summary": {
    "n_clusters": 6,
    "n_tests_min": 2,
    "n_tests_median": 2.0,
    "n_tests_max": 2,
    "n_significant_min": 0,
    "n_significant_median": 0.5,
    "...": "+4 more"
  },
  "top_clusters_by_min_padj": [
    {
      "cluster": "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray|45 min|up",
      "experiment_id": "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray",
      "name": "MED4 High white light (55 umol photons m-2 s-1) vs Darkness control (MICROARRAY)",
      "timepoint": "45 min",
      "timepoint_hours": 0.75,
      "timepoint_order": 1,
      "direction": "up",
      "omics_type": "MICROARRAY",
      "table_scope": "filtered_subset",
      "treatment_type": ["light"],
      "background_factors": ["axenic"],
      "is_time_course": false,
      "n_tests": 2,
      "n_significant": 1,
      "universe_size": 1973,
      "min_padj": 2.6162058378768497e-10
    },
    ...
  ],
  "top_pathways_by_padj": [
    {
      "cluster": "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray|45 min|up",
      "term_id": "hli",
      "term_name": "hli",
      "p_adjust": 2.6162058378768497e-10,
      "signed_score": 9.582328089576627
    },
    {
      "cluster": "10.64898/2026.04.15.718746_extended_light_med4|14h|down",
      "term_id": "hli",
      "term_name": "hli",
      "p_adjust": 3.1731910209492426e-10,
      "signed_score": -9.498503783289715
    },
    {
      "cluster": "10.64898/2026.04.15.718746_extended_light_med4|16h|down",
      "term_id": "hli",
      "term_name": "hli",
      "p_adjust": 0.012992389052512716,
      "signed_score": -1.8863109831129334
    },
    ...
  ],
  "not_found": [],
  "not_matched": [],
  "warnings": ["2 experiment(s) in these results carry values the KG changed from the paper: 10.1128/JB.01097-06_..."],
  "enrichment_params": {
    "gene_set_sizes": {"hli": 22, "photosystem_II": 5},
    "organism": "MED4",
    "min_gene_set_size": 1,
    "max_gene_set_size": null,
    "pvalue_cutoff": 0.05,
    "include_nonsignificant": false,
    "...": "+13 more"
  },
  "results": [
    {
      "cluster": "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray|45 min|up",
      "experiment_id": "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray",
      "name": "MED4 High white light (55 umol photons m-2 s-1) vs Darkness control (MICROARRAY)",
      "timepoint": "45 min",
      "timepoint_hours": 0.75,
      "timepoint_order": 1,
      "direction": "up",
      "omics_type": "MICROARRAY",
      "table_scope": "filtered_subset",
      "background_mode": "organism",
      "treatment_type": ["light"],
      "background_factors": ["axenic"],
      "is_time_course": false,
      "growth_phase": "acute_stress",
      "term_id": "hli",
      "term_name": "hli",
      "gene_ratio": "12/97",
      "gene_ratio_numeric": 0.12371134020618557,
      "bg_ratio": "22/1973",
      "bg_ratio_numeric": 0.011150532184490624,
      "rich_factor": 0.5454545454545454,
      "fold_enrichment": 11.094657919400188,
      "pvalue": 4.3603430631280823e-11,
      "p_adjust": 2.6162058378768497e-10,
      "count": 12,
      "bg_count": 22,
      "signed_score": 9.582328089576627
    },
    {
      "cluster": "10.64898/2026.04.15.718746_extended_light_med4|14h|down",
      "experiment_id": "10.64898/2026.04.15.718746_extended_light_med4",
      "name": "MED4 extended light past dusk vs normal dark period (RNA-seq)",
      "timepoint": "14h",
      "timepoint_hours": 14.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "background_mode": "table_scope",
      "treatment_type": ["light"],
      "background_factors": ["axenic", "diel"],
      "is_time_course": true,
      "growth_phase": "diel",
      "term_id": "hli",
      "term_name": "hli",
      "gene_ratio": "10/62",
      "gene_ratio_numeric": 0.16129032258064516,
      "bg_ratio": "20/1876",
      "bg_ratio_numeric": 0.010660980810234541,
      "rich_factor": 0.5,
      "fold_enrichment": 15.129032258064516,
      "pvalue": 1.0577303403164141e-10,
      "p_adjust": 3.1731910209492426e-10,
      "count": 10,
      "bg_count": 20,
      "signed_score": -9.498503783289715
    },
    {
      "cluster": "10.64898/2026.04.15.718746_extended_light_med4|16h|down",
      "experiment_id": "10.64898/2026.04.15.718746_extended_light_med4",
      "name": "MED4 extended light past dusk vs normal dark period (RNA-seq)",
      "timepoint": "16h",
      "timepoint_hours": 16.0,
      "timepoint_order": 2,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "background_mode": "table_scope",
      "treatment_type": ["light"],
      "background_factors": ["axenic", "diel"],
      "is_time_course": true,
      "growth_phase": "diel",
      "term_id": "hli",
      "term_name": "hli",
      "gene_ratio": "12/580",
      "gene_ratio_numeric": 0.020689655172413793,
      "bg_ratio": "20/1875",
      "bg_ratio_numeric": 0.010666666666666666,
      "rich_factor": 0.6,
      "fold_enrichment": 1.9396551724137931,
      "pvalue": 0.006496194526256358,
      "p_adjust": 0.012992389052512716,
      "count": 12,
      "bg_count": 20,
      "signed_score": -1.8863109831129334
    },
    ...
  ]
}
```

### Example 2: Summary-only (envelope, no rows)

```example-call
gene_set_enrichment(organism="MED4", experiment_ids=["10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray", "10.64898/2026.04.15.718746_extended_light_med4"], gene_sets={"hli": ["PMM0064", "PMM0093", "PMM0471", "PMM0689", "PMM0690", "PMM0815", "PMM0816", "PMM0817", "PMM0818", "PMM1118", "PMM1128", "PMM1135", "PMM1317", "PMM1384", "PMM1385", "PMM1390", "PMM1396", "PMM1397", "PMM1398", "PMM1399", "PMM1404", "PMM1482"], "photosystem_II": ["PMM0223", "PMM0228", "PMM0315", "PMM1157", "PMM1158"]}, summary=True)
```

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "total_matching": 4,
  "returned": 0,
  "truncated": true,
  "offset": 0,
  "n_significant": 4,
  "by_experiment": [
    {
      "experiment_id": "10.64898/2026.04.15.718746_extended_light_med4",
      "name": "MED4 extended light past dusk vs normal dark period (RNA-seq)",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "treatment_type": ["light"],
      "background_factors": ["axenic", "diel"],
      "is_time_course": true,
      "n_tests": 8,
      "n_significant": 3,
      "n_clusters": 4
    },
    ...
  ],
  "...": "6 empty fields omitted",
  "by_direction": [
    {"direction": "down", "n_tests": 6, "n_significant": 3},
    {"direction": "up", "n_tests": 6, "n_significant": 1}
  ],
  "by_omics_type": [
    {"omics_type": "MICROARRAY", "n_tests": 4, "n_significant": 1},
    {"omics_type": "RNASEQ", "n_tests": 8, "n_significant": 3}
  ],
  "by_background_mode": [
    {"background_mode": "organism", "n_tests": 4, "n_significant": 1},
    {"background_mode": "table_scope", "n_tests": 8, "n_significant": 3}
  ],
  "cluster_summary": {
    "n_clusters": 6,
    "n_tests_min": 2,
    "n_tests_median": 2.0,
    "n_tests_max": 2,
    "n_significant_min": 0,
    "n_significant_median": 0.5,
    "...": "+4 more"
  },
  "top_clusters_by_min_padj": [
    {
      "cluster": "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray|45 min|up",
      "experiment_id": "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray",
      "name": "MED4 High white light (55 umol photons m-2 s-1) vs Darkness control (MICROARRAY)",
      "timepoint": "45 min",
      "timepoint_hours": 0.75,
      "timepoint_order": 1,
      "direction": "up",
      "omics_type": "MICROARRAY",
      "table_scope": "filtered_subset",
      "treatment_type": ["light"],
      "background_factors": ["axenic"],
      "is_time_course": false,
      "n_tests": 2,
      "n_significant": 1,
      "universe_size": 1973,
      "min_padj": 2.6162058378768497e-10
    },
    ...
  ],
  "top_pathways_by_padj": [
    {
      "cluster": "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray|45 min|up",
      "term_id": "hli",
      "term_name": "hli",
      "p_adjust": 2.6162058378768497e-10,
      "signed_score": 9.582328089576627
    },
    {
      "cluster": "10.64898/2026.04.15.718746_extended_light_med4|14h|down",
      "term_id": "hli",
      "term_name": "hli",
      "p_adjust": 3.1731910209492426e-10,
      "signed_score": -9.498503783289715
    },
    {
      "cluster": "10.64898/2026.04.15.718746_extended_light_med4|16h|down",
      "term_id": "hli",
      "term_name": "hli",
      "p_adjust": 0.012992389052512716,
      "signed_score": -1.8863109831129334
    },
    ...
  ],
  "not_found": [],
  "not_matched": [],
  "warnings": ["2 experiment(s) in these results carry values the KG changed from the paper: 10.1128/JB.01097-06_..."],
  "enrichment_params": {
    "gene_set_sizes": {"hli": 22, "photosystem_II": 5},
    "organism": "MED4",
    "min_gene_set_size": 1,
    "max_gene_set_size": null,
    "pvalue_cutoff": 0.05,
    "include_nonsignificant": false,
    "...": "+13 more"
  },
  "results": []
}
```

## Chaining patterns

```
list_experiments / de_table_qc → gene_set_enrichment(experiment_ids=[<kept tables>]) → differential_expression_by_gene(locus_tags=[<overlap genes>], experiment_ids=[...]) — pick the DE tables first, test the sets, then read the values behind a hit
genes_by_ontology / genes_by_homolog_group / genes_in_cluster → gene_set_enrichment(gene_sets={name: [locus_tags]}) — any locus-tag list can be a set (a paper's list too)
Same DE inputs, backgrounds, Fisher test, rows and envelope as pathway_enrichment; only the tested sets differ (yours instead of ontology terms). See `docs://analysis/enrichment`.
```

## Common mistakes

- Under `p_adjust_across='terms'` BH runs over the sets tested against one table × time point × direction. With 2–3 sets that is nearly no correction, which is why the default here is `'tables'`: each set is corrected across every table × time point × direction in the call.

- Under `p_adjust_across='tables'` the correction family is the tables and time points of this call, so adding or dropping experiments changes `p_adjust`. Compare runs only when they passed the same `experiment_ids` (both are echoed in `enrichment_params`).

- Every set's locus tags must belong to `organism`. Tags unknown to the KG are listed per set in `not_found_genes` and dropped; any tag from another organism raises (one call per organism). A set left with no genes is listed in `empty_gene_sets`, not tested, and named in `warnings`.

- Read `background_mode` on each row rather than assuming one background: under the default `'auto'` a full table tests against the genes it lists (`table_scope`) and a significant-only or filtered table against the organism's genes (`organism`). The envelope counts tests per mode in `by_background_mode`. `background='annotated'` is not accepted (there is no ontology).

- No rows ≠ nothing tested: read `n_significant` and `clusters_skipped`. A set smaller than `min_gene_set_size` within a table's background is skipped for that table only.

- In Python, `include_nonsignificant` defaults to True: `result.results` holds every test, p = 1 rows included; filter on `p_adjust < pvalue_cutoff` yourself. The MCP default is False (significant rows only); `n_significant` counts the same either way.

```mistake
gene_set_enrichment(..., gene_sets=['PMM0064', 'PMM0093'])  # a bare list — raises
```

```correction
gene_set_enrichment(..., gene_sets={'hli': ['PMM0064', 'PMM0093']})  # name -> locus tags
```

## Package import equivalent

```python
from multiomics_explorer import gene_set_enrichment

result = gene_set_enrichment(organism=..., experiment_ids=..., gene_sets=...)
# returns EnrichmentResult; access result.results
# and accessors. Call result.to_envelope() for the
# MCP-equivalent dict shape.
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
