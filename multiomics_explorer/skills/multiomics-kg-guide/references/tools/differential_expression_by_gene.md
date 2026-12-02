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

## Example

### Organism overview (summary only)

```python
differential_expression_by_gene(organism="MED4", summary=True)
```

## Response sketch

```expected-keys
organism_name, matching_genes, total_matching, rows_by_status, median_abs_log2fc, max_abs_log2fc, experiment_count, rows_by_treatment_type, rows_by_background_factors, rows_by_growth_phase, by_table_scope, top_categories, experiments, low_signal_row_count, low_signal_excluded_count, not_found, no_expression, filtered_out, warnings, not_found_experiments, not_matched_experiments, returned, offset, truncated, results
```

Result row: `locus_tag, gene_name, product, experiment_id, treatment_type, timepoint, timepoint_hours, timepoint_order, control_timing, log2fc, padj, significance_mark, …`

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

## Chaining patterns

- genes_by_function → differential_expression_by_gene
- genes_by_function → de_table_qc(locus_tags=[...]) → differential_expression_by_gene(experiment_ids=[<kept tables>]) — check the tables (caveats, what a missing gene means, paralog hints) before reading values
- genes_by_ontology → differential_expression_by_gene
- gene_overview → differential_expression_by_gene (check expression_edge_count first)
- list_experiments → differential_expression_by_gene (filter by table_scope there, pass experiment_ids)
- differential_expression_by_gene → list_experiments(experiment_ids=[...], verbose=True) for the partner roles of a coculture experiment — `coculture_partner` (verbose-only here) is a flat list of every organism sharing the culture, treatment and background partners alike; `coculture_partners[].role` on list_experiments tells them apart

Full reference (all examples, full response format, verbose fields): `docs://tools/differential_expression_by_gene/full`
