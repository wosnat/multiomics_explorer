# pathway_enrichment

## What it does

Over-representation analysis (Fisher + BH) over DE gene sets in ONE organism — one test per experiment × time point × direction × term.

Use when the gene sets come from DE, after an `ontology_landscape` check; a clustering analysis is `cluster_enrichment`, your own gene sets `gene_set_enrichment`.
Filters: experiment_ids, organism, ontology, level / term_ids, tree, direction, background, set size, trust filters.
Returns: n_significant, by_experiment, by_direction, by_background_mode, cluster_summary, top_pathways_by_padj.
docs://tools/pathway_enrichment; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism | string | — | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'). Must resolve to ONE organism — an ambiguous match (e.g. a genus word) raises; see list_organisms. |
| experiment_ids | list[string] | — | Experiments to pull DE from. Get IDs from list_experiments or de_table_qc. |
| ontology | string ('go_bp', 'go_mf', 'go_cc', 'ec', 'kegg', 'cog_category', 'cyanorak_role', 'tigr_role', 'pfam', 'brite', 'tcdb', 'cazy', 'subcellular_localization', 'signal_peptide_type', 'interpro', 'ncbifam', 'merops', 'kegg_module') | — | Ontology for pathway definitions. Run ontology_landscape first to rank by relevance. |
| tree | string \| None | None | BRITE tree name (e.g. 'transporters'). REQUIRED when ontology='brite' — a tree-less BRITE run raises, since it would mix taxonomy and function terms. Invalid for any other ontology. Values: list_filter_values(filter_type='brite_tree'). |
| level | int \| None | None | Hierarchy level (0 = root). At least one of `level` or `term_ids` required. See docs://guide/conventions. |
| term_ids | list[string] \| None | None | Specific term IDs to test. Combines with level to scope rollup. Bare ids are accepted (e.g. 'ko00910', 'GO:0006979') and coerced to canonical (see `term_validation.resolved_aliases`). |
| direction | string ('up', 'down', 'both') | both | DE direction(s) to test as foreground. |
| significant_only | bool | True | If true, only significant DE rows count as foreground. |
| background | string \| list[string] | auto | 'auto' (default: a full table's listed genes, else the genome), 'table_scope' (the table's rows), 'organism', 'annotated' ('auto' genes with >=1 edge in this ontology), or a locus_tag list. See docs://analysis/enrichment. |
| p_adjust_across | string ('terms', 'tables') | terms | BH family: 'terms' (default; all terms within one table × time point × direction) or 'tables' (one term across every table × time point × direction in this call). See docs://analysis/enrichment. |
| min_gene_set_size | int | 5 | Skip a term with fewer than this many members in a test's background (per table × time point × direction). |
| max_gene_set_size | int \| None | 500 | Upper bound on the same count. None disables. |
| pvalue_cutoff | float | 0.05 | Significance threshold for `p_adjust`. |
| include_nonsignificant | bool | False | Include rows with `p_adjust >= pvalue_cutoff`. Default False — only significant rows are returned and `total_matching` == `n_significant`; pass True to page through every tested row. |
| timepoint_filter | list[string] \| None | None | Restrict to these time point labels. Useful for 10+ time point experiments. |
| growth_phases | list[string] \| None | None | Keep rows with ≥1 time point whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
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
organism_name, ontology, level, total_matching, returned, truncated, offset, n_significant, by_experiment, by_direction, by_omics_type, by_background_mode, cluster_summary, top_clusters_by_min_padj, top_pathways_by_padj, not_found, not_matched, warnings, no_expression, not_found_experiments, term_validation, clusters_skipped, enrichment_params, filters_applied, trust_axes, background_filtered, interpro_type, module_type, results
```

- **organism_name** (string): Single organism
- **ontology** (string): Ontology used
- **level** (int | None): Hierarchy level used (or None for term_ids-only)
- **total_matching** (int): Rows pageable under the active `include_nonsignificant` filter, pre-offset/limit: all Fisher tests run when True, or just `n_significant` when False (the default) — so an empty `results` page always means total_matching=0.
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
- **top_pathways_by_padj** (list[PathwayEnrichmentTopPathway]): Top 10 pathways ranked by p_adjust ascending across all clusters — a genuine top-10 in both summary and detail calls (unlike `by_experiment`, `summary=True` does not expand this list).
- **not_found** (list[string]): Requested experiment_ids absent from KG
- **not_matched** (list[string]): Experiment IDs found but wrong organism
- **warnings** (list[string]): Diagnostic strings: tested experiments that carry data caveats, those whose values the KG changed from the paper (fold_change_provenance), and experiments with no known table_scope (tested against the organism under 'auto'). [] when clean.
- **no_expression** (list[string]): Experiments matching organism but with no DE rows
- **not_found_experiments** (list[string]): experiment_ids absent from the KG (partial-batch bucket; raises instead when every requested experiment_id lands here).
- **term_validation** (PathwayEnrichmentTermValidation): Namespaced passthrough of term_id validation from genes_by_ontology
- **clusters_skipped** (list[PathwayEnrichmentClusterSkipped]): Clusters that produced no rows, with reason
- **enrichment_params** (object | None): ORA parameters used for this call. See docs://analysis/enrichment.
- **filters_applied** (object): Echo of the trust filters actually set on this call. See docs://analysis/annotation_evidence.
- **trust_axes** (object): Trust axes the chosen ontology carries, e.g. {'tcdb': ['sources','evidence','tier']} (TCDB has no evidence_score).
- **background_filtered** (bool): True when a trust filter narrowed the background.
- **interpro_type** (string | None): Echo of the interpro_type stratum used (sparse: only when ontology='interpro').
- **module_type** (string | None): Echo of the module_type filter used; null when none was given (kegg_module only).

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
| background_mode | string \| None (optional) | Background this test used: 'table_scope' (genes the DE table lists), 'organism' (whole genome), 'annotated' or 'explicit'. Under background='auto' a full table uses 'table_scope', a significant-only or filtered table 'organism'. |
| treatment_type | list[string] \| None (optional) | Treatment-type tags |
| background_factors | list[string] \| None (optional) | Background-condition tags |
| is_time_course | bool \| None (optional) | True for time-course experiments |
| growth_phase | string \| None (optional) | Physiological state of the culture at this time point. Time-point-level, not gene-specific. |
| term_id | string | Ontology term ID |
| term_name | string | Ontology term display name |
| level | int \| None (optional) | Hierarchy depth of the term (0 = root) |
| is_informative | bool | True if the KG does not flag the term uninformative. Always present; with the default informative_only=True every row is True — pass informative_only=False to see uninformative terms. |
| tree | string \| None (optional) | BRITE tree name (sparse: BRITE only) |
| tree_code | string \| None (optional) | BRITE tree code (sparse: BRITE only) |
| module_type | string \| None (optional) | KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only. |
| gene_ratio | string | 'k/n' string — DE genes in pathway over total DE genes in cluster (clusterProfiler: GeneRatio) |
| gene_ratio_numeric | float | k/n as float |
| bg_ratio | string | 'M/N' string — pathway members over background size (clusterProfiler: BgRatio) |
| bg_ratio_numeric | float | M/N as float |
| rich_factor | float | k/M — fraction of pathway's background members that are DE (clusterProfiler: RichFactor) |
| fold_enrichment | float | (k/n) / (M/N) — observed over null (clusterProfiler: FoldEnrichment) |
| pvalue | float | Fisher-exact p-value (one-sided enrichment) |
| p_adjust | float | Benjamini-Hochberg FDR over the family set by p_adjust_across: all terms in this table × time point × direction ('terms') or this term across all tables ('tables'). clusterProfiler: p.adjust |
| count | int | k — DE genes in pathway (clusterProfiler: Count) |
| bg_count | int | M — pathway members in cluster's background |
| signed_score | float | sign * -log10(p_adjust); sign from direction (up: +, down: -) |
| foreground_gene_ids | list[string] \| None (optional) | Verbose only: the k DE genes in this pathway (clusterProfiler: geneID split) |
| background_gene_ids | list[string] \| None (optional) | Verbose only: pathway members in background NOT in DE set (non-overlapping complement) |

### `informative_only` filter

When True (default), exclude ontology terms flagged uninformative
in the KG (e.g. GO root go:0008150, catch-all Cyanorak / TIGR roles,
KEGG KOs named "uncharacterized protein"). Term-side filter — never
restricts the gene set, background, or DE inputs. Pass False to
include uninformative terms; per-row `is_informative` still surfaces
in either mode. KEGG is flagged at KO level (catch-all KOs) and at
pathway level (the global / overview maps, `ko01100` and kin), so a
`level=2` KEGG run loses those rows under the default.

See `docs://analysis/enrichment` (section "Informative-only filtering")
for rationale, Fisher denominator behavior, and opt-out guidance.


