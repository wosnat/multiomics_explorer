# differential_expression_by_gene

## What it does

DE rows for ONE organism (inferred from locus_tags / experiment_ids) — one row per gene × experiment × timepoint, sorted by |log2FC|.

Use for row-level fold changes and timepoint dynamics; a cross-experiment rollup is `gene_response_profile`, cross-organism `differential_expression_by_ortholog`.
Filters: organism, locus_tags, experiment_ids, direction, significant_only, growth_phases, treatment_type, background_factors.
Returns: rows_by_status, by_table_scope, experiments, not_found, no_expression, filtered_out.
docs://tools/differential_expression_by_gene; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism | string \| None | None | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'). Must resolve to ONE organism — an ambiguous match (e.g. a genus word) raises; see list_organisms. |
| locus_tags | list[string] \| None | None | Gene locus tags. E.g. ['PMM0001', 'PMM0845']. Get these from resolve_gene / gene_overview. |
| experiment_ids | list[string] \| None | None | Experiment IDs to restrict to. Get these from list_experiments. |
| direction | string ('up', 'down', 'both') \| None | None | Filter by expression direction. `'up'` / `'down'` restrict to one arm. `'both'` is the union of significant up + significant down — functionally identical to `direction=None, significant_only=True`; pick whichever spelling is clearer at the call site. Default `None` = all statuses. |
| significant_only | bool | False | If true, return only statistically significant results. |
| growth_phases | list[string] \| None | None | Keep timepoints whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
| treatment_type | list[string] \| None | None | Keep experiments with any of these treatment_type values. Values: list_filter_values('treatment_type'). |
| background_factors | list[string] \| None | None | Keep experiments with any of these background_factors. Values: list_filter_values('background_factors'). |
| exclude_low_signal | bool | False | If true, drop rows the KG flags low signal (row low_signal_reason set). Absent flag = passed or not assessed; check the experiment's low_signal_basis (list_experiments verbose). |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| verbose | bool | False | True adds the fields listed under verbose_fields on this tool's full page, docs://tools/{tool}/full. |
| limit | int | 5 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_filter_values` for valid filter values, `list_organisms` for valid organism names.

## Response format

### Envelope

```expected-keys
organism_name, matching_genes, total_matching, rows_by_status, median_abs_log2fc, max_abs_log2fc, experiment_count, rows_by_treatment_type, rows_by_background_factors, rows_by_growth_phase, by_table_scope, top_categories, experiments, low_signal_row_count, low_signal_excluded_count, not_found, no_expression, filtered_out, warnings, not_found_experiments, not_matched_experiments, returned, offset, truncated, results
```

- **organism_name** (string): Single organism for all results (e.g. 'Alteromonas macleodii HOT1A3')
- **matching_genes** (int): Distinct genes in results after filters (e.g. 5)
- **total_matching** (int): Total gene x experiment x timepoint rows matching filters (e.g. 15)
- **rows_by_status** (ExpressionStatusBreakdown): Row counts by expression_status across all results
- **median_abs_log2fc** (float | None): Median |log2FC| for significant rows only (e.g. 1.978). Null if no significant rows.
- **max_abs_log2fc** (float | None): Max |log2FC| for significant rows only (e.g. 3.591). Null if no significant rows.
- **experiment_count** (int): Number of matching experiments, uncapped (e.g. 1) — the `experiments` list may be capped to 10 on detail calls.
- **rows_by_treatment_type** (object): Row counts by treatment type (e.g. {'nitrogen': 15})
- **rows_by_background_factors** (object): Row counts by background factor (e.g. {'axenic': 10, 'diel': 5})
- **rows_by_growth_phase** (object): Row counts by growth phase. Growth phase is a timepoint-level condition, not gene-specific.
- **by_table_scope** (object): Row counts by experiment table_scope (e.g. {'all_detected_genes': 100, 'significant_only': 50}). `all_detected_genes` keeps tested-absent (`not_significant`) rows; any other scope (`significant_only`, `significant_any_timepoint`, `filtered_subset`, `top_n`) collapses tested-absent with not-detected. Check before reading missing rows. See `docs://guide/conventions`.
- **top_categories** (list[ExpressionTopCategory]): Top gene categories by significant gene count, max 5
- **experiments** (list[ExpressionByExperiment]): Per-experiment summary, sorted by significant row count desc. Compact by default (experiment_id, treatment_type, table_scope, control_timing, design_notes (omitted when absent), is_time_course, matching_genes, rows_by_status, omics_type); verbose=True restores experiment_name, background_factors, coculture_partner, table_scope_detail, and the nested per-timepoint breakdown. Capped to the first 10 entries; summary=True returns the full list —  experiment_count always reflects the full count.
- **experiments_truncated** (bool | None): True when the list was capped at 10 — `summary=True` returns the full list.
- **low_signal_row_count** (int): Matching rows the KG flags low signal (row low_signal_reason set; e.g. 0). Rows of tables without a low_signal_basis are never flagged.
- **low_signal_excluded_count** (int | None): Rows dropped by exclude_low_signal=True (e.g. 0). Present only when exclude_low_signal is on.
- **not_found** (list[string]): Input locus_tags not found in KG
- **no_expression** (list[string]): Locus tags in KG with NO Changes_expression_of edge at all in the organism
- **filtered_out** (list[string]): Locus tags that DO have expression edges but none survive the active experiment_ids / direction / significant_only / growth_phases / treatment_type / background_factors filters — e.g. a growth_phases vocabulary typo, or requested experiments that don't report the gene. Never confuse with no_expression.
- **warnings** (list[string]): Entries for filter values not in the live vocabulary, not_found locus_tags differing only by case, result experiments carrying data caveats, and those whose values the KG changed from the paper. Empty when clean.
- **not_found_experiments** (list[string]): Input experiment_ids not found in KG (empty unless experiment_ids was provided)
- **not_matched_experiments** (list[string]): experiment_ids in KG but with no Changes_expression_of edges satisfying the active filters (e.g. vesicle proteomics / metabolomics experiments that never wire up DE edges; or experiments where no row passes direction / significant_only / growth_phases / treatment_type / background_factors). Empty unless experiment_ids was provided.
- **returned** (int): Rows in results (e.g. 5)
- **offset** (int): Offset into full result set (e.g. 0)
- **truncated** (bool): True if total_matching > returned

