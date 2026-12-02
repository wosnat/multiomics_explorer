# differential_expression_by_ortholog

## What it does

DE framed by ortholog group across organisms — one row per group × experiment × timepoint, values are member gene counts per status.

Use to compare a group's response across strains; per-gene detail is `differential_expression_by_gene`, membership `genes_by_homolog_group`.
Filters: group_ids, organisms, experiment_ids, direction, significant_only, growth_phases, treatment_type, background_factors.
Returns: by_organism, rows_by_status, by_table_scope, top_groups, a not_found / not_matched pair per input.
docs://tools/differential_expression_by_ortholog; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| group_ids | list[string] | — | Ortholog group IDs (from search_homolog_groups or gene_homologs). E.g. ['cyanorak:CK_00000570']. Bare ids are accepted (e.g. 'CK_00000570', 'COG0592@2') and coerced to canonical (see `resolved_aliases`). |
| organisms | list[string] \| None | None | Organisms, each entry matched by name (exact first, then whole words, then partial); a genus word matches every strain. Omit for all. |
| experiment_ids | list[string] \| None | None | Filter to these experiments. Get IDs from list_experiments. |
| direction | string ('up', 'down', 'both') \| None | None | Filter by expression direction. `'up'` / `'down'` restrict to one arm. `'both'` is the union of significant up + significant down — functionally identical to `direction=None, significant_only=True`; pick whichever spelling is clearer at the call site. Default `None` = all statuses. |
| significant_only | bool | False | If true, return only statistically significant rows. |
| growth_phases | list[string] \| None | None | Keep timepoints whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
| treatment_type | list[string] \| None | None | Keep experiments with any of these treatment_type values. Values: list_filter_values('treatment_type'). |
| background_factors | list[string] \| None | None | Keep experiments with any of these background_factors. Values: list_filter_values('background_factors'). |
| exclude_low_signal | bool | False | If true, drop rows the KG flags low signal (row low_signal_reason set). Absent flag = passed or not assessed; check the experiment's low_signal_basis (list_experiments verbose). |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| verbose | bool | False | True adds the fields listed under verbose_fields on this tool's full page, docs://tools/{tool}/full. |
| limit | int | 5 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_filter_values` for valid filter values.

## Response format

### Envelope

```expected-keys
total_matching, matching_genes, matching_groups, experiment_count, median_abs_log2fc, max_abs_log2fc, returned, offset, truncated, by_organism, rows_by_status, rows_by_treatment_type, rows_by_background_factors, rows_by_growth_phase, by_table_scope, top_groups, top_experiments, not_found_groups, not_matched_groups, not_found_organisms, not_matched_organisms, not_found_experiments, not_matched_experiments, resolved_aliases, low_signal_row_count, low_signal_excluded_count, warnings, results
```

- **total_matching** (int): Gene x experiment x timepoint rows matching all filters
- **matching_genes** (int): Distinct genes with expression
- **matching_groups** (int): Distinct groups with >=1 gene having expression
- **experiment_count** (int): Distinct experiments in results
- **median_abs_log2fc** (float | None): Median |log2FC| for significant rows. Null if none.
- **max_abs_log2fc** (float | None): Max |log2FC| for significant rows. Null if none.
- **returned** (int): Rows in results
- **offset** (int): Offset into full result set (e.g. 0)
- **truncated** (bool): True if more results exist than returned
- **by_organism** (list[DEByOrthologOrganismBreakdown]): Rows per organism, sorted by count desc
- **rows_by_status** (object): {significant_up, significant_down, not_significant}
- **rows_by_treatment_type** (object): Row counts by treatment type
- **rows_by_background_factors** (object): Row counts by background factor
- **rows_by_growth_phase** (object): Row counts by growth phase. Growth phase is a timepoint-level condition, not gene-specific.
- **by_table_scope** (object): Row counts by experiment table_scope. `all_detected_genes` keeps tested-absent (`not_significant`) rows; any other scope (`significant_only`, `significant_any_timepoint`, `filtered_subset`, `top_n`) collapses tested-absent with not-detected. See `docs://guide/conventions`.
- **top_groups** (list[DifferentialExpressionByOrthologTopGroup]): Top 5 groups by significant gene count
- **top_experiments** (list[DifferentialExpressionByOrthologTopExperiment]): Top 5 experiments by significant gene count
- **not_found_groups** (list[string]): Input group_ids not found in KG
- **not_matched_groups** (list[string]): Groups that exist but have 0 expression matching filters
- **not_found_organisms** (list[string]): Organism filter values matching zero genes in KG
- **not_matched_organisms** (list[string]): Organisms in KG but with zero expression in groups
- **not_found_experiments** (list[string]): Experiment IDs not found in KG
- **not_matched_experiments** (list[string]): Experiments that exist but have 0 expression edges to group members
- **resolved_aliases** (object): Bare group_ids (e.g. 'CK_00000570', 'COG0592@2') coerced to canonical prefixed form, {input: [canonical]}. Empty when none were coerced.
- **low_signal_row_count** (int): Matching gene rows the KG flags low signal (e.g. 0). Tables without a low_signal_basis are never flagged.
- **low_signal_excluded_count** (int | None): Gene rows dropped by exclude_low_signal=True (e.g. 0). Present only when exclude_low_signal is on.
- **warnings** (list[string]): Advisory diagnostics (incl. one naming result experiments that carry data caveats, one naming those whose values the KG changed from the paper); empty when clean. Never changes which rows are returned.