### Cluster naming

Cluster IDs returned in `results[].cluster` follow the canonical format:

```
{experiment_id}|{timepoint}|{direction}
```

Example: `10.64898/2026.04.15.718746_extended_light_med4|14h|down`.

Time point handling: experiments without time points (single-condition
studies) render the timepoint slot as the literal string `"NA"` —
e.g. `<experiment_id>|NA|up`.

Drill-down accessors take the cluster string verbatim:

```python
result.explain("10.64898/2026.04.15.718746_extended_light_med4|14h|down", "cyanorak.role:J")
result.overlap_genes("10.64898/2026.04.15.718746_extended_light_med4|14h|down", "cyanorak.role:J")
```


## Few-shot examples

### Example 1: Single experiment, default direction=both

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="cyanorak_role", level=1)
```

### Example 2: Multi-experiment compareCluster analog (10 experiments in one call)

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_proteomics_axenic", "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic", "10.1128/spectrum.03275-22_dark_low_glucose_med4_proteomics", "10.1128/spectrum.03275-22_dark_high_glucose_med4_proteomics", "10.1128/spectrum.03275-22_light_low_glucose_med4_proteomics", "10.1128/spectrum.03275-22_light_high_glucose_med4_proteomics", "10.3389/fmicb.2022.1038136_salt_low_salinity_acclimation_28_med4_rnaseq", "10.1038/ismej.2017.88_nitrogen_stress_ndepleted_pro99_medium_med4_rnaseq", "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_dark", "10.1371/journal.pone.0165375_viral_phage_phm2_lysate_med4_rnaseq_light"], ontology="cyanorak_role", level=1)
```

### Example 3: Summary-only (envelope, no rows)

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="cyanorak_role", level=1, summary=True)
```

### Example 4: Scope to specific pathways at a level

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="cyanorak_role", level=1, term_ids=["cyanorak.role:J", "cyanorak.role:K"])
```

### Example 5: BRITE tree-scoped enrichment (transporters)

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="brite", tree="transporters", level=1)
```

### Example 6: From landscape to enrichment

```
Step 1: ontology_landscape(organism="MED4", experiment_ids=[...])
        → pick an (ontology, level) by relevance_rank

Step 2: pathway_enrichment(organism="MED4", experiment_ids=[...], ontology=<picked>, level=<picked>)
        → Fisher ORA results