### Per-result fields

| Field | Type | Description |
|---|---|---|
| locus_tag | string | Gene locus tag (e.g. 'ACZ81_01830') |
| gene_name | string \| None | Gene name (e.g. 'amtB'). Null if unannotated. |
| product | string \| None (optional) | Gene product description (e.g. 'Ammonium transporter'). Null if the gene has no product. |
| experiment_id | string | Experiment ID (e.g. '10.1101/2025.11.24.690089_...') |
| treatment_type | list[string] | Treatment types from experiment (e.g. ['nitrogen']) |
| timepoint | string \| None | Timepoint label (e.g. 'days 60+89'). Null when edge has no label. |
| timepoint_hours | float \| None | Numeric hours (e.g. 432.0). Null for non-numeric labels. |
| timepoint_order | int | Sort key for time course order (e.g. 3) |
| control_timing | string \| None (optional) | Experiment's control-arm timing: 'matched' (same time or growth state), 'baseline' (control sampled at another time) or 'mixed'. timepoint / growth_phase are the treatment arm's; see experiments[].design_notes. |
| log2fc | float | Log2 fold change (e.g. 3.591). Positive = up. |
| padj | float \| None | Adjusted p-value (e.g. 1.13e-12). Null when the source reports no p-value (e.g. asterisk-marked tables: see significance_mark). |
| significance_mark | int \| None (optional) | Asterisks the source table printed (0 = unmarked); only on experiments whose paper marks significance instead of printing p-values. Compare marks within one experiment. |
| adjusted_p_value_below | float \| None (optional) | q bound the gene's mark certifies (the paper reports q below it). An inequality, not a p-value: filter with <=, never sort or combine. Only on marked rows. |
| rank | int | Rank by |log2FC| within experiment x timepoint; 1 = strongest (e.g. 77). KG property `rank_by_effect`. Direction-blind and populated on EVERY reported edge — the only genome-wide rank on this row (see rank_up / rank_down). |
| rank_up | int \| None (optional) | Rank by |log2FC| among significant_up genes within experiment x timepoint. Null if not significant_up. 1 = strongest. NOT a genome-wide directional rank — it is populated only on the significant-up subset, so it cannot serve as a ranked list over all detected genes (e.g. for GSEA); sort `log2fc` yourself for that. |
| rank_down | int \| None (optional) | Rank by |log2FC| among significant_down genes within experiment x timepoint. Null if not significant_down. 1 = strongest. NOT a genome-wide directional rank — populated only on the significant-down subset (see rank_up). |
| expression_status | string ('significant_up', 'significant_down', 'not_significant') | Significance call using publication-specific threshold (e.g. 'significant_up') |
| growth_phase | string \| None (optional) | Physiological state of the culture at this timepoint (e.g. 'exponential', 'nutrient_limited'). Timepoint-level condition — not gene-specific. |
| low_signal_reason | string \| None (optional) | Why the KG flags this value low signal. Omitted when the row passed or the table was not assessed (see the experiment's low_signal_basis). Values: list_filter_values('low_signal_reason'). |

**Verbose-only fields** (included when `verbose=True`):

| Field | Type | Description |
|---|---|---|
| experiment_name | string \| None (optional) | Human-readable experiment name |
| treatment | string \| None (optional) | Treatment details (e.g. 'PRO99-lowN nutrient starvation') |
| gene_category | string \| None (optional) | Gene functional category (e.g. 'Inorganic ion transport') |
| omics_type | string \| None (optional) | Omics type (e.g. 'RNASEQ') |
| coculture_partner | list[string] (optional) | Organisms sharing the culture (treatment and background partners, phage); [] when axenic |
| table_scope | string \| None (optional) | What genes the source DE table contains (e.g. 'all_detected_genes'). Verbose only. |
| table_scope_detail | string \| None (optional) | Free-text clarification of table_scope. Verbose only. |
| background_factors | list[string] (optional) | Background experimental factors. Verbose only. |

## Few-shot examples

### Example 1: Organism overview (summary only)

```example-call
differential_expression_by_gene(organism="MED4", summary=True)
```

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "matching_genes": 1967,
  "total_matching": 58155,
  "rows_by_status": {"significant_up": 7233, "significant_down": 7589, "not_significant": 43333},
  "median_abs_log2fc": 1.2421090884948118,
  "max_abs_log2fc": 15.38872366,
  "experiment_count": 37,
  "rows_by_treatment_type": {
    "coculture": 5412,
    "carbon": 2015,
    "salt": 1953,
    "viral": 421,
    "phosphorus": 170,
    "light": 5396,
    "...": "+3 more"
  },
  "rows_by_background_factors": {
    "light": 48324,
    "axenic": 34598,
    "chemical": 198,
    "viral": 51,
    "darkness": 683,
    "coculture": 17673,
    "...": "+1 more"
  },
  "rows_by_growth_phase": {
    "exponential": 7643,
    "acute_stress": 10735,
    "acclimated_steady_state": 2310,
    "infected": 472,
    "nutrient_limited": 22605,
    "recovery": 112,
    "...": "+3 more"
  },
  "by_table_scope": {
    "all_detected_genes": 52587,
    "filtered_subset": 4599,
    "significant_any_timepoint": 808,
    "significant_only": 161
  },
  "top_categories": [
    {"category": "Unknown", "total_genes": 647, "significant_genes": 584},
    {"category": "Stress response and adaptation", "total_genes": 197, "significant_genes": 196},
    {"category": "Coenzyme metabolism", "total_genes": 177, "significant_genes": 177},
    ...
  ],
  "experiments": [
    {
      "experiment_id": "10.64898/2026.04.15.718746_extended_darkness_med4",
      "treatment_type": ["darkness"],
      "omics_type": "RNASEQ",
      "is_time_course": "time_course",
      "table_scope": "all_detected_genes",
      "control_timing": "matched",
      "design_notes": "Control for 2h and 4h is the normal-diel circadian time-course sample at the same ZT (ZT 2 and ZT...",
      "data_caveats": [],
      "fold_change_provenance": ["significance_rule_differs_from_paper"],
      "matching_genes": 1876,
      "rows_by_status": {"significant_up": 1120, "significant_down": 1101, "not_significant": 1531}
    },
    ...
  ],
  "...": "6 empty fields omitted",
  "low_signal_row_count": 568,
  "not_found": [],
  "warnings": [
    "1 experiment(s) in these results carry data caveats: 10.1038/ismej.2016.70_coculture_alteromonas_...",
    "16 experiment(s) in these results carry values the KG changed from the paper: 10.1021/pr060460c_l..."
  ],
  "returned": 0,
  "offset": 0,
  "truncated": true,
  "results": []
}
```

### Example 2: Top responders in an organism

```example-call
differential_expression_by_gene(organism="HOT1A3", significant_only=True, limit=10)
```

### Example 3: Gene expression profile across conditions

```example-call
differential_expression_by_gene(locus_tags=["PMM0001"], limit=20)
```

### Example 4: Batch genes in a specific experiment

```example-call
differential_expression_by_gene(locus_tags=["ACZ81_01830", "ACZ81_15555"], experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_hot1a3_rnaseq_axenic"], limit=20)
```

```example-response
{
  "organism_name": "Alteromonas macleodii HOT1A3",
  "matching_genes": 2,
  "total_matching": 4,
  "rows_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 4},
  "...": "9 empty fields omitted",
  "experiment_count": 1,
  "rows_by_treatment_type": {"nitrogen": 4},
  "rows_by_background_factors": {"axenic": 4, "light": 4},
  "rows_by_growth_phase": {"nutrient_limited": 4},
  "by_table_scope": {"all_detected_genes": 4},
  "top_categories": [
    {"category": "Inorganic ion transport", "total_genes": 1, "significant_genes": 0},
    {"category": "Signal transduction", "total_genes": 1, "significant_genes": 0}
  ],
  "experiments": [
    {
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_hot1a3_rnaseq_axenic",
      "treatment_type": ["nitrogen"],
      "omics_type": "RNASEQ",
      "is_time_course": "time_course",
      "table_scope": "all_detected_genes",
      "control_timing": "baseline",
      "design_notes": "day 18 and day 31: axenic HOT1A3 vs the same axenic series sampled on day 11 (nutrient_limited, A...",
      "data_caveats": [],
      "fold_change_provenance": [],
      "matching_genes": 2,
      "rows_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 4}
    }
  ],
  "low_signal_row_count": 0,
  "not_found": [],
  "returned": 4,
  "offset": 0,
  "truncated": false,
  "results": [
    {
      "locus_tag": "ACZ81_01830",
      "gene_name": "amtB",
      "product": "ammonium transporter",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_hot1a3_rnaseq_axenic",
      "treatment_type": ["nitrogen"],
      "timepoint": "day 18",
      "timepoint_hours": 432.0,
      "timepoint_order": 1,
      "control_timing": "baseline",
      "log2fc": 0.8560175767959709,
      "padj": 0.2588535702469227,
      "rank": 1103,
      "rank_up": null,
      "rank_down": null,
      "expression_status": "not_significant",
      "growth_phase": "nutrient_limited"
    },
    {
      "locus_tag": "ACZ81_01830",
      "gene_name": "amtB",
      "product": "ammonium transporter",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_hot1a3_rnaseq_axenic",
      "treatment_type": ["nitrogen"],
      "timepoint": "day 31",
      "timepoint_hours": 744.0,
      "timepoint_order": 2,
      "control_timing": "baseline",
      "log2fc": 0.5554277673766344,
      "padj": 0.5104041330731693,
      "rank": 1715,
      "rank_up": null,
      "rank_down": null,
      "expression_status": "not_significant",
      "growth_phase": "nutrient_limited"
    },
    {
      "locus_tag": "ACZ81_15555",
      "gene_name": "glnL",
      "product": "nitrogen regulation protein NR(II)",
      "experiment_id": "10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_hot1a3_rnaseq_axenic",
      "treatment_type": ["nitrogen"],
      "timepoint": "day 31",
      "timepoint_hours": 744.0,
      "timepoint_order": 2,
      "control_timing": "baseline",
      "log2fc": 0.4591817421638743,
      "padj": 0.5046507150018495,
      "rank": 2012,
      "rank_up": null,
      "rank_down": null,
      "expression_status": "not_significant",
      "growth_phase": "nutrient_limited"
    },
    ...
  ]
}
```

### Example 5: Experiment without DE edges (vesicle proteomics / metabolomics)

```example-call
differential_expression_by_gene(experiment_ids=["10.1126/science.1243457_vesicle_proteomics_med4"], significant_only=True)
```

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "matching_genes": 0,
  "total_matching": 0,
  "rows_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 0},
  "...": "14 empty fields omitted",
  "experiment_count": 0,
  "low_signal_row_count": 0,
  "not_found": [],
  "not_matched_experiments": ["10.1126/science.1243457_vesicle_proteomics_med4"],
  "returned": 0,
  "offset": 0,
  "truncated": false,
  "results": []
}
```

### Example 6: Both significant directions in one call (direction='both')

```example-call
differential_expression_by_gene(organism="MED4", direction="both", summary=True)
```

### Example 7: Drop low-signal edges from a caveated coculture table

```example-call
differential_expression_by_gene(experiment_ids=["10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq"], exclude_low_signal=True, limit=5)
```

*Edges whose fold change rests on too little signal carry low_signal_reason; exclude_low_signal=True drops them and low_signal_excluded_count says how many. The experiment's caveats come back as one entry in warnings and on experiments[].data_caveats.*

### Example 8: A gene in an asterisk-marked table (no p-values printed)

```example-call
differential_expression_by_gene(locus_tags=["PMM0246"], experiment_ids=["10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray"])
```

*ntcA under N deprivation: the paper marks genes with asterisks instead of printing p-values, so padj is null on every row. Rows called significant carry significance_mark=2 and adjusted_p_value_below=0.01 (q below 0.01); unmarked rows carry significance_mark=0 and no bound. experiments[].rows_by_significance_mark counts rows per mark, and warnings names the experiment's fold_change_provenance (adjusted_p_value_is_significance_mark).*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "matching_genes": 1,
  "total_matching": 6,
  "rows_by_status": {"significant_up": 3, "significant_down": 0, "not_significant": 3},
  "median_abs_log2fc": 3.01927772296539,
  "max_abs_log2fc": 4.45086478182776,
  "experiment_count": 1,
  "rows_by_treatment_type": {"nitrogen": 6},
  "rows_by_background_factors": {"axenic": 6, "light": 6},
  "rows_by_growth_phase": {"acute_stress": 4, "nutrient_limited": 2},
  "by_table_scope": {"all_detected_genes": 6},
  "top_categories": [{"category": "Stress response and adaptation", "total_genes": 1, "significant_genes": 1}],
  "experiments": [
    {
      "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
      "treatment_type": ["nitrogen"],
      "omics_type": "MICROARRAY",
      "is_time_course": "time_course",
      "table_scope": "all_detected_genes",
      "control_timing": "matched",
      "data_caveats": [],
      "fold_change_provenance": ["adjusted_p_value_is_significance_mark"],
      "matching_genes": 1,
      "rows_by_status": {"significant_up": 3, "significant_down": 0, "not_significant": 3},
      "rows_by_significance_mark": {"0": 3, "2": 3}
    }
  ],
  "...": "6 empty fields omitted",
  "low_signal_row_count": 0,
  "not_found": [],
  "warnings": ["1 experiment(s) in these results carry values the KG changed from the paper: 10.1038/msb4100087_n..."],
  "returned": 5,
  "offset": 0,
  "truncated": true,
  "results": [
    {
      "locus_tag": "PMM0246",
      "gene_name": "ntcA",
      "product": "global nitrogen regulatory protein",
      "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
      "treatment_type": ["nitrogen"],
      "timepoint": "6h",
      "timepoint_hours": 6.0,
      "timepoint_order": 3,
      "control_timing": "matched",
      "log2fc": 4.45086478182776,
      "padj": null,
      "significance_mark": 2,
      "adjusted_p_value_below": 0.01,
      "rank": 7,
      "rank_up": 6,
      "rank_down": null,
      "expression_status": "significant_up",
      "growth_phase": "acute_stress"
    },
    {
      "locus_tag": "PMM0246",
      "gene_name": "ntcA",
      "product": "global nitrogen regulatory protein",
      "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
      "treatment_type": ["nitrogen"],
      "timepoint": "3h",
      "timepoint_hours": 3.0,
      "timepoint_order": 2,
      "control_timing": "matched",
      "log2fc": 3.038840754,
      "significance_mark": 0,
      "rank": 7,
      "expression_status": "not_significant",
      "growth_phase": "acute_stress",
      "...": "3 null fields omitted (padj, rank_up, rank_down)"
    },
    {
      "locus_tag": "PMM0246",
      "gene_name": "ntcA",
      "product": "global nitrogen regulatory protein",
      "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
      "treatment_type": ["nitrogen"],
      "timepoint": "12h",
      "timepoint_hours": 12.0,
      "timepoint_order": 4,
      "control_timing": "matched",
      "log2fc": 3.01927772296539,
      "padj": null,
      "significance_mark": 2,
      "adjusted_p_value_below": 0.01,
      "rank": 30,
      "rank_up": 13,
      "rank_down": null,
      "expression_status": "significant_up",
      "growth_phase": "acute_stress"
    },
    ...
  ]
}
```

### Example 9: Chaining — find genes then check expression

```
Step 1: genes_by_function(search_text="nitrogen transport", organism="HOT1A3")
        → collect locus_tags from results