### Per-result fields

| Field | Type | Description |
|---|---|---|
| group_id | string | Ortholog group ID (e.g. 'cyanorak:CK_00000570') |
| consensus_gene_name | string \| None | Short gene name (e.g. 'psbB'). Null for hypotheticals. |
| consensus_product | string | Group product description (e.g. 'photosystem II chlorophyll-binding protein CP47') |
| experiment_id | string | Experiment ID |
| treatment_type | list[string] | Treatment categories (e.g. ['nitrogen']) |
| background_factors | list[string] (optional) | Background experimental factors |
| organism_name | string | Organism (e.g. 'Prochlorococcus MED4') |
| coculture_partner | list[string] (optional) | Organisms sharing the culture (treatment and background partners, phage); [] when axenic |
| timepoint | string \| None | Timepoint label (e.g. '24h'). Null when edge has no label. |
| timepoint_hours | float \| None | Numeric hours (e.g. 24.0). Null for non-numeric labels. |
| timepoint_order | int | Sort key for time course order (e.g. 3) |
| control_timing | string \| None (optional) | Experiment's control-arm timing: 'matched' (same time or growth state), 'baseline' (control sampled at another time) or 'mixed'. timepoint / growth_phase are the treatment arm's; read design_notes via list_experiments(experiment_ids=...). |
| genes_with_expression | int | Group members with expression at this timepoint |
| total_genes | int | Total group members in this organism (computed) |
| significant_up | int | Genes significantly upregulated |
| significant_down | int | Genes significantly downregulated |
| not_significant | int | Genes not meeting significance threshold |
| growth_phase | string \| None (optional) | Physiological state of the culture at this timepoint (e.g. 'exponential', 'nutrient_limited'). Timepoint-level condition — not gene-specific. |

**Verbose-only fields** (included when `verbose=True`):

| Field | Type | Description |
|---|---|---|
| experiment_name | string \| None (optional) | Human-readable experiment name. Verbose only. |
| treatment | string \| None (optional) | Detailed treatment string. Verbose only. |
| omics_type | string \| None (optional) | Omics type (e.g. 'RNASEQ'). Verbose only. |
| table_scope | string \| None (optional) | What genes the DE table contains. Verbose only. |
| table_scope_detail | string \| None (optional) | Free-text clarification of table_scope. Verbose only. |

## Few-shot examples

### Example 1: Expression across orthologs in a group

```example-call
differential_expression_by_ortholog(group_ids=["cyanorak:CK_00000570"])
```

### Example 2: Compare two groups in specific organisms

```example-call
differential_expression_by_ortholog(group_ids=["cyanorak:CK_00000570", "eggnog:COG0592@2"], organisms=["MED4", "MIT9313"])
```

### Example 3: Full pipeline from text to expression

```
Step 1: search_homolog_groups(search_text="photosystem II")
        → collect group_ids

Step 2: differential_expression_by_ortholog(group_ids=[...],
          organisms=["MED4", "MIT9313"])
        → triage: which groups have expression?

Step 3 (if detail needed): genes_by_homolog_group(group_ids=[...], organisms=["MED4"])
        → member locus_tags per organism, then
        differential_expression_by_gene(locus_tags=[...], experiment_ids=[...])
        once per organism for the per-gene rows (or script it — see
        docs://guide/python_api)
```