```

### Example 7: Hand-curated DAG-ontology panel via search_ontology + term_ids

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="go_bp", term_ids=["go:0071941", "go:0071705"])
```

### Example 8: InterPro enrichment scoped to one type

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="interpro", interpro_type="HOMOLOGOUS_SUPERFAMILY", level=0)
```

### Example 9: KEGG module enrichment (module ORA, level=3)

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="kegg_module", level=3)
```

*Modules are small functional units, so a hit names a specific route rather than a large pathway map. Rows carry `module_type`; pass `module_type='pathway'` to test routes only (signature modules are marker sets). Genes reach modules through their KO, so the module gene sets re-partition the same KOs as `ontology='kegg'`.*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "ontology": "kegg_module",
  "level": 3,
  "total_matching": 5,
  "returned": 5,
  "truncated": false,
  "offset": 0,
  "n_significant": 5,
  "by_experiment": [
    {
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "n_tests": 110,
      "n_significant": 5,
      "n_clusters": 2
    }
  ],
  "...": "8 empty fields omitted",
  "by_direction": [
    {"direction": "down", "n_tests": 55, "n_significant": 4},
    {"direction": "up", "n_tests": 55, "n_significant": 1}
  ],
  "by_omics_type": [{"omics_type": "RNASEQ", "n_tests": 110, "n_significant": 5}],
  "by_background_mode": [{"background_mode": "table_scope", "n_tests": 110, "n_significant": 5}],
  "cluster_summary": {
    "n_clusters": 2,
    "n_tests_min": 55,
    "n_tests_median": 55.0,
    "n_tests_max": 55,
    "n_significant_min": 1,
    "n_significant_median": 2.5,
    "...": "+4 more"
  },
  "top_clusters_by_min_padj": [
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "n_tests": 55,
      "n_significant": 4,
      "universe_size": 1849,
      "min_padj": 0.001366135633039138
    },
    ...
  ],
  "top_pathways_by_padj": [
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "term_id": "kegg.module:M00157",
      "term_name": "F-type ATPase, prokaryotes and chloroplasts",
      "p_adjust": 0.001366135633039138,
      "signed_score": -2.8645061807743475
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|up",
      "term_id": "kegg.module:M00145",
      "term_name": "NAD(P)H:quinone oxidoreductase, chloroplasts and cyanobacteria",
      "p_adjust": 0.004379359722616209,
      "signed_score": 2.3585893801947573
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "term_id": "kegg.module:M00163",
      "term_name": "Photosystem I",
      "p_adjust": 0.015779648727325214,
      "signed_score": -1.8019026689011437
    },
    ...
  ],
  "not_found": [],
  "not_matched": [],
  "term_validation": {"not_found": [], "wrong_ontology": [], "wrong_level": [], "filtered_out": [], "resolved_aliases": {}},
  "enrichment_params": {
    "organism": "MED4",
    "ontology": "kegg_module",
    "level": 3,
    "term_ids": null,
    "tree": null,
    "informative_only": true,
    "...": "+22 more"
  },
  "trust_axes": {"kegg_module": ["sources", "evidence"]},
  "background_filtered": false,
  "results": [
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "background_mode": "table_scope",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "growth_phase": "death",
      "term_id": "kegg.module:M00157",
      "term_name": "F-type ATPase, prokaryotes and chloroplasts",
      "level": 3,
      "is_informative": true,
      "module_type": "pathway",
      "gene_ratio": "9/572",
      "gene_ratio_numeric": 0.015734265734265736,
      "bg_ratio": "9/1849",
      "bg_ratio_numeric": 0.0048674959437533805,
      "rich_factor": 1.0,
      "fold_enrichment": 3.2325174825174825,
      "pvalue": 2.4838829691620687e-05,
      "p_adjust": 0.001366135633039138,
      "count": 9,
      "bg_count": 9,
      "signed_score": -2.8645061807743475
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|up",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "up",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "background_mode": "table_scope",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "growth_phase": "death",
      "term_id": "kegg.module:M00145",
      "term_name": "NAD(P)H:quinone oxidoreductase, chloroplasts and cyanobacteria",
      "level": 3,
      "is_informative": true,
      "module_type": "pathway",
      "gene_ratio": "12/551",
      "gene_ratio_numeric": 0.021778584392014518,
      "bg_ratio": "15/1849",
      "bg_ratio_numeric": 0.008112493239588967,
      "rich_factor": 0.8,
      "fold_enrichment": 2.684573502722323,
      "pvalue": 7.962472222938561e-05,
      "p_adjust": 0.004379359722616209,
      "count": 12,
      "bg_count": 15,
      "signed_score": 2.3585893801947573
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "background_mode": "table_scope",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "growth_phase": "death",
      "term_id": "kegg.module:M00163",
      "term_name": "Photosystem I",
      "level": 3,
      "is_informative": true,
      "module_type": "pathway",
      "gene_ratio": "6/572",
      "gene_ratio_numeric": 0.01048951048951049,
      "bg_ratio": "6/1849",
      "bg_ratio_numeric": 0.003244997295835587,
      "rich_factor": 1.0,
      "fold_enrichment": 3.2325174825174825,
      "pvalue": 0.0008607081123995571,
      "p_adjust": 0.015779648727325214,
      "count": 6,
      "bg_count": 6,
      "signed_score": -1.8019026689011437
    },
    ...
  ]
}
```

### Example 10: Partial-coverage ontology: annotated background, BH across tables

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_dark", "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected"], ontology="tigr_role", level=0, background="annotated", p_adjust_across="tables")
```