Step 2: differential_expression_by_gene(locus_tags=["ACZ81_01830", ...], summary=True)
        → check rows_by_status for significant hits, check by_table_scope for data completeness

Step 3: differential_expression_by_gene(locus_tags=["ACZ81_01830", ...], significant_only=True, limit=20)
        → get the significant expression rows
```

## Chaining patterns

```
genes_by_function → differential_expression_by_gene
genes_by_function → de_table_qc(locus_tags=[...]) → differential_expression_by_gene(experiment_ids=[<kept tables>]) — check the tables (caveats, what a missing gene means, paralog hints) before reading values
genes_by_ontology → differential_expression_by_gene
gene_overview → differential_expression_by_gene (check expression_edge_count first)
list_experiments → differential_expression_by_gene (filter by table_scope there, pass experiment_ids)
differential_expression_by_gene → list_experiments(experiment_ids=[...], verbose=True) for the partner roles of a coculture experiment — `coculture_partner` (verbose-only here) is a flat list of every organism sharing the culture, treatment and background partners alike; `coculture_partners[].role` on list_experiments tells them apart
```

## Common mistakes

- A DE timepoint label (e.g. 'day 18') and `growth_phase` describe the treatment arm; check `control_timing` / `design_notes` before reading it as both arms' state. See docs://guide/conventions.

```mistake
Interpreting a missing gene as 'not affected' without checking table_scope
```

```correction
Check the experiment's table_scope — if significant_only or top_n, the gene may simply not have been reported. Only all_detected_genes experiments can distinguish 'not affected' from 'not reported'.
```

```mistake
Interpreting absence of a row as 'no change' when truncated=true
```

```correction
Check truncated flag; use summary=True for reliable counts or increase limit
```

```mistake
Assuming no_expression means 'not differentially expressed'
```

```correction
no_expression means the gene has no expression edge in any experiment of the organism. A gene with edges elsewhere but none in the requested experiment_ids lands in `filtered_out`; read each experiment's `table_scope` before treating that absence as 'not responding'.
```

```mistake
Reading an empty `results=[]` as 'no DE response' when experiment_ids was passed
```

```correction
Check not_found_experiments (typo'd id) and not_matched_experiments (id real but no edges satisfy the filter — e.g. vesicle proteomics, or a too-strict significant_only). Empty results + non-empty not_matched_experiments means the filter eliminated every row, not that the gene didn't respond.
```

```mistake
Mixing organisms in a single call (e.g. MED4 + HOT1A3 locus_tags)
```

```correction
Call once per organism — tool enforces single-organism constraint
```

```mistake
differential_expression_by_gene(organism='Prochlorococcus', summary=True)  # genus word
```

```correction
differential_expression_by_gene(organism='MED4', summary=True)  # organism= is matched by name on preferred_name + name_synonyms, case-insensitive, exact first — 'MED4' works; a bare genus word matches every strain and raises 'matches multiple organisms — be more specific'
```

- `direction` and `significant_only` interplay: when direction is 'up' / 'down' / 'both' it filters expression_status directly and `significant_only` is ignored (direction='up', significant_only=False still returns only significant_up rows). `significant_only=True` only matters with direction=None, where it drops not_significant rows — i.e. it equals direction='both'. Pick whichever spelling is clearer at the call site; default direction=None, significant_only=False returns everything.

```mistake
Assuming a growth_phases typo silently returns 0 rows with no signal
```

```correction
A growth_phases / treatment_type / background_factors value not in the live vocabulary lands in the envelope `warnings` (one entry per bad value), and any gene whose expression edges exist but fail to match direction / significant_only / growth_phases / treatment_type / background_factors lands in `filtered_out` — never in `no_expression`, which is reserved for a gene with NO Changes_expression_of edge at all in the organism. Live value sets: list_filter_values; semantics: docs://guide/conventions.
```

- `no_expression` is this tool's name for the not_matched bucket — a gene exists but has NO Changes_expression_of edge at all in the organism; `filtered_out` is the DIFFERENT bucket for a gene that DOES have edges but none survive experiment_ids / direction / significant_only / growth_phases / treatment_type / background_factors (including a vocabulary typo); `not_found` = locus_tag absent; experiment ids get their own `not_found_experiments` / `not_matched_experiments` pair. See docs://guide/conventions for the shared not_found / not_matched semantics.

```mistake
Treating `rank_up` / `rank_down` as genome-wide directional ranks (e.g. as the ranked list for a GSEA-style test or a genome-wide null)
```

```correction
They are populated ONLY on the significant subset — `rank_up` is non-null on significant_up genes, `rank_down` on significant_down genes; every non-significant gene is null and silently drops out. The one rank present on every reported edge is `rank` (KG property `rank_by_effect`, surfaced here under the shorter name), which is |log2FC|-based and direction-blind. For a signed genome-wide ranking sort the rows by `log2fc` yourself over an `all_detected_genes` experiment (check `table_scope` first), and use `rank_up` / `rank_down` only as validation handles for the significant tail.
```

- A `warnings` entry naming experiments with data caveats means some rows come from tables with a known problem (e.g. fold changes inflated for genes with almost no reads, which then sort to the top by |log2FC|). Read the caveats on `experiments[].data_caveats`, their meanings via list_filter_values(filter_type='data_caveats'), and decide per table; de_table_qc checks the tables before any values are read.

- A separate `warnings` entry names experiments whose `fold_change_provenance` changes what a value or a significance call means: `significance_rule_differs_from_paper` (the KG's significant set is not the paper's — compare counts with the paper's own, not the KG's), `sign_reversed_by_kg` (positive now means up in the treatment) and `adjusted_p_value_is_significance_mark` (asterisks, no p-values). Not a data problem; meanings via list_filter_values(filter_type='fold_change_provenance') or de_table_qc `provenance_descriptions`.

```mistake
Reading a null `padj` as 'not significant', or filtering `padj < 0.05` across experiments.
```

```correction
padj null is not 'not significant': asterisk-marked tables print no p-values — read `significant` / `expression_status`. `significance_mark` and `adjusted_p_value_below` carry the paper's mark (present only on those experiments); compare marks within one experiment, and treat the bound as an inequality (q below it) — filter with <=, never sort or combine on it. Some marks sit below the paper's DE call, so marked rows can read `not_significant`.
```

```mistake
Reading a row without `low_signal_reason` as a trustworthy fold change, or exclude_low_signal=True as having removed every weak edge.
```

```correction
`low_signal_reason` is present only on flagged edges, and only experiments with a `low_signal_basis` were assessed. An unflagged edge passed the check or was never checked — look up the experiment's `low_signal_basis` (list_experiments(verbose=True) or de_table_qc). `low_signal_row_count` counts flagged rows in the result; `low_signal_excluded_count` (with exclude_low_signal=True) counts the dropped ones.
```

- expression_status uses publication-specific thresholds, not a uniform padj<0.05

- Use summary=True first to see the landscape, then drill into specific genes/experiments

- An organism-wide `summary=True` returns every experiment in `experiments[]` (uncapped, with design_notes) — for large organisms that is bigger than a detail call, whose `experiments[]` is capped. Narrow with experiment_ids / treatment_type first if you only need counts.

- Check by_table_scope in the summary to understand data completeness before drawing conclusions

- growth_phase is a timepoint-level condition describing the culture's physiological state at sampling — NOT a gene-specific property

- For cross-experiment summarization (which treatments does this gene set respond to?) see `docs://analysis/expression` — `response_matrix` for gene × treatment pivots, `gene_set_compare` for two-set overlap. For pathway-level interpretation chain to `pathway_enrichment` (`docs://analysis/enrichment`).

```mistake
Expecting per-timepoint counts, experiment_name, or table_scope_detail inside `experiments[]` from a plain call
```

```correction
`summary=True` (and every call by default) is the cheap landscape — each `experiments[]` entry is compact (experiment_id, treatment_type, table_scope, control_timing, design_notes when present, is_time_course, matching_genes, rows_by_status, omics_type, and `rows_by_significance_mark` on asterisk-marked experiments — the only place a `summary=True` caller sees the marks; per experiment only, marks are not comparable across papers). Per-timepoint counts and the other experiment metadata (experiment_name, background_factors, coculture_partner, table_scope_detail) need `verbose=True`.
```

- At least one of `organism` / `locus_tags` / `experiment_ids` is required — calling with none of the three raises ValueError. Use list_organisms for organisms, resolve_gene for locus_tags, or list_experiments for experiment_ids.

## Package import equivalent

```python
from multiomics_explorer import differential_expression_by_gene

result = differential_expression_by_gene()
# returns dict with keys: organism_name, matching_genes, total_matching, rows_by_status, median_abs_log2fc, max_abs_log2fc, experiment_count, rows_by_treatment_type, rows_by_background_factors, rows_by_growth_phase, by_table_scope, top_categories, experiments, experiments_truncated, low_signal_row_count, low_signal_excluded_count, not_found, no_expression, filtered_out, warnings, not_found_experiments, not_matched_experiments, returned, offset, truncated, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