## Chaining patterns

```
search_homolog_groups → differential_expression_by_ortholog
gene_homologs → differential_expression_by_ortholog
differential_expression_by_ortholog (top_experiments[].data_caveats) → de_table_qc(locus_tags=[...], experiment_ids=[...]) once per organism — check the caveated tables against the member genes
genes_by_homolog_group (triage) → differential_expression_by_ortholog
differential_expression_by_ortholog → list_experiments(experiment_ids=[...], verbose=True) for partner roles — the row's `coculture_partner` is a flat list of every organism sharing the culture (treatment and background partners); `coculture_partners[].role` tells them apart
differential_expression_by_ortholog → genes_by_homolog_group(organisms=[...]) → differential_expression_by_gene per organism (per-gene detail behind a group × experiment row; loop it in Python per docs://guide/python_api)
```

## Common mistakes

- A DE timepoint label (e.g. 'day 18') and `growth_phase` describe the treatment arm; check the row's `control_timing`, and `design_notes` via list_experiments(experiment_ids=[...]), before reading it as both arms' state. See docs://guide/conventions.

- Bare group ids ('CK_00000570', 'COG0592@2') are accepted and coerced to canonical — check `resolved_aliases` for the mapping; prefer the prefixed form ('cyanorak:CK_00000570') to skip coercion.

- MCP: pass `organisms` as a list (['MED4']) — a bare string is rejected by the schema (the Python API accepts it as one element).

- This tool does NOT enforce single organism — that is the point

- A `warnings` entry naming experiments with data caveats means some group × experiment rows come from tables with a known problem; `top_experiments[].data_caveats` / `fold_change_provenance` carry the curation per experiment (meanings: list_filter_values(filter_type='data_caveats')). A second entry names experiments whose values the KG changed from the paper (`fold_change_provenance`: significance_rule_differs_from_paper, sign_reversed_by_kg, adjusted_p_value_is_significance_mark) — significant counts or signs there differ from the paper's own table; meanings: de_table_qc `provenance_descriptions`.

- `exclude_low_signal=True` drops edges carrying `low_signal_reason` before the per-status gene counts are made (`low_signal_excluded_count` says how many). An unflagged edge passed the check or sits in an experiment with no `low_signal_basis` (never assessed); `low_signal_row_count` counts flagged edges in scope.

- Results are group × experiment × timepoint (gene counts), not individual genes. For per-gene detail take the group's members from genes_by_homolog_group and call differential_expression_by_gene once per organism (docs://guide/python_api shows the loop).

- Diagnostics are suffixed flat lists: `not_found_groups` / `not_matched_groups`, `not_found_organisms` / `not_matched_organisms`, `not_found_experiments` / `not_matched_experiments`. See docs://guide/conventions for the shared not_found / not_matched semantics.

- Unknown `treatment_type` / `background_factors` / `growth_phases` values return 0 rows and land in `warnings`; live value sets via list_filter_values, semantics in docs://guide/conventions.

- growth_phase is a timepoint-level condition describing the culture's physiological state at sampling — NOT a gene-specific property

- For cross-experiment summarization patterns see `docs://analysis/expression` — covers `response_matrix` for gene × treatment-group pivots and `gene_set_compare` for two-set comparisons.

- Each `organisms` entry is matched by name against preferred_name + name_synonyms (exact first, then whole words, then partial), so 'PAC1' selects one strain while a genus word (e.g. 'Alteromonas') matches every strain in that genus.

## Package import equivalent

```python
from multiomics_explorer import differential_expression_by_ortholog

result = differential_expression_by_ortholog(group_ids=...)
# returns dict with keys: total_matching, matching_genes, matching_groups, experiment_count, median_abs_log2fc, max_abs_log2fc, returned, offset, truncated, by_organism, rows_by_status, rows_by_treatment_type, rows_by_background_factors, rows_by_growth_phase, by_table_scope, top_groups, top_experiments, not_found_groups, not_matched_groups, not_found_organisms, not_matched_organisms, not_found_experiments, not_matched_experiments, resolved_aliases, low_signal_row_count, low_signal_excluded_count, warnings, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