*TIGR roles cover only part of the genome, so `background='annotated'` keeps only genes with at least one TIGR role edge (intersected with the 'auto' background); every row's `background_mode` reads `annotated`. `p_adjust_across='tables'` runs BH for each role across every table × time point × direction of the call, so adding experiments changes `p_adjust`; the choice is echoed in `enrichment_params`.*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "ontology": "tigr_role",
  "level": 0,
  "total_matching": 3,
  "returned": 3,
  "truncated": false,
  "offset": 0,
  "n_significant": 3,
  "by_experiment": [
    {
      "experiment_id": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected",
      "name": "MED4 Constant dark vs Constant light (90 µE m-2 s-1) in phage P-HM2 infected cultures (RNASEQ)",
      "omics_type": "RNASEQ",
      "table_scope": "significant_only",
      "treatment_type": ["light"],
      "background_factors": ["viral"],
      "is_time_course": true,
      "n_tests": 120,
      "n_significant": 2,
      "n_clusters": 8
    },
    ...
  ],
  "...": "7 empty fields omitted",
  "by_direction": [
    {"direction": "down", "n_tests": 105, "n_significant": 3},
    {"direction": "up", "n_tests": 120, "n_significant": 0}
  ],
  "by_omics_type": [{"omics_type": "RNASEQ", "n_tests": 225, "n_significant": 3}],
  "by_background_mode": [{"background_mode": "annotated", "n_tests": 225, "n_significant": 3}],
  "cluster_summary": {
    "n_clusters": 15,
    "n_tests_min": 15,
    "n_tests_median": 15.0,
    "n_tests_max": 15,
    "n_significant_min": 0,
    "n_significant_median": 0.0,
    "...": "+4 more"
  },
  "top_clusters_by_min_padj": [
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected|0.5h post-inoculatio...",
      "experiment_id": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected",
      "name": "MED4 Constant dark vs Constant light (90 µE m-2 s-1) in phage P-HM2 infected cultures (RNASEQ)",
      "timepoint": "0.5h post-inoculation",
      "timepoint_hours": 0.5,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "significant_only",
      "treatment_type": ["light"],
      "background_factors": ["viral"],
      "is_time_course": true,
      "n_tests": 15,
      "n_significant": 1,
      "universe_size": 1165,
      "min_padj": 5.5063875519635866e-08
    },
    ...
  ],
  "top_pathways_by_padj": [
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected|0.5h post-inoculatio...",
      "term_id": "tigr.role:cellular_processes",
      "term_name": "Cellular processes",
      "p_adjust": 5.5063875519635866e-08,
      "signed_score": -7.259133225242722
    },
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected|8.5h post-inoculatio...",
      "term_id": "tigr.role:purines_pyrimidines_nucleosides_and_nucleotides",
      "term_name": "Purines, pyrimidines, nucleosides, and nucleotides",
      "p_adjust": 0.00028851724554940407,
      "signed_score": -3.539828222636154
    },
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_dark|8.5h post-inoculation|down",
      "term_id": "tigr.role:purines_pyrimidines_nucleosides_and_nucleotides",
      "term_name": "Purines, pyrimidines, nucleosides, and nucleotides",
      "p_adjust": 0.002779321335541725,
      "signed_score": -2.556061238690455
    },
    ...
  ],
  "not_found": [],
  "not_matched": [],
  "term_validation": {"not_found": [], "wrong_ontology": [], "wrong_level": [], "filtered_out": [], "resolved_aliases": {}},
  "clusters_skipped": [
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_dark|1.5h post-inoculation|down",
      "reason": "empty_gene_set"
    },
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected|0.5h post-inoculatio...",
      "reason": "empty_gene_set"
    },
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected|1.5h post-inoculatio...",
      "reason": "empty_gene_set"
    }
  ],
  "enrichment_params": {
    "organism": "MED4",
    "ontology": "tigr_role",
    "level": 0,
    "term_ids": null,
    "tree": null,
    "informative_only": true,
    "...": "+22 more"
  },
  "trust_axes": {"tigr_role": ["sources", "evidence"]},
  "background_filtered": false,
  "results": [
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected|0.5h post-inoculatio...",
      "experiment_id": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected",
      "name": "MED4 Constant dark vs Constant light (90 µE m-2 s-1) in phage P-HM2 infected cultures (RNASEQ)",
      "timepoint": "0.5h post-inoculation",
      "timepoint_hours": 0.5,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "significant_only",
      "background_mode": "annotated",
      "treatment_type": ["light"],
      "background_factors": ["viral"],
      "is_time_course": true,
      "growth_phase": "infected",
      "term_id": "tigr.role:cellular_processes",
      "term_name": "Cellular processes",
      "level": 0,
      "is_informative": true,
      "gene_ratio": "8/8",
      "gene_ratio_numeric": 1.0,
      "bg_ratio": "106/1165",
      "bg_ratio_numeric": 0.09098712446351931,
      "rich_factor": 0.07547169811320754,
      "fold_enrichment": 10.99056603773585,
      "pvalue": 3.670925034642391e-09,
      "p_adjust": 5.5063875519635866e-08,
      "count": 8,
      "bg_count": 106,
      "signed_score": -7.259133225242722
    },
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected|8.5h post-inoculatio...",
      "experiment_id": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected",
      "name": "MED4 Constant dark vs Constant light (90 µE m-2 s-1) in phage P-HM2 infected cultures (RNASEQ)",
      "timepoint": "8.5h post-inoculation",
      "timepoint_hours": 8.5,
      "timepoint_order": 5,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "significant_only",
      "background_mode": "annotated",
      "treatment_type": ["light"],
      "background_factors": ["viral"],
      "is_time_course": true,
      "growth_phase": "infected",
      "term_id": "tigr.role:purines_pyrimidines_nucleosides_and_nucleotides",
      "term_name": "Purines, pyrimidines, nucleosides, and nucleotides",
      "level": 0,
      "is_informative": true,
      "gene_ratio": "7/21",
      "gene_ratio_numeric": 0.3333333333333333,
      "bg_ratio": "53/1165",
      "bg_ratio_numeric": 0.045493562231759654,
      "rich_factor": 0.1320754716981132,
      "fold_enrichment": 7.327044025157233,
      "pvalue": 1.923448303662694e-05,
      "p_adjust": 0.00028851724554940407,
      "count": 7,
      "bg_count": 53,
      "signed_score": -3.539828222636154
    },
    {
      "cluster": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_dark|8.5h post-inoculation|down",
      "experiment_id": "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_dark",
      "name": "MED4 Constant dark vs Constant light (90 µE m-2 s-1) in uninfected cultures (spent medium, no pha...",
      "timepoint": "8.5h post-inoculation",
      "timepoint_hours": 8.5,
      "timepoint_order": 4,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "significant_only",
      "background_mode": "annotated",
      "treatment_type": ["light"],
      "background_factors": ["axenic"],
      "is_time_course": true,
      "growth_phase": "acute_stress",
      "term_id": "tigr.role:purines_pyrimidines_nucleosides_and_nucleotides",
      "term_name": "Purines, pyrimidines, nucleosides, and nucleotides",
      "level": 0,
      "is_informative": true,
      "gene_ratio": "6/23",
      "gene_ratio_numeric": 0.2608695652173913,
      "bg_ratio": "53/1165",
      "bg_ratio_numeric": 0.045493562231759654,
      "rich_factor": 0.11320754716981132,
      "fold_enrichment": 5.7342083675143565,
      "pvalue": 0.00037057617807223,
      "p_adjust": 0.002779321335541725,
      "count": 6,
      "bg_count": 53,
      "signed_score": -2.556061238690455
    }
  ]
}
```

### Example 11: MEROPS enrichment restricted to peptidase calls (call_class)

```example-call
pathway_enrichment(organism="MIT1002", experiment_ids=["10.1093/ismeco/ycae131_darkness_darktolerant_coculture_under_1311_mit1002_rnaseq"], ontology="merops", call_class=["peptidase"], level=0)
```

*call_class shapes the TERM2GENE mapping and the background identically (both go through the same gene->leaf MATCH), so foreground and background stay apples-to-apples. Omitting call_class tests nonpeptidase_homolog rows alongside real peptidases, inflating clan term sizes with catalytically-dead hits. Pick the experiment with list_experiments(organism='MIT1002', omics_type='rnaseq') — a MIT9301 metabolomics experiment passed here would return 0 rows.*

### Example 12: Trust-filtered TCDB enrichment (evidence; TCDB gene sets are gated)

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="tcdb", level=2, evidence=["homology"])
```

