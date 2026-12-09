# list_experiments

## What it does

Differential-expression and characterization experiments with per-time-point, DM and metabolomics rollups.

Use to pick experiment_ids and read their table_scope before interpreting missing DE rows; for study-level metadata use `list_publications`.
Filters: organism, coculture_partner, coculture_role, table_scope, experiment_ids, search_text, time_course_only, plus publication / condition filters.
Returns: by_organism, by_treatment_type, by_table_scope, by_control_timing, by_omics_type, by_growth_phase, not_found; one row = one experiment.
docs://tools/list_experiments; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism | string \| None | None | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'); a genus word matches every strain. See list_organisms. |
| treatment_type | list[string] \| None | None | Keep experiments with any of these treatment_type values. Values: list_filter_values('treatment_type'). |
| background_factors | list[string] \| None | None | Keep experiments with any of these background_factors. Values: list_filter_values('background_factors'). |
| growth_phases | list[string] \| None | None | Keep rows with ≥1 time point whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
| omics_type | list[string] \| None | None | Keep experiments whose omics_type is in this list. Values: list_filter_values('omics_type'). |
| publication_dois | list[string] \| None | None | Restrict to these publication DOIs. |
| coculture_partner | string \| None | None | Coculture partner organism (case-insensitive substring of any coculture_partner entry). Matches treatment AND background partners — pick one with coculture_role. E.g. 'Alteromonas', 'HOT1A3'. |
| coculture_role | string ('treatment', 'background') \| None | None | Keep experiments with a partner of this role: 'treatment' (the partner's presence is the contrast: coculture vs axenic, or phage) or 'background' (contrast is something else). With coculture_partner=, both hold for one partner. |
| search_text | string \| None | None | Free-text search on experiment name, treatment, control, experimental context, light condition and design_notes (Lucene fulltext, case-insensitive). E.g. 'continuous light', 'diel'. |
| time_course_only | bool | False | If true, return only time-course experiments (multiple time points). |
| table_scope | list[string] \| None | None | Filter by table scope — what genes the source DE table contains. Values: 'all_detected_genes', 'significant_any_timepoint', 'significant_only', 'top_n', 'filtered_subset'. E.g. ['all_detected_genes'] for fair cross-experiment comparison. |
| experiment_ids | list[string] \| None | None | Restrict to specific experiments by id (exact match). Combines with other filters via AND. `not_found` in the response lists any provided ids that did not match. |
| control_timing | list[string] \| None | None | Keep experiments whose control arm timing is one of: 'matched' (same time or growth state), 'baseline' (control sampled at another time), 'mixed'. Experiments without DE never match. Live values: list_filter_values('control_timing'). |
| compartment | string \| None | None | Keep rows in this compartment. Values: list_filter_values('compartment'). |
| data_caveats | list[string] \| None | None | Keep experiments carrying ANY of these caveats (e.g. ['fold_change_inflated_at_low_counts']). Experiments without DE never match. Values: list_filter_values('data_caveats'). |
| exclude_data_caveats | list[string] \| None | None | Drop experiments carrying ANY of these caveats (e.g. ['table_may_be_a_different_comparison']). Experiments without DE always pass. Values: list_filter_values('data_caveats'). |
| fold_change_provenance | list[string] \| None | None | Keep experiments with ANY of these provenance values (e.g. ['sign_reversed_by_kg']). Experiments without DE never match. Values: list_filter_values('fold_change_provenance'). |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| verbose | bool | False | True adds the fields listed under verbose_fields on this tool's full page, docs://tools/{tool}/full. |
| limit | int | 5 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_filter_values` for valid filter values, `list_organisms` for valid organism names.

## Response format

### Envelope

```expected-keys
total_entries, total_matching, returned, offset, truncated, by_organism, by_treatment_type, by_background_factors, by_omics_type, by_publication, by_table_scope, by_control_timing, by_cluster_type, by_growth_phase, by_value_kind, by_metric_type, by_compartment, by_coculture_role, by_data_caveat, by_fold_change_provenance, by_fold_change_type, unreviewed_count, time_course_count, score_max, score_median, not_found, warnings, results
```

- **total_entries** (int): Total experiments in the KG (unfiltered).
- **total_matching** (int): Experiments matching filters.
- **returned** (int): Number of results returned (0 when summary=true).
- **offset** (int): Offset into full result set.
- **truncated** (bool): True if results were truncated by limit or summary=true.
- **by_organism** (list[OrganismBreakdown]): Experiment counts per organism, sorted desc.
- **by_organism_truncated** (bool | None): True when the list was capped at 10 (detail and summary calls alike).
- **by_treatment_type** (list[TreatmentTypeBreakdown]): Experiment counts per treatment type, sorted desc.
- **by_treatment_type_truncated** (bool | None): True when the list was capped at 10 — `summary=True` returns the full list.
- **by_background_factors** (list[BackgroundFactorBreakdown]): Experiment counts per background factor, sorted desc.
- **by_background_factors_truncated** (bool | None): True when the list was capped at 10 — `summary=True` returns the full list.
- **by_omics_type** (list[OmicsTypeBreakdown]): Experiment counts per omics platform, sorted desc.
- **by_publication** (list[PublicationBreakdown]): Experiment counts per publication, sorted desc.
- **by_publication_truncated** (bool | None): True when the list was capped at 10 (detail and summary calls alike).
- **by_table_scope** (list[TableScopeBreakdown]): Experiment counts per table scope, sorted desc.
- **by_control_timing** (list[ControlTimingBreakdown]): Experiment counts per control_timing, sorted desc. Experiments without DE (null control_timing) are not counted.
- **by_cluster_type** (list[ClusterTypeBreakdown]): Experiment counts per cluster type, sorted desc.
- **by_growth_phase** (list[GrowthPhaseBreakdown]): Experiment counts per growth phase, sorted desc.
- **by_value_kind** (list[ExpValueKindBreakdown]): Experiment counts by DerivedMetric value_kind across matching experiments.
- **by_metric_type** (list[ExpMetricTypeBreakdown]): Experiment counts by DerivedMetric metric_type across matching experiments.
- **by_metric_type_truncated** (bool | None): True when the list was capped at 10 (detail and summary calls alike).
- **by_compartment** (list[ExpCompartmentBreakdown]): Experiment counts per wet-lab compartment.
- **by_coculture_role** (list[CocultureRoleBreakdown]): Matching experiments per coculture partner role, sorted desc. An experiment counts once per distinct role among its partners; axenic experiments count in none, so the sum need not equal total_matching.
- **by_data_caveat** (list[DataCaveatBreakdown]): Matching experiments per data caveat, sorted desc. An experiment counts once per caveat it carries; uncaveated and non-DE experiments count in none.
- **by_fold_change_provenance** (list[FoldChangeProvenanceBreakdown]): Matching experiments per fold_change_provenance value, sorted desc (what the KG did to the values, not a data problem).
- **by_fold_change_type** (list[FoldChangeTypeBreakdown]): Matching DE experiments per source fold-change type, sorted desc. Non-DE experiments are not counted.
- **unreviewed_count** (int): Matching DE experiments with no data_caveats_reviewed_on date (not yet reviewed for caveats).
- **time_course_count** (int): Number of time-course experiments in matching set.
- **score_max** (float | None): Max Lucene relevance score, present only when search_text is used.
- **score_median** (float | None): Median Lucene relevance score, present only when search_text is used.
- **not_found** (list[string]): Input experiment_ids that did not match any Experiment node (empty unless experiment_ids was provided).
- **warnings** (list[string]): A closed-vocabulary filter value (treatment_type, table_scope, control_timing, data_caveats, fold_change_provenance, ...) not in the live vocabulary (see list_filter_values), or an organism matching no OrganismTaxon. Advisory only.

### Per-result fields

| Field | Type | Description |
|---|---|---|
| experiment_id | string | Experiment identifier (e.g. '10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq'). |
| experiment_name | string | Experiment display name. |
| publication_doi | string | Publication DOI (e.g. '10.1038/ismej.2016.70'). |
| first_author | string \| None (optional) | First author of the publication (e.g. 'Giovanna Capovilla'); null when the KG lists none. Full list: verbose `authors` or list_publications. |
| organism_name | string | Profiled organism (e.g. 'Prochlorococcus MED4'). |
| treatment_type | list[string] | Treatment categories (e.g. ['coculture'], ['nitrogen', 'coculture']). Live vocabulary: list_filter_values(filter_type='treatment_type') or list_experiments(summary=True). |
| background_factors | list[string] (optional) | Background experimental factors (e.g. ['axenic', 'light']). Omitted when none specified. Live vocabulary: list_experiments(summary=True). |
| coculture_partner | list[string] (optional) | Every organism sharing the culture (sorted): treatment partners (coculture vs axenic, phage infection) AND background partners (the experiment tests something else). Omitted when axenic. Filter by role with coculture_role. |
| omics_type | string | Omics platform (e.g. 'RNASEQ', 'MICROARRAY', 'PROTEOMICS'). |
| is_time_course | bool | Whether experiment has multiple time points. |
| table_scope | string \| None (optional) | Which genes the source DE table lists: all_detected_genes (every measured gene), significant_any_timepoint, significant_only, top_n, filtered_subset. Read before interpreting a missing gene — docs://guide/conventions. |
| table_scope_detail | string \| None (optional) | Free-text clarification of table_scope (e.g. 'FDR < 0.05 and |logFC| > 0.8'). Omitted when empty. |
| control_timing | string \| None (optional) | Whether the control arm was sampled at the same time / growth state as the treatment ('matched'), at another time ('baseline'), or partly ('mixed'). Null when no DE contrast; `timepoint` / growth_phase describe the treatment arm. |
| design_notes | string \| None (optional) | Curator note on how treatment and control arms were sampled / matched (names time points). Present only when the KG has one; read before comparing time points. |
| data_caveats | list[string] \| None (optional) | KG-curated problems with this DE table (e.g. ['fold_change_inflated_at_low_counts']); [] = none found; null without DE. Meanings: list_filter_values('data_caveats'). |
| fold_change_provenance | list[string] \| None (optional) | What the KG did to the published values (e.g. ['sign_reversed_by_kg'], ['computed_by_kg']); not a data problem. Null without DE. Meanings: list_filter_values('fold_change_provenance'). |
| fold_change_type | string \| None (optional) | Fold-change form of the source table ('log2' or 'signed_linear'); log2fc on DE rows is always log2. Null without DE. |
| data_caveats_reviewed_on | string \| None (optional) | ISO date (YYYY-MM-DD) the KG last reviewed this table for caveats. Null without DE or when not yet reviewed. |
| gene_count | int | Cumulative row count across time points (= sum(time_point_totals) for time-course experiments — a six-time-point experiment with 1697 genes per time point has gene_count=10182). Equals distinct_gene_count for non-time-course experiments. |
| distinct_gene_count | int | Distinct gene count across the experiment — unique gene IDs with at least one measurement edge, regardless of time point. Use for detection-power / pathway-background sizing. distinct_gene_count <= gene_count. |
| genes_by_status | GeneStatusBreakdown | Gene counts by expression status. |
| timepoints | list[TimePoint] \| None (optional) | Per time point gene counts. Omitted for non-time-course experiments. |
| clustering_analysis_count | int (optional) | Number of clustering analyses for this experiment. Omitted when 0. |
| cluster_types | list[string] (optional) | Distinct cluster types (e.g. ['condition_comparison']). Omitted when empty. |
| growth_phases | list[string] (optional) | Distinct growth phases in this experiment. Time-point-level condition, not gene-specific. |
| derived_metric_count | int (optional) | Number of DerivedMetrics associated with this experiment. Omitted when 0. |
| derived_metric_value_kinds | list[string] (optional) | Distinct DerivedMetric value kinds for this experiment (subset of {numeric, boolean, categorical}). Use to route to genes_by_{kind}_metric. Omitted when empty. |
| compartment | string \| None (optional) | Wet-lab fraction this experiment profiles (e.g. 'whole_cell', 'vesicle', 'exoproteome'). Scalar per experiment. |
| metabolite_count | int (optional) | Distinct metabolites measured in this experiment. Non-zero on metabolomics-paired experiments. When > 0, drill via list_metabolite_assays(experiment_ids=[...]). Omitted when 0. |
| metabolite_assay_count | int (optional) | Distinct MetaboliteAssay edges anchored to this experiment. Omitted when 0. |
| metabolite_compartments | list[string] (optional) | Wet-lab compartments measured for metabolomics in this experiment (subset of {'whole_cell', 'extracellular', 'vesicle'}). Populated only when metabolite_assay_count > 0. Omitted when empty. |
| score | float \| None (optional) | Lucene relevance score, present only when search_text is used. |

**Verbose-only fields** (included when `verbose=True`):

| Field | Type | Description |
|---|---|---|
| authors | list[string] \| None (optional) | Verbose only. Publication authors in order (from Publication.authors). |
| publication_title | string \| None (optional) | Publication title (verbose-only). |
| treatment | string \| None (optional) | Treatment description (verbose-only, e.g. 'Coculture with Alteromonas HOT1A3'). |
| control | string \| None (optional) | Control description (verbose-only). |
| light_condition | string \| None (optional) | Light regime (verbose-only). |
| light_intensity | string \| None (optional) | Light intensity (verbose-only). |
| medium | string \| None (optional) | Growth medium (verbose-only). |
| temperature | string \| None (optional) | Temperature (verbose-only). |
| statistical_test | string \| None (optional) | Statistical method (verbose-only). |
| experimental_context | string \| None (optional) | Context summary (verbose-only). |
| cluster_count | int \| None (optional) | Total gene clusters across analyses (verbose-only). |
| derived_metric_gene_count | int \| None (optional) | Number of distinct genes with DerivedMetric annotations in this experiment (verbose-only). |
| derived_metric_types | list[string] \| None (optional) | Distinct DerivedMetric metric_type values for this experiment (verbose-only). |
| reports_derived_metric_types | list[string] \| None (optional) | DerivedMetric types reported by (not just associated with) this experiment (verbose-only). |
| coculture_partners | list[CoculturePartner] (optional) | Verbose only. One entry per coculture partner with its role (name, role, organism_id, organism_type), sorted by name; [] when axenic. Omitted from compact rows. |
| data_notes | string \| None (optional) | Verbose only. Curator note on the DE table (how it was read or what to watch for). Present only when the KG has one. |
| low_signal_basis | string \| None (optional) | Verbose only. How the KG assessed low-signal genes in this table; null = not assessed (low_signal_count is then None). |
| table_stats | list[ExperimentTableStat] (optional) | Verbose only, DE experiments. Per time point: reported genes, negative fraction, median / max |log2FC|, large-but-not-significant and extreme counts, low_signal_count. |

## Few-shot examples

### Example 1: Orient — what experiments exist?

```example-call
list_experiments(summary=True)
```

```example-response
{
  "total_entries": 340,
  "total_matching": 340,
  "returned": 0,
  "offset": 0,
  "truncated": true,
  "by_organism": [
    {"organism_name": "Prochlorococcus MED4", "count": 45},
    {"organism_name": "Alteromonas (MarRef v6)", "count": 20},
    {"organism_name": "Marinobacter (MarRef v6)", "count": 20},
    ...
  ],
  "by_organism_truncated": true,
  "by_treatment_type": [
    {"treatment_type": "genomic_analysis", "count": 102},
    {"treatment_type": "carbon", "count": 91},
    {"treatment_type": "coculture", "count": 39},
    ...
  ],
  "...": "5 empty fields omitted",
  "by_background_factors": [
    {"background_factor": "light", "count": 135},
    {"background_factor": "axenic", "count": 107},
    {"background_factor": "coculture", "count": 77},
    ...
  ],
  "by_omics_type": [
    {"omics_type": "BIOINFORMATIC", "count": 102},
    {"omics_type": "PROTEOMICS", "count": 82},
    {"omics_type": "RNASEQ", "count": 79},
    ...
  ],
  "by_publication": [
    {"publication_doi": "10.1042/BST20200244", "count": 95},
    {"publication_doi": "10.1128/spectrum.03275-22", "count": 60},
    {"publication_doi": "10.1111/1462-2920.12822", "count": 12},
    ...
  ],
  "by_publication_truncated": true,
  "by_table_scope": [
    {"table_scope": "all_detected_genes", "count": 129},
    {"table_scope": "significant_only", "count": 39},
    {"table_scope": "filtered_subset", "count": 35},
    ...
  ],
  "by_control_timing": [
    {"control_timing": "matched", "count": 166},
    {"control_timing": "baseline", "count": 22},
    {"control_timing": "mixed", "count": 5}
  ],
  "by_cluster_type": [
    {"cluster_type": "time_course", "count": 8},
    {"cluster_type": "condition_comparison", "count": 2},
    {"cluster_type": "diel", "count": 2},
    ...
  ],
  "by_growth_phase": [
    {"growth_phase": "exponential", "count": 79},
    {"growth_phase": "darkness", "count": 34},
    {"growth_phase": "acute_stress", "count": 26},
    ...
  ],
  "by_value_kind": [
    {"value_kind": "categorical", "count": 113},
    {"value_kind": "numeric", "count": 26},
    {"value_kind": "boolean", "count": 20}
  ],
  "by_metric_type": [
    {"metric_type": "sbp_nutrient_class", "count": 95},
    {"metric_type": "sbp_predicted_substrate", "count": 95},
    {"metric_type": "exoproteome_avg_pct_nsaf", "count": 10},
    ...
  ],
  "by_metric_type_truncated": true,
  "by_compartment": [
    {"compartment": "whole_cell", "count": 305},
    {"compartment": "exoproteome", "count": 19},
    {"compartment": "vesicle", "count": 13},
    ...
  ],
  "by_coculture_role": [{"coculture_role": "background", "count": 79}, {"coculture_role": "treatment", "count": 47}],
  "by_data_caveat": [
    {"data_caveat": "fold_change_inflated_at_low_counts", "count": 13},
    {"data_caveat": "conditions_not_normalized_to_each_other", "count": 2},
    {"data_caveat": "comparison_direction_unclear", "count": 1},
    ...
  ],
  "by_fold_change_provenance": [
    {"fold_change_provenance": "adjusted_p_value_is_significance_mark", "count": 23},
    {"fold_change_provenance": "computed_by_kg", "count": 12},
    {"fold_change_provenance": "significance_rule_differs_from_paper", "count": 11},
    ...
  ],
  "by_fold_change_type": [{"fold_change_type": "log2", "count": 177}, {"fold_change_type": "signed_linear", "count": 16}],
  "unreviewed_count": 0,
  "time_course_count": 41,
  "not_found": [],
  "results": []
}
```

### Example 2: Summary for MED4 only

```example-call
list_experiments(summary=True, organism="MED4")
```

### Example 3: Browse every experiment cultured with Alteromonas

```example-call
list_experiments(coculture_partner="Alteromonas")
```

*Matches any entry of the coculture_partner list — treatment partners (coculture-vs-axenic) and background partners (the culture was a coculture, the contrast is something else). Read by_coculture_role for the split.*

### Example 4: Pro experiments cultured with Alteromonas but studying something else

```example-call
list_experiments(organism="Prochlorococcus", coculture_partner="Alteromonas", coculture_role="background")
```

*With coculture_partner=, the role and the name are tested on the same partner. coculture_role='treatment' instead keeps the coculture-vs-axenic contrasts with that partner.*

### Example 5: Time-course nitrogen experiments in MED4

```example-call
list_experiments(organism="MED4", treatment_type=["nitrogen"], time_course_only=True)
```

*treatment_type values are short nouns from a live vocabulary ('nitrogen', not 'nitrogen_stress') — an unknown value returns 0 rows with a warning listing the valid values, not an error.*

### Example 6: Experiments whose control was sampled at another time

```example-call
list_experiments(control_timing=["baseline", "mixed"], summary=True)
```

*Timepoint labels and growth_phase describe the treatment arm. On these experiments some or all contrasts compare against a control sampled at another time — read each row's design_notes (detail mode) before comparing time points. Values: list_filter_values(filter_type='control_timing').*

```example-response
{
  "total_entries": 340,
  "total_matching": 27,
  "returned": 0,
  "offset": 0,
  "truncated": true,
  "by_organism": [
    {"organism_name": "Prochlorococcus MED4", "count": 9},
    {"organism_name": "Alteromonas macleodii HOT1A3", "count": 4},
    {"organism_name": "Synechococcus WH7803", "count": 3},
    ...
  ],
  "...": "9 empty fields omitted",
  "by_treatment_type": [
    {"treatment_type": "nitrogen", "count": 9},
    {"treatment_type": "coculture", "count": 5},
    {"treatment_type": "growth_phase", "count": 5},
    ...
  ],
  "by_background_factors": [
    {"background_factor": "light", "count": 25},
    {"background_factor": "axenic", "count": 14},
    {"background_factor": "coculture", "count": 6}
  ],
  "by_omics_type": [
    {"omics_type": "RNASEQ", "count": 11},
    {"omics_type": "MICROARRAY", "count": 7},
    {"omics_type": "EXOPROTEOMICS", "count": 5},
    ...
  ],
  "by_publication": [
    {"publication_doi": "10.1101/2025.11.24.690089", "count": 9},
    {"publication_doi": "10.1111/1462-2920.14012", "count": 4},
    {"publication_doi": "10.1038/ismej.2011.49", "count": 3},
    ...
  ],
  "by_publication_truncated": true,
  "by_table_scope": [
    {"table_scope": "all_detected_genes", "count": 18},
    {"table_scope": "filtered_subset", "count": 4},
    {"table_scope": "significant_any_timepoint", "count": 4},
    ...
  ],
  "by_control_timing": [{"control_timing": "baseline", "count": 22}, {"control_timing": "mixed", "count": 5}],
  "by_cluster_type": [{"cluster_type": "time_course", "count": 6}],
  "by_growth_phase": [
    {"growth_phase": "nutrient_limited", "count": 13},
    {"growth_phase": "exponential", "count": 5},
    {"growth_phase": "acclimated_steady_state", "count": 4},
    ...
  ],
  "by_compartment": [{"compartment": "whole_cell", "count": 22}, {"compartment": "exoproteome", "count": 5}],
  "by_coculture_role": [{"coculture_role": "treatment", "count": 7}, {"coculture_role": "background", "count": 6}],
  "by_data_caveat": [
    {"data_caveat": "fold_change_inflated_at_low_counts", "count": 1},
    {"data_caveat": "no_biological_replicates", "count": 1}
  ],
  "by_fold_change_provenance": [
    {"fold_change_provenance": "adjusted_p_value_is_significance_mark", "count": 5},
    {"fold_change_provenance": "sign_reversed_by_kg", "count": 2},
    {"fold_change_provenance": "significance_rule_differs_from_paper", "count": 1}
  ],
  "by_fold_change_type": [{"fold_change_type": "log2", "count": 22}, {"fold_change_type": "signed_linear", "count": 5}],
  "unreviewed_count": 0,
  "time_course_count": 18,
  "not_found": [],
  "results": []
}
```

### Example 7: Experiments whose DE table carries a KG-curated caveat

```example-call
list_experiments(data_caveats=["fold_change_inflated_at_low_counts"], summary=True)
```

*by_data_caveat counts experiments per caveat; caveat meanings: list_filter_values(filter_type='data_caveats').*

### Example 8: MED4 all-detected-genes tables without caveats, with per-time-point statistics

```example-call
list_experiments(organism="MED4", table_scope=["all_detected_genes"], exclude_data_caveats=["fold_change_inflated_at_low_counts", "conditions_not_normalized_to_each_other", "no_biological_replicates", "comparison_direction_unclear", "table_may_be_a_different_comparison"], verbose=True, limit=2)
```

*Verbose rows carry table_stats (one entry per time point: reported_gene_count, negative_fraction, median_log2fc, max_abs_log2fc, large_fc_not_significant_count, extreme_fc_count, low_signal_count) plus data_notes and low_signal_basis.*

### Example 9: From publication to expression data

```
Step 1: list_publications(author="Biller")
        → get DOI from results

Step 2: list_experiments(publication_dois=["10.1038/ismej.2016.70"])
        → browse experiments, pick experiment_id

Step 3: differential_expression_by_gene(organism="MED4", experiment_ids=["..."])
        → get gene-level results
```

### Example 10: Orient then drill down

```
Step 1: list_experiments(summary=True)
        → read total_entries, then by_organism / by_treatment_type / by_omics_type
          to see where the bulk of the experiments sit (MED4 is the best-covered
          organism; genomic_analysis — annotation-only surveys — then carbon and
          coculture are the largest treatment groups)

Step 2: list_experiments(organism="MED4", treatment_type=["coculture"])
        → browse the MED4 coculture experiments

Step 3: differential_expression_by_gene(organism="MED4", experiment_ids=["..."])
        → get gene-level results
```

### Example 11: Fetch metadata for a known experiment_id list

```example-call
list_experiments(experiment_ids=["10.1101/2025.11.24.690089_coculture_prochlorococcus_med4_hot1a3_rnaseq", "10.1101/2025.11.24.690089_coculture_alteromonas_hot1a3_med4_rnaseq"], verbose=True)
```

*experiment_ids are the KG's Experiment.id strings (DOI-prefixed); copy them from an earlier list_experiments result — unknown ids land in not_found.*

### Example 12: Find vesicle-fraction experiments

```example-call
list_experiments(compartment="vesicle", limit=2)
```

```example-response
{
  "total_entries": 340,
  "total_matching": 13,
  "returned": 2,
  "offset": 0,
  "truncated": true,
  "by_organism": [
    {"organism_name": "Prochlorococcus MIT9313", "count": 3},
    {"organism_name": "Prochlorococcus MED4", "count": 2},
    {"organism_name": "Prochlorococcus MIT9312", "count": 2},
    ...
  ],
  "...": "15 empty fields omitted",
  "by_treatment_type": [{"treatment_type": "compartment", "count": 13}],
  "by_background_factors": [
    {"background_factor": "axenic", "count": 13},
    {"background_factor": "light", "count": 7},
    {"background_factor": "darkness", "count": 6}
  ],
  "by_omics_type": [
    {"omics_type": "VESICLE_PROTEOMICS", "count": 10},
    {"omics_type": "METABOLOMICS", "count": 2},
    {"omics_type": "VESICLE_DNASEQ", "count": 1}
  ],
  "by_publication": [
    {"publication_doi": "10.1093/femsml/uqac025", "count": 6},
    {"publication_doi": "10.1111/1462-2920.15834", "count": 4},
    {"publication_doi": "10.1126/science.1243457", "count": 3}
  ],
  "by_table_scope": [
    {"table_scope": "top_n", "count": 7},
    {"table_scope": "all_detected_genes", "count": 2},
    {"table_scope": "significant_only", "count": 2}
  ],
  "by_value_kind": [
    {"value_kind": "numeric", "count": 11},
    {"value_kind": "boolean", "count": 2},
    {"value_kind": "categorical", "count": 2}
  ],
  "by_metric_type": [
    {"metric_type": "log2_mv_cell_enrichment", "count": 6},
    {"metric_type": "prop_abund_cells_percent", "count": 6},
    {"metric_type": "prop_abund_mvs_percent", "count": 6},
    ...
  ],
  "by_compartment": [{"compartment": "vesicle", "count": 13}],
  "unreviewed_count": 0,
  "time_course_count": 0,
  "not_found": [],
  "results": [
    {
      "experiment_id": "10.1093/femsml/uqac025_vesicle_proteomics_ad45",
      "experiment_name": "AD45 vesicle vs whole-cell proteome (label-free LC-MS/MS)",
      "publication_doi": "10.1093/femsml/uqac025",
      "first_author": "Eduard Fadeev",
      "organism_name": "Alteromonas macleodii AD45",
      "treatment_type": ["compartment"],
      "background_factors": ["axenic", "darkness"],
      "omics_type": "VESICLE_PROTEOMICS",
      "is_time_course": false,
      "table_scope": "top_n",
      "table_scope_detail": "Top-N most-abundant MV proteins per strain; complementary cell-fraction percentages provided wher...",
      "gene_count": 0,
      "distinct_gene_count": 0,
      "genes_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 0},
      "growth_phases": [],
      "derived_metric_count": 3,
      "derived_metric_value_kinds": ["numeric"],
      "compartment": "vesicle",
      "...": "5 null fields omitted"
    },
    {
      "experiment_id": "10.1093/femsml/uqac025_vesicle_proteomics_atcc27126",
      "experiment_name": "ATCC27126 vesicle vs whole-cell proteome (label-free LC-MS/MS)",
      "publication_doi": "10.1093/femsml/uqac025",
      "first_author": "Eduard Fadeev",
      "organism_name": "Alteromonas macleodii ATCC27126",
      "treatment_type": ["compartment"],
      "background_factors": ["axenic", "darkness"],
      "omics_type": "VESICLE_PROTEOMICS",
      "is_time_course": false,
      "table_scope": "top_n",
      "table_scope_detail": "Top-N most-abundant MV proteins per strain; complementary cell-fraction percentages provided wher...",
      "gene_count": 0,
      "distinct_gene_count": 0,
      "genes_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 0},
      "growth_phases": [],
      "derived_metric_count": 3,
      "derived_metric_value_kinds": ["numeric"],
      "compartment": "vesicle",
      "...": "5 null fields omitted"
    }
  ]
}
```

### Example 13: Inspect metabolomics-bearing experiments (per-row metabolite rollups)

```example-call
list_experiments(experiment_ids=["10.1128/msystems.01261-22_kujawinski_metabolomics_9301_whole_cell", "10.1073/pnas.2213271120_chitosan_addition_mit9313_metabolomics"])
```

```example-response
{
  "total_entries": 340,
  "total_matching": 2,
  "returned": 2,
  "offset": 0,
  "truncated": false,
  "by_organism": [
    {"organism_name": "Prochlorococcus MIT9301", "count": 1},
    {"organism_name": "Prochlorococcus MIT9313", "count": 1}
  ],
  "...": "18 empty fields omitted",
  "by_treatment_type": [{"treatment_type": "carbon", "count": 1}, {"treatment_type": "phosphorus", "count": 1}],
  "by_background_factors": [{"background_factor": "axenic", "count": 2}, {"background_factor": "light", "count": 1}],
  "by_omics_type": [{"omics_type": "METABOLOMICS", "count": 2}],
  "by_publication": [
    {"publication_doi": "10.1073/pnas.2213271120", "count": 1},
    {"publication_doi": "10.1128/msystems.01261-22", "count": 1}
  ],
  "by_compartment": [{"compartment": "whole_cell", "count": 2}],
  "unreviewed_count": 0,
  "time_course_count": 0,
  "not_found": [],
  "results": [
    {
      "experiment_id": "10.1128/msystems.01261-22_kujawinski_metabolomics_9301_whole_cell",
      "experiment_name": "MIT9301 metabolite diversity (intracellular pool)",
      "publication_doi": "10.1128/msystems.01261-22",
      "first_author": "Elizabeth B. Kujawinski",
      "organism_name": "Prochlorococcus MIT9301",
      "treatment_type": ["phosphorus"],
      "background_factors": ["axenic"],
      "omics_type": "METABOLOMICS",
      "is_time_course": false,
      "gene_count": 0,
      "distinct_gene_count": 0,
      "genes_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 0},
      "growth_phases": [],
      "compartment": "whole_cell",
      "metabolite_count": 95,
      "metabolite_assay_count": 2,
      "metabolite_compartments": ["whole_cell"],
      "...": "6 null fields omitted"
    },
    {
      "experiment_id": "10.1073/pnas.2213271120_chitosan_addition_mit9313_metabolomics",
      "experiment_name": "MIT9313 chitosan addition — intracellular metabolomics",
      "publication_doi": "10.1073/pnas.2213271120",
      "first_author": "Giovanna Capovilla",
      "organism_name": "Prochlorococcus MIT9313",
      "treatment_type": ["carbon"],
      "background_factors": ["axenic", "light"],
      "omics_type": "METABOLOMICS",
      "is_time_course": false,
      "gene_count": 0,
      "distinct_gene_count": 0,
      "genes_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 0},
      "growth_phases": [],
      "compartment": "whole_cell",
      "metabolite_count": 16,
      "metabolite_assay_count": 1,
      "metabolite_compartments": ["whole_cell"],
      "...": "6 null fields omitted"
    }
  ]
}
```

### Example 14: gene_count vs distinct_gene_count for time-course experiments

```
Each result row carries both `gene_count` (cumulative row count
across time points — the sum of `timepoints[].gene_count`) and
`distinct_gene_count` (unique genes measured, independent of
time point count). For non-time-course experiments they're equal.

For a time-course experiment measuring 1697 genes at 6 time points:
  gene_count             = 10182   (= 6 × 1697)
  distinct_gene_count    =  1697

Use `distinct_gene_count` for detection-power / pathway-background
sizing. Per-time-point detail lives in `timepoints[].gene_count`.
```

## Chaining patterns

```
list_organisms → list_experiments
list_publications → list_experiments
list_filter_values → list_experiments
list_experiments(search_text=..., verbose=True) → classify → list_experiments(experiment_ids=[...]) for the picked subset
list_experiments → differential_expression_by_gene
list_experiments → de_table_qc(locus_tags=[...], experiment_ids=[...]) — check the chosen tables against your target genes (presence, absent_gene_means, paralog hints) before reading values
list_filter_values(filter_type='data_caveats') → list_experiments(exclude_data_caveats=[...]) / list_experiments(data_caveats=[...])
list_experiments → list_clustering_analyses(experiment_ids=[...])
list_experiments(compartment=...) → use derived_metric_value_kinds per result row to route to genes_by_{boolean,numeric,categorical}_metric (docs://analysis/derived_metrics)
list_filter_values(filter_type='metric_type') → list_experiments(search_text='<metric_type>') to find experiments with that metric
list_experiments (per-row `metabolite_count > 0`) → list_metabolite_assays(experiment_ids=[...]) to inspect the experiment's MetaboliteAssay nodes (numeric vs boolean, compartment, detection-status rollup).
list_experiments → list_derived_metrics(experiment_ids=[...]) for the experiment's non-DE, column-level evidence (rhythmicity flags, amplitudes, trait classes)
list_experiments → pathway_enrichment(experiment_ids=[...], organism=...) for ORA over that experiment's DE gene sets
differential_expression_by_gene / differential_expression_by_ortholog row (flat `coculture_partner` list) → list_experiments(experiment_ids=[...], verbose=True) → `coculture_partners[].role` tells treatment from background partners
list_filter_values(filter_type='partner_role') → list_experiments(coculture_role=...)
```

## Common mistakes

- `coculture_partner` lists every organism sharing the culture: treatment partners (their presence is the contrast) AND background partners (the culture was a coculture, the contrast is something else). `treatment_type=['coculture']` keeps only the coculture-vs-axenic contrasts and drops the background cocultures. Use `coculture_role='treatment'` / `'background'` to choose explicitly (values: `list_filter_values(filter_type='partner_role')`); verbose `coculture_partners[].role` shows the role per partner.

- `table_scope` decides whether a missing gene means 'not affected' or 'not reported': `all_detected_genes` keeps tested-absent rows, every other scope collapses them. Filter with `table_scope=['all_detected_genes']` to keep only experiments fair for cross-experiment comparison. See docs://guide/conventions.

- A DE time point label (e.g. 'day 18') and `growth_phase` describe the treatment arm; check `control_timing` / `design_notes` before reading it as both arms' state. See docs://guide/conventions.

- On experiments that change the light regime or run under a light–dark cycle, the verbose `control` text ends with 'Light phase at sampling: ...' — where the control arm was in its light cycle at each sampled time (or 'not reported' and why). Read it before treating the control as a steady reference: Biller 2018's extended-darkness controls were in the light at 36 and 40 h and at dusk at 48 h.

- `background_factors` containing both `axenic` and `coculture` marks a pooled design (axenic and coculture arms analyzed together) — a background partner on such an experiment was present in some arms, not all.

- `timepoints` is omitted for non-time-course experiments, not an empty list.

- `data_caveats` are problems visible in the published data that change how its numbers read; `fold_change_provenance` is what the KG did to the table (recomputed, sign reversed, a different significance rule) — values differ from the paper, but it is not a data problem. Don't filter on provenance as if it were a caveat. Both are null on experiments without a DE table; those never match `data_caveats=` / `fold_change_provenance=` and always pass `exclude_data_caveats=`. An empty `data_caveats` with `data_caveats_reviewed_on` = reviewed, nothing found; summary `unreviewed_count` counts DE experiments not yet reviewed. See docs://analysis/expression.

- `table_stats[].low_signal_count` None means the table was not assessed for low signal (no `low_signal_basis`), not zero flagged genes. The statistics describe what the table reports, so read them against `table_scope`: a significant-only table has no near-zero fold changes by construction.

- `table_scope` is sparse: absent on an experiment means the experiment has no differential-expression table at all (a characterization or metabolomics-only experiment), never an empty string. `by_table_scope` has no '' bucket; `table_scope=[...]` filters simply never match those experiments.

- `treatment_type` is dense and never empty on Experiment — a non-empty list is the marker of a real experiment. A characterization study with no perturbation names what was measured: `rna_decay` (mRNA half-life survey), `tss_mapping` (promoter / TSS survey), `growth_phase` (growth-curve profiling), `compartment` (vesicle vs whole-cell fractionation). Filter on those values to list characterization experiments; do not look for `treatment_type == []`. `genomic_analysis` marks annotation-only experiments (`omics_type='BIOINFORMATIC'`: computed from genome sequence or annotation, no sample, no culture — e.g. Ford 2021's per-genome SBP survey, which carries categorical DMs and no expression). `background_factors` is never null on Experiment and is non-empty on every wet-lab experiment; it is empty (so left out of the row) only on these `BIOINFORMATIC` / `genomic_analysis` experiments (and on the sequence-only genomic-island clustering analyses). Pass `omics_type=[...]` without `BIOINFORMATIC` to list wet-lab experiments only.

- `growth_phase` values (on `timepoints[].growth_phase` and the `growth_phases` filter) grow as papers are added — enumerate them with list_filter_values(filter_type='growth_phase') rather than assuming a fixed set.

- Rows carry `first_author`; the full `authors` list comes with `verbose=True` (or from list_publications, with abstract, journal and year).

- Rows leave out fields that don't apply instead of sending `0` / `[]`: no `coculture_partner` when axenic, no `background_factors` when none, and no clustering, derived-metric or metabolomics counts / lists when the experiment has none. Read a missing `metabolite_count` as 0. `data_caveats` / `fold_change_provenance` stay as `[]` (reviewed, none).

- A page of more than about 50 compact rows (about 25 with `verbose=True`) can exceed the MCP output limit: call `summary=True` first, then page with `limit` / `offset` (50 at a time), or narrow with `experiment_ids` / filters.

- `organism=` filters the profiled organism only (case-insensitive name match on preferred_name + name_synonyms, exact first — 'MED4' works). It does NOT match coculture partners — for partner-side filtering use `coculture_partner=`. The two filters AND-compose. A genus word alone ('Prochlorococcus') matches every strain of the genus — fine here, but the single-organism expression tools raise on it.

- Phage infection is a treatment partner: role `treatment` with `treatment_type=['viral']`, not `['coculture']`. `coculture_role='treatment'` therefore returns phage experiments too unless you also pass `coculture_partner=` or `treatment_type=`.

- metabolite_count > 0 indicates a metabolomics-paired experiment. Drill into MetaboliteAssay nodes via list_metabolite_assays(experiment_ids=[...]).

- derived_metric_count > 0 means the experiment carries evidence beyond its DE table, often answering a design question the fold changes cannot. Example: the NATL2A extended-darkness experiments (Biller 2018) carry the paper's 24-h periodicity calls as boolean metrics, which say which genes cycle daily in light–dark controls. List them with list_derived_metrics(experiment_ids=[...]) before interpreting the DE values.

```mistake
result['results'][0]['time_point_growth_phases']
```

```correction
[tp['growth_phase'] for tp in result['results'][0]['timepoints']]
```

- DataFrame conversion: `to_dataframe(result)` auto-dispatches and returns one row per experiment × timepoint (with `timepoints` unwound and `genes_by_status` inlined at both experiment + timepoint level). See `docs://guide/python_api`.

- `gene_count` = DE rows summed over time points (all statuses, not just significant; a 6-time-point experiment with 1697 genes per time point has `gene_count=10182`). Use `distinct_gene_count` for unique genes (detection power, pathway background), `genes_by_status` for the status split, `timepoints[].gene_count` for per-time-point detail.

- Unknown treatment_type / background_factors / growth_phases values return 0 rows with a warning listing the valid values; check list_filter_values first.

```mistake
list_experiments(publication='Biller 2018')
```

```correction
list_publications(author='Biller') then list_experiments(publication_dois=['10.1038/...'])
```

- Default is detail (summary=false) — use summary=true to see only breakdowns. When summary=true, verbose and limit have no effect.

## Package import equivalent

```python
from multiomics_explorer import list_experiments

result = list_experiments()
# returns dict with keys: total_entries, total_matching, returned, offset, truncated, by_organism, by_organism_truncated, by_treatment_type, by_treatment_type_truncated, by_background_factors, by_background_factors_truncated, by_omics_type, by_publication, by_publication_truncated, by_table_scope, by_control_timing, by_cluster_type, by_growth_phase, by_value_kind, by_metric_type, by_metric_type_truncated, by_compartment, by_coculture_role, by_data_caveat, by_fold_change_provenance, by_fold_change_type, unreviewed_count, time_course_count, score_max, score_median, not_found, warnings, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