*TCDB TERM2GENE uses gated edges only (`tcdb_gate` direct or annotated), so each family's gene set matches its `gene_count`; weak below-gate DIAMOND hits never enter enrichment. The trust filters shape the gene sets and the background identically: here DIAMOND calls only (`evidence=['homology']` drops the eggNOG rows). Gated rows are tier 1, 2 or null, so `max_tier=2` changes nothing here; `max_tier=1` keeps tier-1 calls (plus tier-null eggNOG rows unless `evidence` drops them). TCDB has no evidence score, so `min_evidence_score` raises; `tcdb_call=[...]` restricts by call kind.*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "ontology": "tcdb",
  "level": 2,
  "total_matching": 4,
  "returned": 4,
  "truncated": false,
  "offset": 0,
  "n_significant": 4,
  "by_experiment": [
    {
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "n_tests": 16,
      "n_significant": 4,
      "n_clusters": 2
    }
  ],
  "...": "7 empty fields omitted",
  "by_direction": [
    {"direction": "down", "n_tests": 8, "n_significant": 3},
    {"direction": "up", "n_tests": 8, "n_significant": 1}
  ],
  "by_omics_type": [{"omics_type": "RNASEQ", "n_tests": 16, "n_significant": 4}],
  "by_background_mode": [{"background_mode": "table_scope", "n_tests": 16, "n_significant": 4}],
  "cluster_summary": {
    "n_clusters": 2,
    "n_tests_min": 8,
    "n_tests_median": 8.0,
    "n_tests_max": 8,
    "n_significant_min": 1,
    "n_significant_median": 2.0,
    "...": "+4 more"
  },
  "top_clusters_by_min_padj": [
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "n_tests": 8,
      "n_significant": 3,
      "universe_size": 1849,
      "min_padj": 0.0004830036897397715
    },
    ...
  ],
  "top_pathways_by_padj": [
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "term_id": "tcdb:3.E.2",
      "term_name": "The Photosynthetic Reaction Center (PRC) Family",
      "p_adjust": 0.0004830036897397715,
      "signed_score": -3.3160495515932045
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "term_id": "tcdb:5.B.4",
      "term_name": "The Plant Photosystem I Supercomplex (PSI) Family",
      "p_adjust": 0.0010573213057366237,
      "signed_score": -2.975793016378565
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "term_id": "tcdb:3.A.2",
      "term_name": "The H+- or Na+-translocating F-type, V-type and A-type ATPase (F-ATPase) Superfamily",
      "p_adjust": 0.0022952216330654855,
      "signed_score": -2.639175371403444
    },
    ...
  ],
  "not_found": [],
  "not_matched": [],
  "term_validation": {"not_found": [], "wrong_ontology": [], "wrong_level": [], "filtered_out": [], "resolved_aliases": {}},
  "enrichment_params": {
    "organism": "MED4",
    "ontology": "tcdb",
    "level": 2,
    "term_ids": null,
    "tree": null,
    "informative_only": true,
    "...": "+22 more"
  },
  "filters_applied": {"evidence": ["homology"]},
  "trust_axes": {"tcdb": ["sources", "evidence", "tier"]},
  "background_filtered": true,
  "results": [
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "background_mode": "table_scope",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "growth_phase": "death",
      "term_id": "tcdb:3.E.2",
      "term_name": "The Photosynthetic Reaction Center (PRC) Family",
      "level": 2,
      "is_informative": true,
      "gene_ratio": "10/572",
      "gene_ratio_numeric": 0.017482517482517484,
      "bg_ratio": "11/1849",
      "bg_ratio_numeric": 0.005949161709031909,
      "rich_factor": 0.9090909090909091,
      "fold_enrichment": 2.938652256834075,
      "pvalue": 6.037546121747144e-05,
      "p_adjust": 0.0004830036897397715,
      "count": 10,
      "bg_count": 11,
      "signed_score": -3.3160495515932045
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "background_mode": "table_scope",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "growth_phase": "death",
      "term_id": "tcdb:5.B.4",
      "term_name": "The Plant Photosystem I Supercomplex (PSI) Family",
      "level": 2,
      "is_informative": true,
      "gene_ratio": "7/572",
      "gene_ratio_numeric": 0.012237762237762238,
      "bg_ratio": "7/1849",
      "bg_ratio_numeric": 0.0037858301784748512,
      "rich_factor": 1.0,
      "fold_enrichment": 3.2325174825174825,
      "pvalue": 0.0002643303264341559,
      "p_adjust": 0.0010573213057366237,
      "count": 7,
      "bg_count": 7,
      "signed_score": -2.975793016378565
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "background_mode": "table_scope",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "growth_phase": "death",
      "term_id": "tcdb:3.A.2",
      "term_name": "The H+- or Na+-translocating F-type, V-type and A-type ATPase (F-ATPase) Superfamily",
      "level": 2,
      "is_informative": true,
      "gene_ratio": "6/572",
      "gene_ratio_numeric": 0.01048951048951049,
      "bg_ratio": "6/1849",
      "bg_ratio_numeric": 0.003244997295835587,
      "rich_factor": 1.0,
      "fold_enrichment": 3.2325174825174825,
      "pvalue": 0.0008607081123995571,
      "p_adjust": 0.0022952216330654855,
      "count": 6,
      "bg_count": 6,
      "signed_score": -2.639175371403444
    },
    ...
  ]
}
```

### Example 13: Read enrichment_params — what was actually tested

```example-call
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="cyanorak_role", level=1, summary=True)
```

*`enrichment_params` echoes every input plus the derived sizes: `term2gene_row_count` / `n_unique_terms` (the TERM2GENE actually fed to Fisher, after `informative_only` and the size filter), `n_clusters_input` / `n_clusters_tested` / `n_clusters_skipped` (with `clusters_skipped[]` naming the reason, e.g. `no_pathways_in_size_range`), `background_mode`, `filters_applied`, `trust_axes`. Diff this block between two runs before comparing p-values.*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "ontology": "cyanorak_role",
  "level": 1,
  "total_matching": 9,
  "returned": 0,
  "truncated": true,
  "offset": 0,
  "n_significant": 9,
  "by_experiment": [
    {
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "n_tests": 134,
      "n_significant": 9,
      "n_clusters": 2
    }
  ],
  "...": "8 empty fields omitted",
  "by_direction": [
    {"direction": "down", "n_tests": 67, "n_significant": 7},
    {"direction": "up", "n_tests": 67, "n_significant": 2}
  ],
  "by_omics_type": [{"omics_type": "RNASEQ", "n_tests": 134, "n_significant": 9}],
  "by_background_mode": [{"background_mode": "table_scope", "n_tests": 134, "n_significant": 9}],
  "cluster_summary": {
    "n_clusters": 2,
    "n_tests_min": 67,
    "n_tests_median": 67.0,
    "n_tests_max": 67,
    "n_significant_min": 2,
    "n_significant_median": 4.5,
    "...": "+4 more"
  },
  "top_clusters_by_min_padj": [
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic",
      "name": "MED4 axenic, PRO99-lowN nutrient starvation vs PRO99-lowN exponential growth (RNASEQ)",
      "timepoint": "day 14",
      "timepoint_hours": 336.0,
      "timepoint_order": 1,
      "direction": "down",
      "omics_type": "RNASEQ",
      "table_scope": "all_detected_genes",
      "treatment_type": ["nitrogen"],
      "background_factors": ["axenic", "light"],
      "is_time_course": false,
      "n_tests": 67,
      "n_significant": 7,
      "universe_size": 1849,
      "min_padj": 5.10897928140805e-14
    },
    ...
  ],
  "top_pathways_by_padj": [
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "term_id": "cyanorak.role:K.2",
      "term_name": "Protein synthesis > Ribosomal proteins: synthesis and modification",
      "p_adjust": 5.10897928140805e-14,
      "signed_score": -13.291665858521181
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "term_id": "cyanorak.role:J.8",
      "term_name": "Photosynthesis and respiration > Photosystem II",
      "p_adjust": 6.038588701939688e-05,
      "signed_score": -4.219064549885155
    },
    {
      "cluster": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic|day 14|down",
      "term_id": "cyanorak.role:J.1",
      "term_name": "Photosynthesis and respiration > ATP synthase",
      "p_adjust": 0.00016973650268072902,
      "signed_score": -3.7702247504456174
    },
    ...
  ],
  "not_found": [],
  "not_matched": [],
  "term_validation": {"not_found": [], "wrong_ontology": [], "wrong_level": [], "filtered_out": [], "resolved_aliases": {}},
  "enrichment_params": {
    "organism": "MED4",
    "ontology": "cyanorak_role",
    "level": 1,
    "term_ids": null,
    "tree": null,
    "informative_only": true,
    "min_gene_set_size": 5,
    "max_gene_set_size": 500,
    "pvalue_cutoff": 0.05,
    "include_nonsignificant": false,
    "background_mode": "auto",
    "experiment_ids": ["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"],
    "direction": "both",
    "significant_only": true,
    "timepoint_filter": null,
    "growth_phases": null,
    "n_clusters_input": 2,
    "n_clusters_tested": 2,
    "n_clusters_skipped": 0,
    "term2gene_row_count": 1487,
    "n_unique_terms": 106,
    "multitest_method": "fdr_bh",
    "p_adjust_across": "terms",
    "filters_applied": {},
    "trust_axes": {"cyanorak_role": ["sources", "evidence"]},
    "background_filtered": false,
    "interpro_type": null,
    "module_type": null
  },
  "trust_axes": {"cyanorak_role": ["sources", "evidence"]},
  "background_filtered": false,
  "results": []
}
```

## Chaining patterns

```
DE-anchored ORA: pathway_enrichment tests DE gene sets per experiment × time point × direction; the sibling cluster_enrichment runs the same Fisher + BH test over a clustering analysis's cluster membership (no direction), and gene_set_enrichment runs the same DE test over your own gene sets. Same row/envelope shape.
ontology_landscape → pathway_enrichment(ontology=..., level=N) — pathway_enrichment builds the gene sets itself; use genes_by_ontology(level=N) only to inspect them
Your own gene list (e.g. genes_by_ontology(term_ids=[...]) or a hand-picked set) → gene_set_enrichment(gene_sets={name: [locus_tags]}) — the same DE test with your sets in place of ontology terms
pathway_enrichment → gene_overview
differential_expression_by_gene → pathway_enrichment
de_table_qc(locus_tags=[...]) → pathway_enrichment(experiment_ids=[<kept tables>]) — choose the DE tables (caveats, table statistics) before testing
pathway_enrichment(ontology='kegg', ...) → list_metabolites(pathway_ids=[<enriched_pathway_id>]) — inspect the chemistry of an enriched KEGG pathway (compound-anchored membership, distinct from the gene-KO membership the enrichment used). See docs://analysis/metabolites for the pathway-anchor disambiguation.
pathway_enrichment(ontology='kegg_module', level=3) → kegg_module_completeness(organism=..., module_ids=[enriched term_ids]) — module ORA tests gene sets; this says whether the enriched route is complete in the genome
See `docs://analysis/enrichment` for the full methodology and the `informative_only` filter semantics.
ontology_landscape(ontology='interpro') → pathway_enrichment(ontology='interpro', interpro_type=..., level=...) — pick the InterPro type before enrichment; the param is required.
See `docs://analysis/annotation_evidence` for the trust-axis registry (which filters apply to which ontology) and rank-vs-filter guidance for evidence_score.
```

## Common mistakes

- pathway_enrichment is DE-anchored (needs `experiment_ids`); for a clustering analysis use `cluster_enrichment(analysis_id=...)`, for your own gene sets against DE tables use `gene_set_enrichment(gene_sets=...)`; for ortholog groups or any non-DE list use the Python `fisher_ora(EnrichmentInputs(...), term2gene)` primitive (see docs://analysis/enrichment).

- No rows ≠ nothing tested: read `n_significant`, always the full tested-set count (also recoverable per-experiment from `by_experiment[].n_tests`). Default `limit=25` + `include_nonsignificant=False` return only significant rows (`p_adjust < pvalue_cutoff`); `total_matching` then counts just that pageable subset (== `n_significant`), so an empty `results` page always means `total_matching=0`. Pass `include_nonsignificant=True` to page through every tested row — `total_matching` then covers all of them; `n_significant` is unaffected either way.

- In Python, `include_nonsignificant` defaults to True: `result.results` holds every test, p = 1 rows included; filter on `p_adjust < pvalue_cutoff` yourself. The MCP default is False (significant rows only); `n_significant` counts the same either way.

- `informative_only=True` (default) changes the tested term set, and with it the BH-adjusted p-values. For results comparable to a run that kept every term, pass `informative_only=False` and post-filter on `is_informative`. See docs://analysis/enrichment.

- `informative_only=True` shrinks the TERM2GENE mapping, and `enrichment_params.term2gene_row_count` shows by how much (for MED4 KEGG at `level=3`, a few dozen catch-all KO rows drop out under the default). Compare `enrichment_params` across runs before comparing p-values. For KEGG the flag also covers the global / overview maps (`kegg.pathway:ko01100` and kin), so a `level=2` run drops those rows too.

- Default background is `'auto'`, chosen per table: a full table (`table_scope` = `all_detected_genes`) tests against the genes it lists at that time point; a table that lists only selected genes (significant-only or filtered) tests against the organism's genes, because its own rows are only up + down genes and an up test would ask up vs up + down. Read `background_mode` on each row (`table_scope` or `organism`) and `by_background_mode` in the envelope. `background='table_scope'` uses the listed genes for every table, including selected ones. `'annotated'` keeps only genes with at least one edge in the chosen ontology (same trust filters / `tree` / `interpro_type` / `module_type` / `informative_only` as the gene sets) — use it when coverage is partial, e.g. `tigr_role`. It is intersected with the `'auto'` background; pass `level=` with it. See `docs://analysis/enrichment` for the full methodology note.

- By default (`p_adjust_across='terms'`) BH runs per test set (one experiment × time point × direction) over its terms, NOT across tables. `p_adjust_across='tables'` instead corrects each term across every table × time point × direction in the call, so adding experiments changes `p_adjust`. The choice is echoed in `enrichment_params`.

- Single-organism enforced. Run separate calls per organism.

- A `warnings` entry naming experiments with data caveats means some tested gene sets come from DE tables with a known problem — a table whose conditions were not normalized to each other, for instance, puts most genes in one direction and inflates that direction's gene set. Meanings: list_filter_values(filter_type='data_caveats'); choose tables first with de_table_qc or list_experiments(exclude_data_caveats=[...]). Only experiments that produced tests are named. A second entry names experiments whose values the KG changed from the paper (`fold_change_provenance`: significance_rule_differs_from_paper, sign_reversed_by_kg, adjusted_p_value_is_significance_mark) — counts or signs there differ from the paper's own table; meanings: de_table_qc `provenance_descriptions`.

- Time points aren't comparable across experiments — `T0` in exp1 ≠ `T0` in exp2. That's why there's no `by_timepoint` breakdown.

- At least one of `level` or `term_ids` must be provided (matches `genes_by_ontology`).

- `min/max_gene_set_size` here counts a pathway's members within each test's background (one table × time point × direction; clusterProfiler's M). This differs from `ontology_landscape`'s filter, which is organism-scoped. A pathway may be tested against one table and dropped for another when the background is a table's listed genes.

- `ontology='brite'` requires `tree=` (raises without it). Pick a specific level: `level=1` (BRITE category) or `level=2` (BRITE sub-category) are the most useful. Use `list_filter_values('brite_tree')` to discover trees → `ontology_landscape(ontology='brite', tree=...)` to pick level → `pathway_enrichment(ontology='brite', tree=..., level=...)` for enrichment.

```mistake
pathway_enrichment(..., background='genome')  # not a valid string
```

```correction
pathway_enrichment(..., background='organism')  # or 'auto' (default), 'table_scope', 'annotated', or a locus_tag list
```

```mistake
pathway_enrichment(..., ontology='interpro', level=0)  # missing interpro_type — raises
```

```correction
pathway_enrichment(..., ontology='interpro', interpro_type='HOMOLOGOUS_SUPERFAMILY', level=0)
```

- growth_phase is a time-point-level condition describing the culture's physiological state at sampling — NOT a gene-specific property

- For DAG ontologies (`go_*`), `level=N`-only enrichment silently drops biologically-meaningful terms at heterogeneous depths. For narrow research questions, hand-curate a `term_ids` panel via `search_ontology(ontology='go_bp', search_text=...)` and pass it directly. Use `level` only when surveying a whole branch.

- `ontology='kegg_module', level=3` is module ORA. `module_type` is optional (unlike `interpro_type`): the default pools routes and signature marker sets, which is valid; pass `module_type='pathway'` to test routes only. Never mix module levels in one run. See docs://ontologies/kegg_module.

- `ontology='interpro'` requires `interpro_type` — one of `FAMILY`, `DOMAIN`, `HOMOLOGOUS_SUPERFAMILY`, `REPEAT`, `CONSERVED_SITE`, `ACTIVE_SITE`, `BINDING_SITE`, `PTM`. Omitting it raises. Check sizing per type via `ontology_landscape(organism=..., ontology='interpro')` first.

- Trust filters (`sources`, `evidence`, `max_tier`, `min_evidence_score`, `call_class`, `tcdb_call`) shape the TERM2GENE mapping fed to Fisher, not the row output — they change which (gene × term) pairs are tested, applied identically to foreground and background. Defaults are `None` and never filter. `min_evidence_score` is the only numeric cutoff; there is no filter on native scalars (`evalue`, `bit_score`, `confidence_score`, ...). See `docs://analysis/annotation_evidence`.

- MEROPS `call_class=['peptidase']` excludes `nonpeptidase_homolog` rows (catalytically-dead homologs) from both the tested gene set and the pathway definitions — run it whenever the enrichment question is about peptidase activity, not sequence homology to a peptidase family.

- When a KEGG pathway is significantly enriched, drill into its chemistry via `list_metabolites(pathway_ids=[<term_id>])`. This answers 'what compounds does the enriched pathway involve?' — a different anchor than the gene-KO membership the enrichment is built on. The same KEGG pathway map (e.g. `kegg.pathway:ko00910` Nitrogen metabolism) reaches the same map from compound-membership vs gene-KO-membership; a gene whose KO is in pathway X may not catalyse any reaction whose metabolites are in pathway X (and vice versa). See docs://analysis/metabolites.

- Unknown `experiment_ids` and an out-of-range `level` raise `ValueError` instead of returning a vacuous empty envelope. A partial batch (some ids unknown) keeps running — the unknown ones land in `not_found_experiments`; the call only raises when EVERY requested `experiment_id` is unknown. Flat ontologies (e.g. `cog_category`) only accept `level=0`; the raise message says so.

## Package import equivalent

```python
from multiomics_explorer import pathway_enrichment

result = pathway_enrichment(organism=..., experiment_ids=..., ontology=...)
# returns EnrichmentResult; access result.results
# and accessors. Call result.to_envelope() for the
# MCP-equivalent dict shape.
# See docs://examples/pathway_enrichment.py for runnable code.
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
